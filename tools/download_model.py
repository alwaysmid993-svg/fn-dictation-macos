#!/usr/bin/env python3
"""下载 ASR 模型到 ./models。用法: download_model.py [1.7b|0.6b]
国内网络可先设置 HF_ENDPOINT=https://hf-mirror.com
"""
import os, sys, shutil
from huggingface_hub import snapshot_download

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPOS = {
    "1.7b": "mlx-community/Qwen3-ASR-1.7B-8bit",
    "0.6b": "mlx-community/Qwen3-ASR-0.6B-4bit",
}

def main():
    key = sys.argv[1] if len(sys.argv) > 1 else "1.7b"
    repo = REPOS.get(key, key)
    dest = os.path.join(BASE, "models", repo.split("/")[-1])
    os.makedirs(dest, exist_ok=True)
    print(f"下载 {repo} -> {dest}")
    snapshot_download(repo_id=repo, local_dir=dest)
    print("完成：", dest)

if __name__ == "__main__":
    main()
