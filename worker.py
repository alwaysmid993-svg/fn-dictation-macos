#!/usr/bin/env python3
"""加载 ASR 模型并循环转写。

协议（全部走 stdin/stdout，避免热词出现在 ps 命令行里）：
  首行输入: {"model": "...", "language": "zh", "hotwords": ["..."]}
  输出: READY
  之后每行: {"path": "/tmp/x.wav", "context": "可选上文"}
  输出: 一行转写结果
"""
import sys, time, json

def main():
    cfg = json.loads(sys.stdin.readline() or "{}")
    model_path = cfg.get("model") or sys.argv[1]
    language = cfg.get("language", "zh")
    hotwords = cfg.get("hotwords", [])
    from mlx_audio.stt.utils import load_model
    t0 = time.time()
    model = load_model(model_path)
    print("READY", flush=True)
    print(f"[worker] loaded in {time.time()-t0:.2f}s", file=sys.stderr, flush=True)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            path, context = req.get("path"), req.get("context", "")
        except Exception:
            path, context = line, ""
        kwargs = {"language": language}
        if hotwords:
            kwargs["hotwords"] = hotwords
        t = time.time()
        try:
            out = model.generate(path, **kwargs)
            text = (getattr(out, "text", None) or str(out)).strip()
        except Exception as e:
            text = ""
            print(f"[worker] error: {e}", file=sys.stderr, flush=True)
        print(text, flush=True)
        print(f"[worker] {time.time()-t:.2f}s", file=sys.stderr, flush=True)

if __name__ == "__main__":
    main()
