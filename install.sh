#!/bin/bash
# 安装为登录自启（launchd），并立即启动
set -e
BASE="$(cd "$(dirname "$0")" && pwd)"
PLIST="$HOME/Library/LaunchAgents/com.local.fn-dictation.plist"
LABEL="com.local.fn-dictation"

[ -x "$BASE/venv/bin/python" ] || { echo "未找到 venv，请先运行 ./setup.sh"; exit 1; }
[ -d "$BASE/models" ] || { echo "未找到模型，请先运行 ./setup.sh"; exit 1; }

mkdir -p "$BASE/logs"
pkill -f "$BASE/daemon.py" 2>/dev/null || true

cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array>
    <string>$BASE/venv/bin/python</string>
    <string>$BASE/daemon.py</string>
  </array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$BASE/logs/launchd.out</string>
  <key>StandardErrorPath</key><string>$BASE/logs/launchd.err</string>
  <key>EnvironmentVariables</key><dict>
    <key>PATH</key><string>/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
  </dict>
</dict></plist>
PL

launchctl unload "$PLIST" 2>/dev/null || true
launchctl load -w "$PLIST"
echo "已安装并启动：$LABEL"
echo "日志：$BASE/logs/daemon.log"
