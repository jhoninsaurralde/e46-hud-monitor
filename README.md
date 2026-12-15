# E46 K-Line Monitor

HUD en Python + PySide6 para monitoreo de telemetria y diagnostico K-Line en BMW E46, con orientacion vertical/horizontal, editor visual de layout y empaquetado AppImage.

## Caracteristicas principales
- Estabilidad y conexion: reconexion automatica con backoff exponencial, validacion de puerto, cache del ultimo valor valido por PID, log en ~/.local/share/e46-monitor/e46-monitor.log y guardado automatico de sesion CSV al cerrar.
- Estado y alertas: watchdog SIN SENAL, estado ESPERANDO IGNICION, indicador de polling e histeresis en alertas de temperatura y DTC.
- Skins y HUD: paletas corporativas y breakcore, layouts por orientacion, editor simetrico de paneles (incluyendo b8 para ventana/editor) y generacion de AppImage.

## Atajos y controles
- F9: Modo Noche
- F10: Exportar CSV de DTC
- Doble clic: alternar pantalla completa

## Ejecucion y empaquetado
python3 e46_monitor.py
./build_appimage.sh
