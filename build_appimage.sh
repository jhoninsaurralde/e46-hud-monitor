#!/usr/bin/env bash
set -euo pipefail

cd "$HOME/e46_monitor_v1.0"

APP_NAME="E46_K-Line_Monitor"
OUT_APPIMAGE="$HOME/e46_monitor_v1.0/${APP_NAME}-x86_64.AppImage"
APPDIR="$HOME/e46_monitor_v1.0/AppDir"

echo "==> Limpiando builds previos..."
rm -rf build dist "$APPDIR"

echo "==> Empaquetando con PyInstaller..."
pyinstaller --noconfirm --onefile --windowed \
  --name "$APP_NAME" \
  --add-data "e46_hud_bg.png:." \
  --add-data "e46-icon.svg:." \
  e46_monitor.py

echo "==> Preparando AppDir..."
mkdir -p "$APPDIR/usr/bin" "$APPDIR/usr/share/applications" "$APPDIR/usr/share/icons/hicolor/scalable/apps"
cp "dist/$APP_NAME" "$APPDIR/usr/bin/$APP_NAME"
chmod +x "$APPDIR/usr/bin/$APP_NAME"
cp "e46-icon.svg" "$APPDIR/usr/share/icons/hicolor/scalable/apps/e46-monitor.svg"
cp "e46-icon.svg" "$APPDIR/e46-monitor.svg"

cat << 'DESKTOP' > "$APPDIR/e46-monitor.desktop"
[Desktop Entry]
Type=Application
Name=E46 K-Line Monitor
Exec=E46_K-Line_Monitor
Icon=e46-monitor
Categories=Utility;
Terminal=false
DESKTOP
cp "$APPDIR/e46-monitor.desktop" "$APPDIR/usr/share/applications/"

cat << 'APPRUN' > "$APPDIR/AppRun"
#!/usr/bin/env bash
HERE="$(dirname "$(readlink -f "${0}")")"
exec "$HERE/usr/bin/E46_K-Line_Monitor" "$@"
APPRUN
chmod +x "$APPDIR/AppRun"

echo "==> Generando AppImage..."
if command -v appimagetool >/dev/null 2>&1; then
  ARCH=x86_64 appimagetool --comp zstd "$APPDIR" "$OUT_APPIMAGE"
  chmod +x "$OUT_APPIMAGE"
  echo "==> Listo: $OUT_APPIMAGE"
else
  echo "AVISO: appimagetool no está en PATH. El binario quedó en dist/$APP_NAME"
fi
