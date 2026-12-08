#!/bin/bash
set -e
APP_NAME="e46-monitor"
INSTALL_DIR="$HOME/.local/share/$APP_NAME"
BIN_DIR="$HOME/.local/bin"
DESKTOP_DIR="$HOME/.local/share/applications"
ICON_DIR="$HOME/.local/share/icons/hicolor/scalable/apps"

echo "🗑️  Desinstalando..."
rm -rf "$INSTALL_DIR"
rm -f "$BIN_DIR/e46-monitor"
rm -f "$DESKTOP_DIR/e46-monitor.desktop"
rm -f "$ICON_DIR/e46-monitor.svg"

if command -v update-desktop-database &> /dev/null; then update-desktop-database "$DESKTOP_DIR" 2>/dev/null || true; fi
echo "✅ Desinstalación completa."
echo "   Nota: la imagen de fondo (~/e46_hud_bg.png) NO se borró."
