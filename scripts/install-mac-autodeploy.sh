#!/usr/bin/env bash
set -euo pipefail

LABEL="com.robin-studio.autodeploy"
PLIST_PATH="$HOME/Library/LaunchAgents/${LABEL}.plist"
LOG_PATH="$HOME/Library/Logs/robin-studio-autodeploy.log"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
DEPLOY_SCRIPT="$REPO_DIR/scripts/mac-auto-deploy.sh"
GUI_DOMAIN="gui/$(id -u)"

if [ "${1:-}" = "--uninstall" ]; then
  launchctl bootout "$GUI_DOMAIN" "$PLIST_PATH" 2>/dev/null || true
  rm -f "$PLIST_PATH"
  echo "Uninstalled $LABEL ($PLIST_PATH removed)."
  exit 0
fi

chmod +x "$DEPLOY_SCRIPT" "$SCRIPT_DIR/install-mac-autodeploy.sh"
mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"

cat >"$PLIST_PATH" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>${LABEL}</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/bash</string>
    <string>${DEPLOY_SCRIPT}</string>
  </array>
  <key>EnvironmentVariables</key>
  <dict>
    <key>ROBIN_STUDIO_DIR</key>
    <string>${REPO_DIR}</string>
  </dict>
  <key>RunAtLoad</key>
  <true/>
  <key>StartInterval</key>
  <integer>60</integer>
  <key>StandardOutPath</key>
  <string>${LOG_PATH}</string>
  <key>StandardErrorPath</key>
  <string>${LOG_PATH}</string>
</dict>
</plist>
EOF

launchctl bootout "$GUI_DOMAIN" "$PLIST_PATH" 2>/dev/null || true
launchctl bootstrap "$GUI_DOMAIN" "$PLIST_PATH"

echo "Installed and started $LABEL"
echo "  Plist: $PLIST_PATH"
echo "  Log:   $LOG_PATH"
echo "  Uninstall: bash $SCRIPT_DIR/install-mac-autodeploy.sh --uninstall"
