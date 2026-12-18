#!/usr/bin/env bash
# Run the harness as a user service that restarts itself (systemd-run, no unit file is installed).
#   ./run.sh          start          ./run.sh stop     stop          ./run.sh status
cd "$(dirname "$0")"
UNIT=delivery-harness
case "${1:-start}" in
  stop)   systemctl --user stop $UNIT ;;
  status) systemctl --user status $UNIT --no-pager | head -12 ;;
  start)
    if systemctl --user is-active --quiet $UNIT; then echo "already running"; exit 0; fi
    systemctl --user reset-failed $UNIT 2>/dev/null
    systemd-run --user --unit=$UNIT --collect -p Restart=always -p RestartSec=5 -p WorkingDirectory="$PWD" \
      ${NO_LLM:+--setenv=NO_LLM=$NO_LLM} --setenv=PATH="$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin" \
      "$PWD/.venv/bin/python" -m harness.main
    sleep 2; systemctl --user show $UNIT -p MainPID --value > state/harness.pid; echo "started: $(cat state/harness.pid)" ;;
esac
