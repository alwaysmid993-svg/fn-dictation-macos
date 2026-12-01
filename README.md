# Fn 语音听写 · macOS 本地版

按住 **Fn** 说话、松开结束的本地语音输入工具。语音识别与文字上屏全部在本机完成，
不联网、不占用剪贴板，适合处理敏感内容，也适合长段口述。

底层使用 [Qwen3-ASR](https://huggingface.co/Qwen/Qwen3-ASR-1.7B)（Apache-2.0）
与 Apple [MLX](https://github.com/ml-explore/mlx) 推理框架。

> Local, offline push-to-talk dictation for Apple Silicon Macs (Qwen3-ASR + MLX).
> Audio never leaves the machine.

## 特性

- **按住 Fn 说话，松开结束**：文字直接键入当前光标位置，不走剪贴板
- **边说边出字**：每约 1 秒用"本次全部音频"重新转写，只补增量；模型纠正前面用词时会回删少量字符
- **完全离线**：音频、转写文本只在本机处理；日志不记录转写内容
- **词汇库**：模型级热词 + 拼音近似纠错（如 工作产地→工作场地）
- **按需加载**：模型只在听写时加载，空闲 90 秒退出，常驻进程约 36MB
- **识别胶囊**：说话时屏幕底部显示绿色提示，跟随鼠标所在屏幕
- **Fn 组合键不受影响**：Fn+F1、Fn+方向键等不会触发

## 硬件要求

必须 Apple 芯片（M1 及以上）与 macOS 13.5+。

| 档位 | 芯片 / 内存 | 推荐模型 | 磁盘 | 10 秒口述延迟 |
|---|---|---|---|---|
| 最低 | M1 / 8GB | 0.6B（682MB） | 约 1.4GB | 0.5–1s |
| 推荐 | M1/M2 / 16GB | 1.7B（2.3GB） | 约 3GB | 0.5–1.5s |
| 舒适 | M3+ / 16–24GB | 1.7B | 约 3GB | 0.3–0.8s |

内存峰值：1.7B 约 2.7GB，0.6B 约 1.0GB。8GB 机器建议用 0.6B。

## 安装

```bash
git clone https://github.com/<your-name>/fn-dictation-macos.git
cd fn-dictation-macos

./setup.sh            # 创建 venv、安装依赖、下载 1.7B 模型
# 或：./setup.sh 0.6b

./install.sh          # 安装为登录自启并启动
```

国内网络建议先设置镜像：

```bash
export HF_ENDPOINT=https://hf-mirror.com
./setup.sh
```

## 首次授权

系统设置 → 隐私与安全性：

1. **麦克风**：首次录音时允许 Python；
2. **辅助功能**：加入 `本目录/venv/bin/python`（用于把文字键入输入框）；
3. **输入监视**：同上（用于监听 Fn）；
4. **键盘 → 按 🌐 键 → 不执行任何操作**。

> 如果按 Fn 会弹出微信输入法的"AI 录音笔"或语音窗口，请在微信输入法设置里
> 关闭它的语音快捷键——它也注册了 Fn。

## 使用

1. 光标放进任意输入框；
2. **按住 Fn** 说话（绿色胶囊出现）；
3. 说话过程中文字会逐步出现，个别词会自动修正；
4. **松开 Fn**，继续收音 1.2 秒后做一次最终整段重转，然后完成。

## 配置（config.json）

| 键 | 说明 |
|---|---|
| `model` / `fallback_model` | 模型目录，相对本目录 |
| `silence_threshold` | VAD 静音阈值，环境吵可调高 |
| `post_release_ms` | 松开后继续收音的毫秒数，默认 1200 |
| `max_session_seconds` | 单次最长录音，默认 180 |
| `worker_idle_seconds` | 模型空闲多少秒退出，默认 90 |
| `play_sounds` | 是否播放提示音，默认 false |

改完重启：`launchctl kickstart -k gui/$(id -u)/com.local.fn-dictation`

## 词汇库（glossary.json）

```json
{
  "hotwords": ["劳动争议", "调解协议", "银行流水"],
  "corrections": { "银行卡流水": "银行流水" }
}
```

- `hotwords`：传给模型的热词，解码时会偏向这些词；同时对**同音/近音且等长**的错字做自动纠错；
- `corrections`：精确替换，用于多字/少字的情况；
- 建议控制在 100–150 条以内。

## 隐私

- 音频只在本机内存与临时文件中，转写后立即删除；
- 日志只记录耗时与字数，不记录转写内容；
- 控制 socket 权限为 `0600`，仅当前用户可访问；
- 热词通过 stdin 传给 worker，不出现在 `ps` 命令行里。

## 常见问题

**按 Fn 没反应**
- 检查 `logs/daemon.log` 是否出现 `event tap ready (enabled=True)`；
- 若 `enabled=False`，是缺少"输入监视/辅助功能"权限；
- 若日志有 `start recording` 但胶囊不出现，是麦克风没有收到声音。

**有胶囊但文字不出现**
- 缺少"辅助功能"权限，文字无法键入；给 `venv/bin/python` 授权后重启服务。

**按 Fn 弹出了别的窗口**
- 其他输入法（如微信输入法）占用了 Fn，关闭对方的语音快捷键。

**松开后文字还会变动**
- 正常：松开后会做一次最终整段重转并修正。

**锁屏状态下测试没反应**
- macOS 在锁屏时不会把模拟按键送到应用，解锁后再测。

## 已知限制

- 仅支持 Apple Silicon / macOS；
- 以中文为主（模型支持多语言，但界面与调优面向中文）；
- 分段重转没有跨会话上下文，专有名词建议加入词汇库；
- 长句、口音重或噪声大时仍会出错，词库只能改善专有名词。

## 目录结构

```
daemon.py          主进程：Fn 监听、录音、增量转写、上屏、HUD
worker.py          ASR 子进程（按需加载，stdin/stdout 协议）
hud.py             悬浮识别胶囊（AppKit）
typeout.py         无剪贴板文字键入
glossary.py        热词与拼音纠错
config.json        运行参数
glossary.json      词汇库
setup.sh           安装依赖与模型
install.sh         launchd 开机自启
tools/download_model.py  模型下载脚本
```

## 许可

代码 MIT。模型 [Qwen3-ASR](https://huggingface.co/Qwen/Qwen3-ASR-1.7B) 为 Apache-2.0。
