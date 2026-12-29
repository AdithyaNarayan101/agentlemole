#!/bin/sh
# macOS: double-click (the first time: right-click > Open). Linux: run  sh start-mac.command
cd "$(dirname "$0")"
python3 server.py "$@" &
sleep 1
( open "http://localhost:8000/table" 2>/dev/null || xdg-open "http://localhost:8000/table" 2>/dev/null ) &
wait
