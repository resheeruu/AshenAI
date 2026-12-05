#!/usr/bin/env bash
# Keeps the bot alive: restarts it 5 seconds after any crash. Stop with Ctrl+C.
cd "$(dirname "$0")"
command -v termux-wake-lock >/dev/null 2>&1 && termux-wake-lock
while true; do
  python main.py
  echo "Bot exited. Restarting in 5 seconds (Ctrl+C to stop)..."
  sleep 5
done
