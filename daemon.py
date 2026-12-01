#!/usr/bin/env python3
"""按住 Fn 说话、松开结束的本地语音听写。

- 按住 Fn：开始录音，模型并行预加载
- 说话过程中：每约 1 秒用"本次全部音频"重新转写，与已上屏文字比对，只补增量
- 松开 Fn：继续收音 post_release_ms 毫秒，做一次最终整段重转并修正
- 文字直接键入光标处，不占用剪贴板；模型空闲后退出释放内存
- 音频与转写文本只在本机处理，不上传；日志不记录转写内容

调试：python daemon.py --start / --stop / --inject <wav>
"""
import os, sys, json, time, queue, socket, tempfile, threading, subprocess, wave
import numpy as np

BASE = os.path.dirname(os.path.abspath(__file__))
CONFIG = json.load(open(os.path.join(BASE, "config.json")))
PY = os.path.join(BASE, "venv", "bin", "python")
SOCK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dictation.sock")
LOG = os.path.join(BASE, "logs", "daemon.log")
SR = CONFIG["sample_rate"]

os.makedirs(os.path.join(BASE, "logs"), exist_ok=True)
def log(msg):
    line = f"{time.strftime('%m-%d %H:%M:%S')} {msg}"
    print(line, flush=True)
    try:
        with open(LOG, "a") as f:
            f.write(line + "\n")
    except Exception:
        pass

