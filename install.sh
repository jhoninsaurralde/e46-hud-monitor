#!/bin/bash
set -e
APP_NAME="e46-monitor"
INSTALL_DIR="$HOME/.local/share/$APP_NAME"
BIN_DIR="$HOME/.local/bin"
DESKTOP_DIR="$HOME/.local/share/applications"
ICON_DIR="$HOME/.local/share/icons/hicolor/scalable/apps"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "🚗 Instalando E46 HUD Monitor..."
if ! command -v python3 &> /dev/null; then
    echo "❌ Error: Python 3 no está instalado."
    exit 1
fi
if ! python3 -m pip --version &> /dev/null; then
    echo "❌ Error: pip no está instalado."
    exit 1
fi

echo "📦 Creando entorno virtual en $INSTALL_DIR..."
mkdir -p "$INSTALL_DIR"
python3 -m venv "$INSTALL_DIR/venv"

echo "📥 Instalando PySide6 y pyserial..."
"$INSTALL_DIR/venv/bin/pip" install --upgrade pip --quiet
"$INSTALL_DIR/venv/bin/pip" install -r "$SCRIPT_DIR/requirements.txt" --quiet

echo "📁 Copiando archivos..."
cp "$SCRIPT_DIR/e46_monitor.py" "$INSTALL_DIR/"
if [ -f "$SCRIPT_DIR/e46_hud_bg.png" ]; then cp "$SCRIPT_DIR/e46_hud_bg.png" "$INSTALL_DIR/"; fi

mkdir -p "$BIN_DIR"
cat > "$BIN_DIR/e46-monitor" << LAUNCHER
#!/bin/bash
cd "$INSTALL_DIR"
exec "$INSTALL_DIR/venv/bin/python3" "$INSTALL_DIR/e46_monitor.py" "\$@"
LAUNCHER
chmod +x "$BIN_DIR/e46-monitor"

# 6. Instalar icono (SVG escalable)
mkdir -p "$ICON_DIR"
if [ -f "$SCRIPT_DIR/e46-icon.svg" ]; then
    cp "$SCRIPT_DIR/e46-icon.svg" "$ICON_DIR/e46-monitor.svg"
fi

mkdir -p "$DESKTOP_DIR"
cat > "$DESKTOP_DIR/e46-monitor.desktop" << DESKTOP
[Desktop Entry]
Name=E46 HUD Monitor
Comment=Diagnóstico K-Line para BMW E46
Exec=$BIN_DIR/e46-monitor
Icon=e46-monitor
Terminal=false
Type=Application
Categories=Utility;Diagnostic;
StartupNotify=true
DESKTOP
chmod +x "$DESKTOP_DIR/e46-monitor.desktop"

if command -v update-desktop-database &> /dev/null; then update-desktop-database "$DESKTOP_DIR" 2>/dev/null || true; fi
if command -v gtk-update-icon-cache &> /dev/null; then gtk-update-icon-cache -f -t "$HOME/.local/share/icons/hicolor" 2>/dev/null || true; fi

if ! groups | grep -qE '\b(uucp|dialout)\b'; then
    echo ""
    echo "⚠️  ATENCIÓN: No estás en el grupo 'uucp' ni 'dialout'."
    echo "   Ejecutá: sudo usermod -aG uucp \$USER"
    echo "   Y luego cerrá sesión y volvé a entrar."
fi
echo ""
echo "✅ ¡Instalación completa!"
echo "   Desde terminal: e46-monitor"
echo "   O buscá 'E46 HUD Monitor' en el menú."
