#!/usr/bin/env bash
# Run JARVIS as a macOS background service (launchd): it starts when you log
# in and restarts by itself if it crashes.
#
#   scripts/jarvis-service.sh install     # create the service and start it
#   scripts/jarvis-service.sh uninstall   # stop it and remove the service
#   scripts/jarvis-service.sh restart     # e.g. after editing .env or pulling code
#   scripts/jarvis-service.sh status      # is it running? (also asks /health)
#   scripts/jarvis-service.sh logs        # follow the log file
#   scripts/jarvis-service.sh login       # print the sign-in link for a new browser or phone
set -euo pipefail

LABEL="com.jarvis.assistant"
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON="$PROJECT_DIR/venv/bin/python"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
DOMAIN="gui/$(id -u)"
PORT="$(grep -E '^PORT=' "$PROJECT_DIR/.env" 2>/dev/null | cut -d= -f2 | tr -d '"' || true)"
PORT="${PORT:-8000}"

xml_escape() { sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g' <<<"$1"; }

install() {
  [[ -x "$PYTHON" ]] || { echo "No virtualenv at $PYTHON. Run: python3 -m venv venv && venv/bin/pip install -r requirements.txt"; exit 1; }
  [[ -f "$PROJECT_DIR/.env" ]] || { echo "No .env in $PROJECT_DIR. Create it first (see README)."; exit 1; }
  mkdir -p "$HOME/Library/LaunchAgents" "$PROJECT_DIR/logs"

  local dir python
  dir="$(xml_escape "$PROJECT_DIR")"
  python="$(xml_escape "$PYTHON")"
  cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>             <string>$LABEL</string>
  <key>ProgramArguments</key>  <array><string>$python</string><string>$dir/server.py</string></array>
  <key>WorkingDirectory</key>  <string>$dir</string>
  <key>RunAtLoad</key>         <true/>
  <!-- Restart after a crash, but not after a clean exit -->
  <key>KeepAlive</key>         <dict><key>SuccessfulExit</key><false/></dict>
  <!-- Wait at least 10 s between restarts so a startup error can't spin -->
  <key>ThrottleInterval</key>  <integer>10</integer>
  <key>EnvironmentVariables</key>
  <dict><key>PYTHONUNBUFFERED</key><string>1</string></dict>
  <!-- Console output duplicates logs/jarvis.log (which rotates), so drop it;
       keep stderr, where crashes before logging starts would land -->
  <key>StandardOutPath</key>   <string>/dev/null</string>
  <key>StandardErrorPath</key> <string>$dir/logs/service.err.log</string>
</dict>
</plist>
EOF
  plutil -lint "$PLIST" >/dev/null
  launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
  launchctl bootstrap "$DOMAIN" "$PLIST"
  echo "✅ JARVIS service installed and started: http://localhost:$PORT"
  echo "   Logs: $PROJECT_DIR/logs/jarvis.log"
}

uninstall() {
  launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
  rm -f "$PLIST"
  echo "🧹 JARVIS service removed."
}

restart() {
  launchctl kickstart -k "$DOMAIN/$LABEL"
  echo "🔄 JARVIS restarted."
}

status() {
  if launchctl print "$DOMAIN/$LABEL" >/dev/null 2>&1; then
    launchctl print "$DOMAIN/$LABEL" | grep -E '^\s*(state|pid|last exit code|runs) =' || true
    echo "health: $(curl -fsS --max-time 3 "http://127.0.0.1:$PORT/health" 2>/dev/null || echo 'not responding')"
  else
    echo "JARVIS service is not installed."
  fi
}

case "${1:-}" in
  install) install ;;
  uninstall) uninstall ;;
  restart) restart ;;
  status) status ;;
  logs) tail -f "$PROJECT_DIR/logs/jarvis.log" ;;
  login) cd "$PROJECT_DIR" && "$PYTHON" -m core.security ;;
  *) echo "Usage: $0 {install|uninstall|restart|status|logs|login}"; exit 1 ;;
esac