def beep(name="Tink"):
    if CONFIG.get("play_sounds", True):
        subprocess.Popen(["afplay", f"/System/Library/Sounds/{name}.aiff"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

def notify(text):
    subprocess.run(["osascript", "-e",
        f'display notification "{text}" with title "语音输入"'], capture_output=True)

# ---------------- ASR worker（按需加载，空闲退出） ----------------

class Worker:
    def __init__(self):
        self.proc = None
        self.lines = queue.Queue()
        self.last_used = 0
        self.lock = threading.Lock()

    def _spawn(self):
        model = os.path.join(BASE, CONFIG["model"])
        if not os.path.isdir(model):
            model = os.path.join(BASE, CONFIG["fallback_model"])
        log(f"spawn worker: {os.path.basename(model)}")
        self.proc = subprocess.Popen(
            [PY, os.path.join(BASE, "worker.py")],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, bufsize=1)
        cfg = {"model": model, "language": CONFIG.get("language", "zh"),
               "hotwords": GLOSSARY.hotwords}
        self.proc.stdin.write(json.dumps(cfg, ensure_ascii=False) + "\n")
        self.proc.stdin.flush()
        threading.Thread(target=self._reader, args=(self.proc,), daemon=True).start()

    def _reader(self, proc):
        for line in proc.stdout:
            self.lines.put(line.rstrip("\n"))

    def warm(self):
        with self.lock:
            if self.proc is None or self.proc.poll() is not None:
                self._spawn()
            self.last_used = time.time()

    def transcribe(self, wav_path, context=""):
        import json as _json
        line = _json.dumps({"path": wav_path, "context": context}, ensure_ascii=False)
        with self.lock:
            if self.proc is None or self.proc.poll() is not None:
                self._spawn()
            try:
                self.proc.stdin.write(line + "\n")
                self.proc.stdin.flush()
            except Exception as e:
                log(f"worker write failed: {e}")
                self._spawn()
                self.proc.stdin.write(line + "\n")
                self.proc.stdin.flush()
            self.last_used = time.time()
        deadline = time.time() + CONFIG["worker_timeout_seconds"]
        while time.time() < deadline:
            try:
                line = self.lines.get(timeout=1)
            except queue.Empty:
                continue
            if line == "READY":
                continue
            return line.strip()
        log("worker timeout")
        return ""

    def reap_idle(self):
        with self.lock:
            idle = CONFIG.get("worker_idle_seconds", 90)
            if self.proc and self.proc.poll() is None and time.time() - self.last_used > idle:
                log("worker idle > 90s, exiting to free memory")
                try:
                    self.proc.stdin.close()
                    self.proc.wait(timeout=5)
                except Exception:
                    self.proc.kill()
                self.proc = None

worker = Worker()

# ---------------- 录音 ----------------

class Recorder:
    def __init__(self):
        self.stream = None
        self.frames = []
        self.lock = threading.Lock()
        self.sr = SR
        self.blocksize = 1024

    def start(self):
        import sounddevice as sd
        info = sd.query_devices(kind="input")
        self.sr = int(info.get("default_samplerate") or 48000)
        self.blocksize = max(256, int(self.sr * 0.032))  # ~32ms
        with self.lock:
            self.frames = []
        self.stream = sd.InputStream(
            samplerate=self.sr, channels=CONFIG["channels"], dtype="float32",
            blocksize=self.blocksize, callback=self._cb)
        self.stream.start()
        log(f"recorder started at {self.sr} Hz")

    def _cb(self, indata, frames, t, status):
        with self.lock:
            self.frames.append(indata.copy())

    def read_from(self, pos):
        with self.lock:
            new = self.frames[pos:]
            return new, len(self.frames)

    def stop(self):
        if self.stream:
            try:
                self.stream.stop(); self.stream.close()
            except Exception:
                pass
            self.stream = None

def write_wav(audio, sr=SR):
    if sr != SR and len(audio):
        from scipy.signal import resample_poly
        from math import gcd
        g = gcd(int(sr), SR)
        audio = resample_poly(audio, SR // g, int(sr) // g).astype(np.float32)
    audio = np.clip(audio, -1, 1)
    fd, path = tempfile.mkstemp(suffix=".wav", prefix="seg_")
    os.close(fd)
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((audio * 32767).astype(np.int16).tobytes())
    return path

# ---------------- 上屏 ----------------

from typeout import type_text, backspace
from glossary import Glossary

GLOSSARY = Glossary(os.path.join(BASE, "glossary.json"))

# ---------------- 会话控制 ----------------

class Dictation:
    def __init__(self, hud):
        self.hud = hud
        self.rec = Recorder()
        self.active = False
        self.drop = False
        self.by_fn = False
        self.started_at = 0
        self.lock = threading.Lock()
        self.typed = ""
        self.speech = False
        self.worker_lock = threading.Lock()
        self.ticker = None

    def _audio(self):
        with self.rec.lock:
            frames = list(self.rec.frames)
        if not frames:
            return None
        return np.concatenate(frames).flatten()

    def _speech_now(self, a):
        if a is None or len(a) < self.rec.sr * 0.4:
            return False
        peak = float(np.sqrt(np.mean(np.square(a[-self.rec.sr // 2:]))))
        return peak > CONFIG.get("silence_threshold", 0.005) * 1.5

    def _apply(self, H, force=False):
        """把模型给的最新整段文本合并到已上屏内容：只补增量；force=True 时允许大幅重写（收尾用）。"""
        if self.drop or not H:
            return
        H = GLOSSARY.correct(H)
        T = self.typed
        if H == T:
            return
        if H.startswith(T):
            suffix = H[len(T):]
            if suffix.strip():
                type_text(suffix)
                self.typed = H
            return
        # 新结果比已上屏内容短且是其前缀：多半是模型截断，不删已有文字
        if T.startswith(H) and len(H) < len(T):
            return
        p = 0
        m = min(len(T), len(H))
        while p < m and T[p] == H[p]:
            p += 1
        tail = len(T) - p
        limit = 200 if force else 24
        if tail <= limit:
            if tail:
                backspace(tail)
            if H[p:].strip():
                type_text(H[p:])
            self.typed = H
            log(f"revise{'(final)' if force else ''} -{tail} +{len(H)-p}")

    def _ticker(self):
        while self.active:
            time.sleep(1.0)
            if not self.active:
                break
            a = self._audio()
            if a is None or len(a) < self.rec.sr * 0.8:
                continue
            if not self.speech:
                if not self._speech_now(a):
                    continue
                self.speech = True
                self.hud.show("listening")
            try:
                self.hud.set_state("processing")
                with self.worker_lock:
                    H = worker.transcribe(write_wav(a, self.rec.sr))
                self._apply(H)
            except Exception as e:
                log(f"ticker error: {e}")
            finally:
                self.hud.set_state("listening")

    def start(self, by_fn=False):
        with self.lock:
            if self.active:
                return
            self.active = True
            self.by_fn = by_fn
            self.drop = False
            self.speech = False
            self.typed = ""
            self.started_at = time.time()
            worker.warm()
            try:
                self.rec.start()
            except Exception as e:
                log(f"recorder start failed: {e}")
                notify("无法打开麦克风")
                self.active = False
                return
            self.ticker = threading.Thread(target=self._ticker, daemon=True)
            self.ticker.start()
            log("start recording")

    def stop(self):
        with self.lock:
            if not self.active:
                return
            self.active = False
        threading.Thread(target=self._finish, daemon=True).start()

    def _finish(self):
        try:
            if self.ticker:
                self.ticker.join(timeout=10)
            time.sleep(CONFIG.get("post_release_ms", 1200) / 1000.0)  # 松开后继续收音，避免尾音被切
            a = self._audio()
            if self.speech and a is not None and len(a) > self.rec.sr * 0.5:
                try:
                    with self.worker_lock:
                        H = worker.transcribe(write_wav(a, self.rec.sr))
                    self._apply(H, force=True)
                except Exception as e:
                    log(f"final error: {e}")
            self.rec.stop()
            log(f"stop, typed {len(self.typed)} chars")
            if not self.drop:
                beep("Pop")
        finally:
            self.hud.hide()

    def cancel(self):
        log("cancel (组合键)")
        self.drop = True
        self.stop()

dictation = None  # 在 main 里赋值

# ---------------- Fn 监听 ----------------

MODIFIER_KEYCODES = {55, 56, 57, 58, 59, 60, 61, 62, 63}

class FnWatcher:
    def __init__(self):
        self.fn_down = False
        self.combo = False
        self.timer = None

    def _arm_start(self, delay=0.12):
        if self.timer:
            self.timer.cancel()
        self.timer = threading.Timer(delay, self._maybe_start)
        self.timer.daemon = True
        self.timer.start()

    def _maybe_start(self):
        if self.fn_down and not self.combo:
            dictation.start(by_fn=True)

    def handle(self, type_, event, Q):
        if type_ == Q.kCGEventFlagsChanged:
            flags = Q.CGEventGetFlags(event)
            fn_now = bool(flags & Q.kCGEventFlagMaskSecondaryFn)
            if fn_now and not self.fn_down:
                self.fn_down = True
                self.combo = False
                self._arm_start()
            elif not fn_now and self.fn_down:
                self.fn_down = False
                if self.timer:
                    self.timer.cancel()
                dictation.stop()
        elif type_ == Q.kCGEventKeyDown:
            kc = Q.CGEventGetIntegerValueField(event, Q.kCGKeyboardEventKeycode)
            if kc not in MODIFIER_KEYCODES and self.fn_down and not self.combo:
                self.combo = True
                if self.timer:
                    self.timer.cancel()
                if (dictation.active and not dictation.typed
                        and time.time() - dictation.started_at < 0.3):
                    dictation.cancel()
        return event

watcher = None

def start_event_tap():
    import Quartz
    global watcher
    watcher = FnWatcher()
    holder = {}
    def cb(proxy, type_, event, refcon):
        try:
            if type_ == Quartz.kCGEventTapDisabledByTimeout:
                log("tap timeout, re-enable"); Quartz.CGEventTapEnable(holder["tap"], True); return event
            if type_ == Quartz.kCGEventTapDisabledByUserInput:
                Quartz.CGEventTapEnable(holder["tap"], True); return event
            return watcher.handle(type_, event, Quartz)
        except Exception as e:
            log(f"tap error: {e}")
            return event
    mask = (Quartz.CGEventMaskBit(Quartz.kCGEventFlagsChanged)
            | Quartz.CGEventMaskBit(Quartz.kCGEventKeyDown)
            | Quartz.CGEventMaskBit(Quartz.kCGEventKeyUp))
    tap = Quartz.CGEventTapCreate(Quartz.kCGSessionEventTap, Quartz.kCGHeadInsertEventTap,
                                  Quartz.kCGEventTapOptionListenOnly, mask, cb, None)
    holder["tap"] = tap
    if tap is None:
        log("CGEventTapCreate 失败：需要 辅助功能/输入监视 授权")
        notify("缺少键盘监听权限")
        sys.exit(2)
    src = Quartz.CFMachPortCreateRunLoopSource(None, tap, 0)
    Quartz.CFRunLoopAddSource(Quartz.CFRunLoopGetCurrent(), src, Quartz.kCFRunLoopCommonModes)
    Quartz.CGEventTapEnable(tap, True)
    if not Quartz.CGEventTapIsEnabled(tap):
        try:
            Quartz.CGRequestListenEventAccess()
        except Exception:
            pass
        try:
            from ApplicationServices import AXIsProcessTrustedWithOptions, kAXTrustedCheckOptionPrompt
            AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: True})
        except Exception:
            pass
        log("权限不足：需要把 Python 加入 系统设置→隐私与安全性→输入监视 和 辅助功能")
    log(f"event tap ready (enabled={Quartz.CGEventTapIsEnabled(tap)})")
    try:
        from ApplicationServices import AXIsProcessTrusted, AXIsProcessTrustedWithOptions, kAXTrustedCheckOptionPrompt
        if not AXIsProcessTrusted():
            AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: True})
            log("辅助功能未授权：已弹出授权提示")
        else:
            log("辅助功能已授权")
    except Exception as e:
        log(f"AX check error: {e}")

# ---------------- 调试 socket ----------------

def send_cmd(cmd):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.connect(SOCK); s.sendall(cmd.encode()); s.close()

def start_socket():
    if os.path.exists(SOCK):
        os.unlink(SOCK)
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(SOCK)
    os.chmod(SOCK, 0o600)
    srv.listen(8)
    def loop():
        while True:
            conn, _ = srv.accept()
            data = conn.recv(4096).decode().strip()
            conn.close()
            if data == "start":
                threading.Thread(target=dictation.start, daemon=True).start()
            elif data == "stop":
                dictation.stop()
            elif data == "perm":
                try:
                    from ApplicationServices import AXIsProcessTrusted
                    log(f"accessibility trusted={AXIsProcessTrusted()}")
                except Exception as e:
                    log(f"perm check error: {e}")
            elif data.startswith("feed "):
                wav = data[5:].strip()
                def _feed(path=wav):
                    import wave as _w, numpy as _np
                    from scipy.signal import resample_poly
                    w = _w.open(path)
                    a = _np.frombuffer(w.readframes(w.getnframes()), dtype=_np.int16).astype(_np.float32) / 32768.0
                    dictation.start()
                    time.sleep(0.3)
                    a = resample_poly(a, dictation.rec.sr, w.getframerate()).astype(_np.float32)
                    bs = dictation.rec.blocksize
                    for i in range(0, len(a), bs):
                        blk = a[i:i+bs].reshape(-1, 1)
                        if len(blk) < bs:
                            break
                        with dictation.rec.lock:
                            dictation.rec.frames.append(blk)
                        time.sleep(0.008)
                    time.sleep(1.5)
                    dictation.stop()
                threading.Thread(target=_feed, daemon=True).start()
            elif data.startswith("text "):
                t = data[5:]
                def _t(txt=t):
                    log(f"text cmd ({len(txt)} chars)")
                    type_text(txt)
                threading.Thread(target=_t, daemon=True).start()
            elif data == "level":
                def lvl():
                    import sounddevice as sd
                    try:
                        info = sd.query_devices(kind="input")
                        sr = int(info.get("default_samplerate") or 48000)
                        a = sd.rec(int(sr*1.0), samplerate=sr, channels=1, dtype="float32")
                        sd.wait()
                        log(f"mic level rms={float(np.sqrt(np.mean(a**2))):.4f} peak={float(np.max(np.abs(a))):.4f}")
                    except Exception as e:
                        log(f"level error: {e}")
                threading.Thread(target=lvl, daemon=True).start()
            elif data.startswith("inject "):
                path = data[7:].strip()
                def inj(p=path):
                    worker.warm()
                    text = worker.transcribe(p)
                    if text:
                        type_text(text); beep("Pop")
                threading.Thread(target=inj, daemon=True).start()
    threading.Thread(target=loop, daemon=True).start()

def reaper():
    while True:
        time.sleep(15)
        worker.reap_idle()

def watchdog():
    while True:
        time.sleep(2)
        try:
            if dictation and dictation.active:
                if dictation.by_fn and watcher is not None and not watcher.fn_down:
                    log("watchdog: Fn 已松开，补停")
                    dictation.stop()
                elif time.time() - dictation.started_at > CONFIG.get("max_session_seconds", 180):
                    log("watchdog: 会话超时，强制停止")
                    dictation.stop()
        except Exception as e:
            log(f"watchdog error: {e}")

# ---------------- main ----------------

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--start":
        send_cmd("start"); sys.exit(0)
    if len(sys.argv) > 1 and sys.argv[1] == "--stop":
        send_cmd("stop"); sys.exit(0)
    if len(sys.argv) > 1 and sys.argv[1] == "--inject":
        wav = sys.argv[2]
        def inj():
            worker.warm()
            text = worker.transcribe(wav)
            log(f"inject -> {text[:50]}")
            if text:
                type_text(text); beep("Pop")
        t = threading.Thread(target=inj); t.start(); t.join()
        sys.exit(0)

    from AppKit import NSApplication, NSApplicationActivationPolicyAccessory
    from hud import HUD
    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)
    hud = HUD.alloc().init()
    hud.setup()
    dictation = Dictation(hud)
    log("daemon starting (hold-to-talk streaming)")
    start_socket()
    threading.Thread(target=reaper, daemon=True).start()
    threading.Thread(target=watchdog, daemon=True).start()
    start_event_tap()
    app.run()
