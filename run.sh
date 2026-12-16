#!/usr/bin/env bash
# Start the harness detached; stop it with: kill $(cat state/harness.pid)
cd "$(dirname "$0")"
mkdir -p state logs
if [ -f state/harness.pid ] && kill -0 "$(cat state/harness.pid)" 2>/dev/null; then
  echo "already running: $(cat state/harness.pid)"; exit 0
fi
setsid nohup .venv/bin/python -m harness.main >> logs/stdout.log 2>&1 < /dev/null &
echo $! > state/harness.pid
echo "started: $(cat state/harness.pid)"
