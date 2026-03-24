#!/bin/bash
# Rhythmbox Remote Installer

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DESKTOP_DIR=$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")
APP_FILE="$HOME/.local/share/applications/rhythmbox-remote.desktop"

# Create desktop shortcut
mkdir -p "$DESKTOP_DIR"
cat > "$APP_FILE" << EOF
[Desktop Entry]
Version=1.0
Type=Application
Name=Rhythmbox Remote
Comment=ASCII World Music Controller
Exec=$SCRIPT_DIR/start.sh
Icon=audio-headphones
Terminal=false
Categories=AudioVideo;Audio;Player;
StartupNotify=true
EOF

chmod +x "$APP_FILE"
chmod +x "$DESKTOP_DIR/rhythmbox-remote.desktop"

echo "Installed!"
echo "Desktop shortcut created: $DESKTOP_DIR/rhythmbox-remote.desktop"
echo "You also search 'Rhythmbox Remote' in your application menu."
