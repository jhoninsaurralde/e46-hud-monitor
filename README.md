# E46 HUD Monitor

Monitor de diagnóstico K-Line para BMW E46 con interfaz HUD.

> **Nota del autor:** Este es un proyecto personal que hice como novato en Python y Qt, principalmente para uso propio en mi auto. No pretende ser una herramienta profesional ni competir con INPA, Tool32 ni software similar. Lo comparto por si a alguien más le sirve o quiere aprender de él. El código puede tener errores, malas prácticas y cosas que se podrían hacer mejor. Es lo que hay.

## ¿Qué es esto?

Una aplicación de escritorio hecha en Python con PySide6 que se conecta a un cable de diagnóstico VAG 409.1 KKL y muestra datos del motor en tiempo real sobre una imagen del auto, con un estilo visual tipo HUD.

## ¿Qué puede hacer?

Con el cable KKL sin modificar, esta app puede:

- Leer y borrar códigos de falla del motor (DME).
- Leer códigos de falla de la transmisión (EGS).
- Mostrar datos del motor en tiempo real.
- Mostrar el estado de los monitores OBD-II (Readiness).
- Exportar telemetría a CSV.

## Requisitos

- Linux
- Python 3.10 o superior
- pip
- Cable VAG 409.1 KKL
- Estar en el grupo `uucp` o `dialout`

## Instalación

```bash
git clone https://github.com/jhoninsaurralde/e46-hud-monitor.git
cd e46-hud-monitor
./install.sh
