#!/bin/bash
# 停止并移除开机自启（保留程序与模型）
BASE="$(cd "$(dirname "$0")" && pwd)"
PLIST="$HOME/Library/LaunchAgents/com.local.fn-dictation.plist"
launchctl unload "$PLIST" 2>/dev/null || true
rm -f "$PLIST"
pkill -f "$BASE/daemon.py" 2>/dev/null || true
rm -f "$BASE/dictation.sock"
echo "已停止并移除开机自启。程序与模型仍保留在 $BASE"
