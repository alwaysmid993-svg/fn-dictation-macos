#!/bin/bash
# 创建虚拟环境、安装依赖、下载 ASR 模型
set -e
BASE="$(cd "$(dirname "$0")" && pwd)"
cd "$BASE"

command -v python3 >/dev/null || { echo "需要 Python 3.11+"; exit 1; }
python3 -m venv venv
venv/bin/pip install --upgrade pip
venv/bin/pip install -r requirements.txt

# 可选：国内镜像  export HF_ENDPOINT=https://hf-mirror.com
venv/bin/python tools/download_model.py "${1:-1.7b}"

echo "完成。下一步运行 ./install.sh 安装开机自启。"
