#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
E46-320i // HUD K-Line Monitor con editor de HUD, JSON y animaciones.
"""

import collections
import csv
import datetime
import glob
import json
import logging
import math
import os
import sys
import time
from pathlib import Path

import serial
from PySide6.QtCore import QPointF, QRectF, Qt, QThread, QTimer, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontDatabase,
    QGuiApplication,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
    QShortcut,
)
from PySide6.QtWidgets import (
    QLayout,
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton, QSizeGrip,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

ECU_ADDR = 0x33
EGS_ADDR = 0x02

BG_IMAGE_PATH = Path.home() / "e46_hud_bg.png"
LAYOUT_FILE = Path.home() / ".e46_hud_layout.json"
BASE_LAYOUT_FILE = Path.home() / ".e46_hud_base.json"
LOG_DIR = Path.home() / ".local/share/e46-monitor"
LOG_PATH = LOG_DIR / "e46-monitor.log"

FONT_DIRS = [
    Path.home() / ".local/share/fonts",
    Path("/usr/share/fonts"),
    Path("/usr/local/share/fonts"),
]

WATCHDOG_TIMEOUT_S = 4.0
RECONNECT_DELAY_S = 5
TEMP_TREND_WINDOW_S = 90.0
HISTORY_LEN = 120
PHASE_DURATION = 6.0

_LOADED_MONO = "Monospace"
_LOADED_TITLE = "Sans Serif"

PIDS = [
    (0x05, "refrig", 1, lambda d: d[0] - 40, "°C"),
    (0x0C, "rpm", 2, lambda d: (d[0] * 256 + d[1]) / 4, "rpm"),
    (0x0F, "admision", 1, lambda d: d[0] - 40, "°C"),
    (0x04, "carga", 1, lambda d: d[0] * 100 / 255, "%"),
    (0x10, "maf", 2, lambda d: (d[0] * 256 + d[1]) / 100, "g/s"),
    (0x11, "mariposa", 1, lambda d: d[0] * 100 / 255, "%"),
    (0x06, "stft1", 1, lambda d: (d[0] - 128) * 100 / 128, "%"),
    (0x07, "ltft1", 1, lambda d: (d[0] - 128) * 100 / 128, "%"),
    (0x0B, "map", 1, lambda d: float(d[0]), "kPa"),
    (0x0D, "vel", 1, lambda d: float(d[0]), "km/h"),
    (0x0E, "avance", 1, lambda d: d[0] / 2.0 - 64.0, "°"),
    (0x1F, "run_s", 2, lambda d: float(d[0] * 256 + d[1]), "s"),
    (0x01, "readiness", 4, lambda d: d[0], "flags"),
]

PROBE_ADDRS = [
    (0x33, "OBD-II / DME"),
    (0x12, "DME / Motor"),
    (0x02, "EGS / Transmisión"),
    (0x56, "ABS / DSC"),
    (0xA4, "Airbag / SRS"),
    (0x80, "IKE / Cuadro"),
    (0xD0, "LCM / Luces"),
    (0x00, "ZKE / Carrocería"),
]

COLOR_BG = QColor(4, 7, 12, 255)
COLOR_CYAN = QColor(0, 240, 255)
COLOR_CYAN_DIM = QColor(0, 165, 185)
COLOR_TEAL = QColor(0, 190, 175)
COLOR_ORANGE = QColor(255, 145, 20)
COLOR_PURPLE = QColor(168, 85, 247)
COLOR_GREEN = QColor(80, 255, 140)
COLOR_RED = QColor(255, 45, 70)
COLOR_YELLOW = QColor(255, 215, 65)
COLOR_DIM = QColor(30, 58, 82)
COLOR_TEXT = QColor(220, 240, 255)
COLOR_TEXT_DIM = QColor(125, 165, 195)

SKINS = {
    "default": {
        "name": "DEFAULT",
        "bg_top": "#070c14",
        "bg_bot": "#0b1320",
        "panel_bg": "rgba(10, 18, 30, 195)",
        "panel_border": "rgba(0, 240, 255, 95)",
        "accent_primary": "#00f0ff",
        "accent_secondary": "#ff9114",
        "text_main": "#e8f4fc",
        "text_muted": "#8fb2c9",
        "chrome_hi": "rgba(180, 235, 255, 70)",
        "chrome_lo": "rgba(4, 9, 16, 210)",
    },
    "metaheart_y2k": {
        "name": "METAHEART Y2K",
        "bg_top": "#090714",
        "bg_bot": "#170c26",
        "panel_bg": "rgba(22, 14, 38, 205)",
        "panel_border": "#e8eeff",
        "accent_primary": "#ff2a9d",
        "accent_secondary": "#67f5ff",
        "text_main": "#f7f9ff",
        "text_muted": "#b8b4d9",
        "chrome_hi": "rgba(255, 255, 255, 155)",
        "chrome_lo": "rgba(10, 6, 20, 225)",
    },
    "cyberpunk_2077": {
        "name": "CYBERPUNK 2077",
        "bg_top": "#0A0B0E",
        "bg_bot": "#161922",
        "panel_bg": "rgba(22, 25, 34, 215)",
        "panel_border": "#FCEE0A",
        "accent_primary": "#00F0FF",
        "accent_secondary": "#FF003C",
        "text_main": "#FCEE0A",
        "text_muted": "#00F0FF",
        "chrome_hi": "rgba(252, 238, 10, 140)",
        "chrome_lo": "rgba(10, 11, 14, 225)",
    },
    "arasaka": {
        "name": "ARASAKA CORP",
        "bg_top": "#000000",
        "bg_bot": "#0b0e14",
        "panel_bg": "rgba(6, 8, 12, 235)",
        "panel_border": "rgba(255, 26, 46, 230)",
        "accent_primary": "#ff1a2e",
        "accent_secondary": "#c8102e",
        "text_main": "#eef2f7",
        "text_muted": "#8a94a6",
        "chrome_hi": "rgba(230, 238, 248, 190)",
        "chrome_lo": "rgba(0, 0, 0, 245)",
    },
    "kang_tao": {
        "name": "KANG TAO",
        "bg_top": "#0a0c10",
        "bg_bot": "#12161f",
        "panel_bg": "rgba(15, 19, 28, 200)",
        "panel_border": "rgba(255, 107, 0, 110)",
        "accent_primary": "#ff6b00",
        "accent_secondary": "#f5d042",
        "text_main": "#f4f6fa",
        "text_muted": "#9aa6b8",
        "chrome_hi": "rgba(255, 208, 120, 75)",
        "chrome_lo": "rgba(6, 8, 12, 220)",
    },
    "trauma_team": {
        "name": "TRAUMA TEAM",
        "bg_top": "#ffffff",
        "bg_bot": "#e8f1f5",
        "panel_bg": "rgba(248, 252, 255, 235)",
        "panel_border": "rgba(0, 168, 178, 230)",
        "accent_primary": "#00a8b2",
        "accent_secondary": "#ff7a00",
        "text_main": "#0b2a33",
        "text_muted": "#4d6f7a",
        "chrome_hi": "rgba(255, 70, 70, 200)",
        "chrome_lo": "rgba(10, 20, 24, 235)",
    },
    "militech": {
        "name": "MILITECH",
        "bg_top": "#0a140a",
        "bg_bot": "#16240f",
        "panel_bg": "rgba(14, 24, 12, 220)",
        "panel_border": "rgba(160, 255, 80, 190)",
        "accent_primary": "#a6ff2e",
        "accent_secondary": "#ffd166",
        "text_main": "#f0ffe2",
        "text_muted": "#8fb070",
        "chrome_hi": "rgba(200, 255, 140, 160)",
        "chrome_lo": "rgba(4, 8, 2, 235)",
    },
    "netwatch": {
        "name": "NETWATCH",
        "bg_top": "#000814",
        "bg_bot": "#001a3a",
        "panel_bg": "rgba(0, 14, 36, 225)",
        "panel_border": "rgba(0, 140, 255, 210)",
        "accent_primary": "#0088ff",
        "accent_secondary": "#ffb000",
        "text_main": "#cfeaff",
        "text_muted": "#5c93c4",
        "chrome_hi": "rgba(60, 170, 255, 200)",
        "chrome_lo": "rgba(0, 4, 12, 240)",
    },
    "biotechnica": {
        "name": "BIOTECHNICA",
        "bg_top": "#060e0a",
        "bg_bot": "#0b1912",
        "panel_bg": "rgba(9, 21, 15, 202)",
        "panel_border": "rgba(56, 224, 123, 105)",
        "accent_primary": "#38e07b",
        "accent_secondary": "#e2f1e7",
        "text_main": "#eaf7ef",
        "text_muted": "#8ab09a",
        "chrome_hi": "rgba(170, 245, 200, 75)",
        "chrome_lo": "rgba(4, 10, 7, 220)",
    },
    "maxtac": {
        "name": "MAXTAC",
        "bg_top": "#000000",
        "bg_bot": "#000000",
        "panel_bg": "rgba(0, 0, 0, 235)",
        "panel_border": "rgba(0, 170, 255, 220)",
        "accent_primary": "#00aaff",
        "accent_secondary": "#00aaff",
        "text_main": "#00aaff",
        "text_muted": "#0080cc",
        "chrome_hi": "rgba(0, 170, 255, 190)",
        "chrome_lo": "rgba(0, 0, 0, 245)",
    },
    "breakcore": {
        "name": "BREAKCORE GLITCH",
        "bg_top": "#120018",
        "bg_bot": "#1e0030",
        "panel_bg": "rgba(24, 0, 40, 220)",
        "panel_border": "rgba(255, 0, 200, 220)",
        "accent_primary": "#ff00c8",
        "accent_secondary": "#00ff9c",
        "text_main": "#eaff00",
        "text_muted": "#9a4dff",
        "chrome_hi": "rgba(0, 255, 156, 200)",
        "chrome_lo": "rgba(10, 0, 20, 240)",
    },
    "maelstrom": {
        "name": "MAELSTROM",
        "bg_top": "#160204",
        "bg_bot": "#2a060b",
        "panel_bg": "rgba(26, 8, 10, 220)",
        "panel_border": "rgba(255, 42, 58, 200)",
        "accent_primary": "#ff1e3c",
        "accent_secondary": "#ff8a3d",
        "text_main": "#ffe6ea",
        "text_muted": "#c46a7a",
        "chrome_hi": "rgba(255, 90, 110, 180)",
        "chrome_lo": "rgba(8, 0, 2, 235)",
    },
}

def _skin_qcolor(val, fallback: QColor) -> QColor:
    if not val:
        return QColor(fallback)
    s = str(val).strip()
    if s.startswith("rgba(") and s.endswith(")"):
        parts = [x.strip() for x in s[5:-1].split(",")]
        if len(parts) == 4:
            try:
                r, g, b = int(float(parts[0])), int(float(parts[1])), int(float(parts[2]))
                a = float(parts[3])
                alpha = int(a * 255) if a <= 1.0 and "." in parts[3] else int(float(parts[3]))
                return QColor(max(0, min(255, r)), max(0, min(255, g)), max(0, min(255, b)), max(0, min(255, alpha)))
            except ValueError:
                return QColor(fallback)
    c = QColor(s)
    return c if c.isValid() else QColor(fallback)

def get_active_skin(layout_cfg: dict) -> dict:
    key = str(layout_cfg.get("skin", "default") or "default")
    return SKINS.get(key, SKINS["default"])

DEFAULT_LAYOUT = {
  "win_geom": [59, 22, 1150, 630],
  "topbar": [0.1594, 0.009],
  "banner": [0.04, 0.88],
  "alerts_enabled": True,
  
  "corners": [0.0, 0.0, 18.0, 0.0, 0.0],"skin": "arasaka",
  "orientation": "horizontal",
  "style": {
    "hero_ratio": 0.57,
    "car_scale": 1.74,
    "car_x_off": 0.0,
    "car_y_off": 0.07,
    "banner_num_w": 68.0,
    "banner_gap": 21.0,
    "banner_scale": 1.0,
    "panel_title_size": 0.23,
    "panel_title_spacing": 0.8,
    "metric_val_size": 0.24,
    "metric_lbl_size": 0.22,
    "metric_text_gap": 0.0,
    "col_gap_shift": 10.0,
    "panel_height_scale": 0.88,
    "panel_gap_y": 8.0,
    "panel_pad_x": 12.0,
    "callout_scale": 1.15,
    "hud_shrink_y": 0.0
  },
  "callouts": {
    "thermal": {"gx": 0.5105, "gy": 0.3885, "lx": 0.2267, "ly": 0.1634, "label": "NÚCLEO TÉRMICO"},
    "chassis": {"gx": 0.8224, "gy": 0.4326, "lx": 0.7658, "ly": 0.2216, "label": "CHASIS / DTC"},
    "drivetrain": {"gx": 0.2653, "gy": 0.5277, "lx": 0.0369, "ly": 0.3549, "label": "TREN MOTRIZ"},
    "wheel": {"gx": 0.5579, "gy": 0.7776, "lx": 0.8412, "ly": 0.7684, "label": "RUEDA / 04"}
  },
  "groups": {
    "tel_mat": {"x": 0, "y": 0, "dw": -6, "dh": -68},
    "log": {"x": 88, "y": 54, "dw": -186, "dh": 44},
    "topo_sig": {"x": 214, "y": 72, "dw": 2, "dh": -8}
  },
  "editor_geom": [656, 505, 960, 480],
  "editor_boxes": {
    "b1": [8, 8, 226, 176],
    "b2": [242, 8, 226, 152],
    "b3": [476, 8, 232, 152],
    "b4": [8, 192, 226, 152],
    "b7": [8, 448, 226, 220],
    "b5": [242, 192, 226, 152],
    "b6": [476, 192, 232, 224],
    "right_box": [716, 8, 212, 275]
  },
  "orient_layouts": {
    "vertical": {
      "style": {
        "hero_ratio": 0.535,
        "car_scale": 1.74,
        "car_x_off": 0.0,
        "car_y_off": 0.105,
        "banner_num_w": 58.0,
        "banner_gap": 13.0,
        "banner_scale": 1.0,
        "panel_title_size": 0.4,
        "panel_title_spacing": 0.8,
        "metric_val_size": 0.44,
        "metric_lbl_size": 0.3,
        "metric_text_gap": -0.5,
        "col_gap_shift": 11.0,
        "panel_height_scale": 0.88,
        "panel_gap_y": 8.0,
        "panel_pad_x": 12.0,
        "callout_scale": 1.15,
        "hud_shrink_y": 0.0
      },
      "groups": {
        "tel_mat": {"x": 0, "y": 0, "dw": 0, "dh": 0},
        "log": {"x": 0, "y": 0, "dw": 0, "dh": 6},
        "topo_sig": {"x": 0, "y": 6, "dw": 0, "dh": 30}
      },
      "callouts": {
        "thermal": {"gx": 0.4656, "gy": 0.3655, "lx": 0.1907, "ly": 0.1856, "label": "NÚCLEO TÉRMICO"},
        "chassis": {"gx": 0.8224, "gy": 0.4326, "lx": 0.8369, "ly": 0.2179, "label": "CHASIS / DTC"},
        "drivetrain": {"gx": 0.2745, "gy": 0.4845, "lx": 0.0369, "ly": 0.3549, "label": "TREN MOTRIZ"},
        "wheel": {"gx": 0.5579, "gy": 0.7776, "lx": 0.8412, "ly": 0.7684, "label": "RUEDA / 04"}
      },
      "topbar": [0.02, 0.008],
      "banner": [0.03, 0.53],
      "win_geom": [1023, 29, 640, 839]
    },
    "horizontal": {
      "style": {
        "hero_ratio": 0.57,
        "car_scale": 1.74,
        "car_x_off": 0.0,
        "car_y_off": 0.07,
        "banner_num_w": 68.0,
        "banner_gap": 21.0,
        "banner_scale": 1.0,
        "panel_title_size": 0.23,
        "panel_title_spacing": 0.8,
        "metric_val_size": 0.24,
        "metric_lbl_size": 0.22,
        "metric_text_gap": 0.0,
        "col_gap_shift": 10.0,
        "panel_height_scale": 0.88,
        "panel_gap_y": 8.0,
        "panel_pad_x": 12.0,
        "callout_scale": 1.15,
        "hud_shrink_y": 0.0
      },
      "groups": {
        "tel_mat": {"x": 0, "y": 0, "dw": -6, "dh": -68},
        "log": {"x": 88, "y": 54, "dw": -186, "dh": 44},
        "topo_sig": {"x": 214, "y": 72, "dw": 2, "dh": -8}
      },
      "callouts": {
        "thermal": {"gx": 0.5105, "gy": 0.3885, "lx": 0.2267, "ly": 0.1634, "label": "NÚCLEO TÉRMICO"},
        "chassis": {"gx": 0.8224, "gy": 0.4326, "lx": 0.7658, "ly": 0.2216, "label": "CHASIS / DTC"},
        "drivetrain": {"gx": 0.2653, "gy": 0.5277, "lx": 0.0369, "ly": 0.3549, "label": "TREN MOTRIZ"},
        "wheel": {"gx": 0.5579, "gy": 0.7776, "lx": 0.8412, "ly": 0.7684, "label": "RUEDA / 04"}
      },
      "topbar": [0.1594, 0.009],
      "banner": [0.04, 0.88],
      "win_geom": [59, 22, 1150, 630]
    }
  }
}

PHASES = [
    {
        "num": "01",
        "id": "DISCOVER",
        "title": "ENLACE K-LINE ACTIVO",
        "sub": "Sincronismo 5-baud, keybytes y sondeo de módulos E46.",
        "color": COLOR_CYAN,
        "verify": "ENLACE OK",
        "route": "K-LINE 10400",
        "log": [
            ("INFO", "iniciando enlace ISO 9141-2"),
            ("INFO", "verificando keybytes ECU"),
            ("OK", "enlace K-Line listo"),
        ],
    },
    {
        "num": "02",
        "id": "POLLING",
        "title": "TELEMETRÍA MODO 01",
        "sub": "Lectura cíclica de RPM, temperatura, carga, MAF y velocidad.",
        "color": COLOR_YELLOW,
        "verify": "MUESTREO",
        "route": "DME 0x33",
        "log": [
            ("INFO", "solicitando PIDs modo 01"),
            ("INFO", "calculando tendencia térmica"),
            ("OK", "muestreo continuo activo"),
        ],
    },
    {
        "num": "03",
        "id": "DIAG",
        "title": "DIAGNÓSTICO DE MÓDULOS",
        "sub": "Lectura/borrado de DTCs y consulta de transmisión EGS.",
        "color": COLOR_ORANGE,
        "verify": "DIAGNÓSTICO",
        "route": "DME + EGS",
        "log": [
            ("INFO", "buscando códigos de falla"),
            ("INFO", "verificando persistencia DTC"),
            ("OK", "diagnóstico disponible"),
        ],
    },
    {
        "num": "04",
        "id": "STREAM",
        "title": "REGISTRO Y EXPORTACIÓN",
        "sub": "Historial de señales, log de eventos y exportación CSV.",
        "color": COLOR_GREEN,
        "verify": "STREAMING",
        "route": "CSV + LOG",
        "log": [
            ("OK", "buffers de señal sincronizados"),
            ("OK", "exportación CSV lista"),
            ("OK", "operación estable"),
        ],
    },
]


def setup_logging():
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("e46-monitor")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        fh = logging.FileHandler(LOG_PATH, encoding="utf-8")
        fh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
        logger.addHandler(fh)
    return logger


LOG = setup_logging()


def load_custom_fonts():
    global _LOADED_MONO, _LOADED_TITLE
    for base in FONT_DIRS:
        if not base.exists():
            continue
        for root, _, files in os.walk(base):
            for f in files:
                low = f.lower()
                if "sharetech" in low or "orbitron" in low:
                    fid = QFontDatabase.addApplicationFont(os.path.join(root, f))
                    if fid != -1:
                        fams = QFontDatabase.applicationFontFamilies(fid)
                        if fams:
                            if "sharetech" in low:
                                _LOADED_MONO = fams[0]
                            elif "orbitron" in low:
                                _LOADED_TITLE = fams[0]


def pick_font_px(fam, px_size, bold=False, letter_spacing=0.0):
    f = QFont(fam)
    f.setPixelSize(max(7, int(round(px_size))))
    f.setBold(bold)
    f.setStyleHint(QFont.Monospace)
    if letter_spacing != 0.0:
        f.setLetterSpacing(QFont.AbsoluteSpacing, float(letter_spacing))
    return f


def deep_merge_layout(base, override):
    out = json.loads(json.dumps(base))
    if not isinstance(override, dict):
        return out
    for k, v in override.items():
        if k not in out:
            continue
        if isinstance(out[k], dict) and isinstance(v, dict):
            for sk, sv in v.items():
                if sk in out[k]:
                    try:
                        if isinstance(out[k][sk], dict) and isinstance(sv, dict):
                            out[k][sk].update(sv)
                        elif isinstance(out[k][sk], float):
                            out[k][sk] = float(sv)
                        elif isinstance(out[k][sk], int) and not isinstance(out[k][sk], bool):
                            out[k][sk] = int(sv)
                        else:
                            out[k][sk] = sv
                    except Exception:
                        pass
        else:
            out[k] = v
    return out


def load_layout_file():
    if not LAYOUT_FILE.exists():
        return json.loads(json.dumps(DEFAULT_LAYOUT))
    try:
        data = json.loads(LAYOUT_FILE.read_text(encoding="utf-8"))
        return deep_merge_layout(DEFAULT_LAYOUT, data)
    except Exception as e:
        LOG.warning("No se pudo cargar %s: %s", LAYOUT_FILE, e)
        return json.loads(json.dumps(DEFAULT_LAYOUT))


def save_layout_file_atomic(cfg):
    try:
        LAYOUT_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = LAYOUT_FILE.with_suffix(".json.tmp")
        tmp_path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp_path, LAYOUT_FILE)
    except Exception as e:
        LOG.error("No se pudo guardar %s: %s", LAYOUT_FILE, e)


def set_latency_1(port):
    path = f"/sys/bus/usb-serial/devices/{os.path.basename(port)}/latency_timer"
    try:
        with open(path) as f:
            cur = f.read().strip()
        if cur != "1":
            with open(path, "w") as f:
                f.write("1")
    except Exception:
        pass


def esperar(t):
    while True:
        r = t - time.perf_counter()
        if r <= 0:
            return
        time.sleep(min(r * 0.8, 0.01))


def parse_dtc_bytes(data):
    tipos = ["P", "C", "B", "U"]
    codigos = []
    for i in range(0, len(data) - 1, 2):
        b1, b2 = data[i], data[i + 1]
        if b1 == 0x00 and b2 == 0x00:
            continue
        pref = tipos[(b1 >> 6) & 0x03]
        d1 = (b1 >> 4) & 0x03
        d2 = b1 & 0x0F
        d3 = (b2 >> 4) & 0x0F
        d4 = b2 & 0x0F
        codigos.append(f"{pref}{d1}{d2:X}{d3:X}{d4:X}")
    return codigos


def validate_port(port):
    if not port:
        return "No se seleccionó ningún puerto."
    if not os.path.exists(port):
        return f"El puerto {port} no existe. ¿Está conectado el cable?"
    if not os.access(port, os.R_OK | os.W_OK):
        return f"Sin permisos para {port}. ¿Estás en el grupo 'uucp' o 'dialout'?"
    return None


class KLineOBD:
    def __init__(self, port, txrx_cb=None):
        self.ser = serial.Serial(port, 10400, timeout=0.35)
        self.ser.break_condition = False
        self.txrx_cb = txrx_cb

    def log_txrx(self, direction, label, raw_bytes, extra=""):
        if self.txrx_cb:
            hx = raw_bytes.hex(" ").upper() if raw_bytes else "--"
            self.txrx_cb(f"{direction} [{label}] {hx} {extra}".strip())

    def close(self):
        try:
            self.ser.break_condition = False
            self.ser.close()
        except Exception:
            pass

    def send_bytes(self, payload):
        for b in payload:
            self.ser.write(bytes([b]))
            eco = self.ser.read(1)
            if eco != bytes([b]):
                raise IOError(f"Sin eco en byte {b:02X}")
            time.sleep(0.005)

    def init_addr(self, addr=ECU_ADDR, label="INIT"):
        s = self.ser
        s.break_condition = False
        s.timeout = 0.35
        s.reset_input_buffer()
        time.sleep(0.4)

        self.log_txrx("TX", f"{label} 5BAUD", bytes([addr]), "(init)")
        bits = [0] + [(addr >> i) & 1 for i in range(8)] + [1]
        t = time.perf_counter()
        for b in bits:
            s.break_condition = (b == 0)
            t += 0.2
            esperar(t)
        s.break_condition = False
        s.reset_input_buffer()

        s.timeout = 0.6
        sync = s.read(1)
        if sync != b"\x55":
            self.log_txrx("RX", label, sync, "NO_SYNC_0x55")
            raise IOError(f"Sin sincronismo 0x55 en addr {addr:02X}")
        kb = s.read(2)
        if len(kb) < 2:
            self.log_txrx("RX", label, sync + kb, "SHORT_KB")
            raise IOError("No llegaron keybytes")
        self.log_txrx("RX", label, sync + kb, f"KB={kb[0]:02X} {kb[1]:02X}")

        time.sleep(0.03)
        ack_byte = bytes([(~kb[1]) & 0xFF])
        self.log_txrx("TX", f"{label} ~KB2", ack_byte)
        self.send_bytes(ack_byte)

        inv = s.read(1)
        self.log_txrx("RX", f"{label} ~ADDR", inv)
        if inv != bytes([(~addr) & 0xFF]):
            raise IOError("Respuesta de dirección inválida")

        s.timeout = 0.35
        time.sleep(0.2)
        return kb

    def raw_frame(self, label="FRAME"):
        self.ser.timeout = 0.85
        first = self.ser.read(1)
        if not first:
            self.log_txrx("RX", label, b"", "TIMEOUT")
            raise IOError("Timeout esperando cabecera")
        self.ser.timeout = 0.25
        rest = self.ser.read(64)
        frame = first + rest
        self.log_txrx("RX", label, frame)
        if len(frame) < 5:
            raise IOError(f"Trama corta: {frame.hex()}")
        if (sum(frame[:-1]) & 0xFF) != frame[-1]:
            raise IOError(f"Checksum inválido: {frame.hex()}")
        return frame

    def req_pid(self, pid, n):
        msg = bytes([0x68, 0x6A, 0xF1, 0x01, pid])
        msg += bytes([sum(msg) & 0xFF])
        self.ser.reset_input_buffer()
        self.log_txrx("TX", f"PID {pid:02X}", msg)
        self.send_bytes(msg)
        frame = self.raw_frame(f"PID {pid:02X}")
        if frame[0] != 0x48 or frame[3] != 0x41 or frame[4] != pid:
            raise IOError(f"Respuesta inesperada PID {pid:02X}: {frame.hex()}")
        return frame[5:5 + n]

    def read_dtcs(self):
        msg = bytes([0x68, 0x6A, 0xF1, 0x03])
        msg += bytes([sum(msg) & 0xFF])
        self.ser.reset_input_buffer()
        self.log_txrx("TX", "DTC READ 03", msg)
        self.send_bytes(msg)
        try:
            frame = self.raw_frame("DTC READ 03")
        except IOError:
            return []
        if len(frame) >= 5 and frame[3] == 0x43:
            return parse_dtc_bytes(frame[4:-1])
        return []

    def read_dtcs_egs(self):
        original_addr = ECU_ADDR
        try:
            self.init_addr(EGS_ADDR, "EGS_0x02")
            msg = bytes([0x68, 0x6A, 0xF1, 0x03])
            msg += bytes([sum(msg) & 0xFF])
            self.ser.reset_input_buffer()
            self.log_txrx("TX", "EGS DTC READ 03", msg)
            self.send_bytes(msg)
            frame = self.raw_frame("EGS DTC READ 03")
            if len(frame) >= 5 and frame[3] == 0x43:
                return parse_dtc_bytes(frame[4:-1])
            return []
        except Exception:
            return []
        finally:
            try:
                self.init_addr(original_addr, "RESTORE_ENGINE")
            except Exception:
                pass

    def clear_dtcs(self):
        msg = bytes([0x68, 0x6A, 0xF1, 0x04])
        msg += bytes([sum(msg) & 0xFF])
        self.ser.reset_input_buffer()
        self.log_txrx("TX", "DTC CLR 04", msg)
        self.send_bytes(msg)
        try:
            frame = self.raw_frame("DTC CLR 04")
            return len(frame) >= 4 and frame[3] == 0x44
        except IOError:
            return False


class WorkerThread(QThread):
    log_signal = Signal(str)
    txrx_signal = Signal(str)
    sample_signal = Signal(dict)
    dtc_signal = Signal(str, object)
    status_signal = Signal(str)
    progress_signal = Signal(int, int)
    finished_signal = Signal()

    def __init__(self, port, interval_s):
        super().__init__()
        self.port = port
        self.interval_s = interval_s
        self.running = True
        self.pending_action = None
        self.reconnect_attempts = 0

    def request_action(self, action):
        self.pending_action = action

    def stop(self):
        self.running = False

    def run(self):
        err = validate_port(self.port)
        if err:
            LOG.error(err)
            self.log_signal.emit(err)
            self.status_signal.emit("ERROR DE PUERTO")
            self.finished_signal.emit()
            return

        set_latency_1(self.port)
        while self.running:
            k = None
            try:
                self.status_signal.emit("CONECTANDO")
                k = KLineOBD(self.port, txrx_cb=self.txrx_signal.emit)
                kb = k.init_addr(ECU_ADDR, "OBD_0x33")
                self.reconnect_attempts = 0
                LOG.info("Enlace establecido keybytes=%02X %02X", kb[0], kb[1])
                self.log_signal.emit(f"OK enlace establecido (keybytes {kb[0]:02X} {kb[1]:02X})")
                self.status_signal.emit("EN LÍNEA // K-LINE")

                last_poll = 0.0
                while self.running:
                    if self.pending_action == "read_dtc":
                        self.pending_action = None
                        self.status_signal.emit("LEYENDO DTC MOTOR")
                        codes_motor = k.read_dtcs()
                        self.status_signal.emit("LEYENDO DTC TRANSMISIÓN")
                        codes_egs = k.read_dtcs_egs()
                        self.dtc_signal.emit("read", {"motor": codes_motor, "egs": codes_egs})
                        LOG.info("DTC motor=%s egs=%s", codes_motor, codes_egs)
                        self.status_signal.emit("EN LÍNEA // K-LINE")

                    elif self.pending_action == "clear_verify_dtc":
                        self.pending_action = None
                        self.status_signal.emit("LEYENDO ANTES DE BORRAR")
                        before = k.read_dtcs()
                        self.status_signal.emit("BORRANDO MODO 04")
                        ok = k.clear_dtcs()
                        LOG.info("Borrar DTC -> %s", "ACK" if ok else "SIN ACK")
                        self.log_signal.emit(f"Borrar DTC -> {'ACK' if ok else 'SIN ACK'}")
                        time.sleep(1.5)
                        self.status_signal.emit("RE-VERIFICANDO DTC")
                        after = k.read_dtcs()
                        self.dtc_signal.emit("verify", [before, after])
                        LOG.info("Verify DTC before=%s after=%s", before, after)
                        self.status_signal.emit("EN LÍNEA // K-LINE")

                    elif self.pending_action == "probe_addrs":
                        self.pending_action = None
                        self.status_signal.emit("ESCANEANDO DIRECCIONES")
                        responded = []
                        for idx, (addr, name) in enumerate(PROBE_ADDRS):
                            if not self.running:
                                break
                            self.progress_signal.emit(idx + 1, len(PROBE_ADDRS))
                            try:
                                kb_p = k.init_addr(addr, f"ADDR_{addr:02X}")
                                responded.append(f"{addr:02X} ({name}) KB={kb_p[0]:02X}{kb_p[1]:02X}")
                                self.log_signal.emit(f"DIR {addr:02X} [{name}] RESPONDIÓ")
                            except Exception:
                                self.log_signal.emit(f"DIR {addr:02X} [{name}] sin respuesta")
                            time.sleep(0.25)
                        try:
                            k.init_addr(ECU_ADDR, "RESTORE_0x33")
                        except Exception:
                            pass
                        LOG.info("Scan direcciones: %s", responded)
                        self.log_signal.emit(
                            "Escaneo completo -> " + (", ".join(responded) if responded else "solo 0x33 / sin extra")
                        )
                        self.status_signal.emit("EN LÍNEA // K-LINE")

                    now = time.time()
                    if now - last_poll >= self.interval_s:
                        last_poll = now
                        row = {"hora": datetime.datetime.now().strftime("%H:%M:%S")}
                        total = len(PIDS)
                        for i, (pid, name, n, fn, _) in enumerate(PIDS):
                            if not self.running:
                                break
                            self.progress_signal.emit(i + 1, total)
                            try:
                                raw = k.req_pid(pid, n)
                                row[name] = round(fn(raw), 2)
                            except Exception:
                                row[name] = None
                            time.sleep(0.05)
                        self.progress_signal.emit(0, total)
                        self.sample_signal.emit(row)

                    time.sleep(0.04)
            except Exception as e:
                LOG.exception("Error en worker: %s", e)
                self.log_signal.emit(f"ERR enlace cerrado: {e}")
                if k:
                    k.close()
                if self.running:
                    self.reconnect_attempts += 1
                    if self.reconnect_attempts >= 3:
                        self.status_signal.emit("ESPERANDO IGNICIÓN")
                        self.log_signal.emit(
                            f"Sin respuesta tras {self.reconnect_attempts} intentos. "
                            f"Posible motor apagado. Reintento cada 30s."
                        )
                        if not os.path.exists(self.port):
                            while self.running and not os.path.exists(self.port):
                                time.sleep(1)
                        else:
                            time.sleep(30)
                    else:
                        delay = min(30, 2 ** min(self.reconnect_attempts, 4))
                        self.status_signal.emit(f"RECONECTANDO ({self.reconnect_attempts}) en {delay}s")
                        self.log_signal.emit(
                            f"Reintentando en {delay}s (intento {self.reconnect_attempts})"
                        )
                        if not os.path.exists(self.port):
                            self.log_signal.emit(f"Puerto {self.port} no existe, esperando reconexión...")
                            while self.running and not os.path.exists(self.port):
                                time.sleep(1)
                        else:
                            time.sleep(delay)
            finally:
                if k:
                    k.close()
        self.finished_signal.emit()


class TopControlBar(QWidget):
    connect_clicked = Signal()
    read_dtc_clicked = Signal()
    clear_verify_clicked = Signal()
    probe_clicked = Signal()
    csv_live_clicked = Signal()
    csv_dtc_clicked = Signal()
    reload_clicked = Signal()
    reset_clicked = Signal()
    alerts_toggled = Signal(bool)
    txrx_toggled = Signal(bool)
    move_toggled = Signal(bool)
    tune_toggled = Signal(bool)
    copy_clicked = Signal()
    appimage_clicked = Signal()

    def __init__(self, main_win):
        super().__init__(main_win)
        self.main_win = main_win
        self._drag_offset = None
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(
            """
            TopControlBar {
                background-color: rgba(6, 13, 22, 225);
                border: 1px solid rgba(0, 240, 255, 130);
                border-radius: 3px;
            }
            QPushButton {
                qproperty-sizePolicy: "Preferred, Fixed";
                background-color: rgba(0, 240, 255, 22);
                color: #00f0ff;
                border: 1px solid rgba(0, 240, 255, 130);
                padding: 3px 6px;
                font-family: 'Share Tech Mono', monospace;
                font-size: 9px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: rgba(0, 240, 255, 65);
                color: #ffffff;
            }
            QPushButton:checked {
                background-color: rgba(255, 145, 20, 145);
                border-color: #ff9114;
                color: #ffffff;
            }
            QPushButton:disabled {
                color: #64748b;
                border-color: rgba(30, 58, 82, 120);
            }
            QComboBox {
                background-color: rgba(10, 20, 32, 235);
                color: #e2e8f0;
                border: 1px solid rgba(0, 240, 255, 110);
                padding: 2px 4px;
                font-size: 9px;
            }
            QCheckBox {
                color: #cfe3f2;
                font-family: 'Share Tech Mono', monospace;
                font-size: 9px;
                padding-left: 2px;
            }
            QCheckBox::indicator {
                width: 10px;
                height: 10px;
                border: 1px solid #00f0ff;
                background: rgba(0, 0, 0, 150);
            }
            QCheckBox::indicator:checked {
                background: #00f0ff;
            }
            """
        )

        self._bar_root = QVBoxLayout(self)
        self._bar_root.setContentsMargins(6, 3, 6, 3)
        self._bar_root.setSpacing(3)
        self._bar_root.setSizeConstraint(QLayout.SetFixedSize)

        self._r1 = QHBoxLayout()
        self._r1.setContentsMargins(0, 0, 0, 0)
        self._r1.setSpacing(4)

        self._r2 = QHBoxLayout()
        self._r2.setContentsMargins(0, 0, 0, 0)
        self._r2.setSpacing(4)

        self._bar_root.addLayout(self._r1)
        self._bar_root.addLayout(self._r2)

        self.port_combo = QComboBox()
        self.port_combo.setMinimumWidth(95)
        self.btn_refresh = QPushButton("↻")
        self.btn_refresh.setFixedWidth(22)
        self.btn_refresh.clicked.connect(self.refresh_ports)

        self.btn_connect = QPushButton("F1 ON")
        self.btn_connect.clicked.connect(self.connect_clicked.emit)

        self.btn_read_dtc = QPushButton("F2 DTC")
        self.btn_read_dtc.clicked.connect(self.read_dtc_clicked.emit)

        self.btn_clear_dtc = QPushButton("F3 CLR")
        self.btn_clear_dtc.clicked.connect(self.clear_verify_clicked.emit)

        self.btn_probe = QPushButton("F4 SCAN")
        self.btn_probe.clicked.connect(self.probe_clicked.emit)

        self.btn_csv_live = QPushButton("F5 CSV")
        self.btn_csv_live.clicked.connect(self.csv_live_clicked.emit)

        self.btn_csv_dtc = QPushButton("CSV DTC")
        self.btn_csv_dtc.clicked.connect(self.csv_dtc_clicked.emit)

        self.btn_tune = QPushButton("F6 HUD")
        self.btn_tune.setCheckable(True)
        self.btn_tune.toggled.connect(self.tune_toggled.emit)

        self.btn_orient = QPushButton("ORIENT: V")

        self.btn_reload = QPushButton("IMG ↻")
        self.btn_reload.clicked.connect(self.reload_clicked.emit)

        self.btn_copy = QPushButton("JSON")
        self.btn_copy.clicked.connect(self.copy_clicked.emit)

        self.btn_appimage = QPushButton("APPIMAGE")
        self.btn_appimage.clicked.connect(self.appimage_clicked.emit)

        self.btn_reset = QPushButton("RST")
        self.btn_reset.clicked.connect(self.reset_clicked.emit)

        self.chk_alerts = QCheckBox(">=100°C")
        self.chk_alerts.setChecked(True)
        self.chk_alerts.toggled.connect(self.alerts_toggled.emit)

        self.chk_txrx = QCheckBox("TX/RX")
        self.chk_txrx.setChecked(False)
        self.chk_txrx.toggled.connect(self.txrx_toggled.emit)

        self._all_bar_widgets = [
            self.port_combo, self.btn_refresh, self.btn_connect, self.btn_read_dtc,
            self.btn_clear_dtc, self.btn_probe, self.btn_csv_live, self.btn_csv_dtc,
        self.btn_tune, self.btn_orient, self.btn_reload,
            self.btn_copy, self.btn_appimage, self.btn_reset, self.chk_alerts, self.chk_txrx,
        ]
        for w in self._all_bar_widgets:
            w.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

        self.apply_orientation_layout("horizontal")

        self.refresh_ports()
        self.set_diag_enabled(False)
        self.adjustSize()


    def _clear_layout_items(self, layout):
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(self)

    def apply_orientation_layout(self, ori: str):
        if not hasattr(self, "_bar_root"):
            return
        self._clear_layout_items(self._r1)
        self._clear_layout_items(self._r2)
        if ori == "vertical":
            row1_items = [
                self.port_combo, self.btn_refresh, self.btn_connect,
                self.btn_read_dtc, self.btn_clear_dtc, self.btn_probe,
                self.btn_csv_live, self.btn_csv_dtc,
            ]
            row2_items = [
        self.btn_tune, self.btn_orient,
                self.btn_reload, self.btn_copy, self.btn_appimage, self.btn_reset,
                self.chk_alerts, self.chk_txrx,
            ]
            for w in row1_items:
                self._r1.addWidget(w)
            for w in row2_items:
                self._r2.addWidget(w)
        else:
            for w in self._all_bar_widgets:
                self._r1.addWidget(w)
        self._bar_root.invalidate()
        self._bar_root.activate()
        self.adjustSize()
    def refresh_ports(self):
        cur = self.port_combo.currentText()
        self.port_combo.clear()
        ports = sorted(glob.glob("/dev/ttyUSB*")) + sorted(glob.glob("/dev/ttyACM*"))
        self.port_combo.addItems(ports if ports else ["/dev/ttyUSB0"])
        if cur:
            idx = self.port_combo.findText(cur)
            if idx >= 0:
                self.port_combo.setCurrentIndex(idx)

    def set_monitoring(self, m):
        self.btn_connect.setText("F1 OFF" if m else "F1 ON")

    def set_diag_enabled(self, en):
        self.btn_read_dtc.setEnabled(en)
        self.btn_clear_dtc.setEnabled(en)
        self.btn_probe.setEnabled(en)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._drag_offset = event.position()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_offset is not None and (event.buttons() & Qt.LeftButton):
            parent = self.parentWidget()
            if parent and parent.width() > 0 and parent.height() > 0:
                nx = event.globalPosition().x() - parent.mapToGlobal(QPointF(0, 0)).x() - self._drag_offset.x()
                ny = event.globalPosition().y() - parent.mapToGlobal(QPointF(0, 0)).y() - self._drag_offset.y()
                nx = max(4.0, min(parent.width() - self.width() - 4.0, nx))
                ny = max(4.0, min(parent.height() - self.height() - 4.0, ny))
                self.move(int(nx), int(ny))
                self.main_win.layout_cfg["topbar"] = [
                    round(nx / parent.width(), 4),
                    round(ny / parent.height(), 4),
                ]
                save_layout_file_atomic(self.main_win.layout_cfg)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._drag_offset is not None:
            self._drag_offset = None
            event.accept()
            return
        super().mouseReleaseEvent(event)



def _make_win_control_bar(parent, on_minimize, on_close, accent="#00f0ff"):
    bar = QWidget(parent)
    bar.setAttribute(Qt.WA_StyledBackground, True)
    bar.setStyleSheet("background: transparent; border: none;")
    lay = QHBoxLayout(bar)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(4)

    btn_min = QPushButton("_", bar)
    btn_min.setFixedSize(24, 22)
    btn_min.setToolTip("Minimizar")
    btn_min.setStyleSheet(
        f"QPushButton {{ background: rgba(14, 24, 38, 210); color: {accent}; "
        f"border: 1px solid rgba(255, 255, 255, 45); font-size: 11px; font-weight: bold; padding: 0; }}"
        f"QPushButton:hover {{ background: rgba(255, 255, 255, 30); border: 1px solid {accent}; }}"
    )
    btn_min.clicked.connect(on_minimize)

    btn_cls = QPushButton("X", bar)
    btn_cls.setFixedSize(24, 22)
    btn_cls.setToolTip("Cerrar")
    btn_cls.setStyleSheet(
        "QPushButton { background: rgba(38, 14, 22, 210); color: #ff5c77; "
        "border: 1px solid rgba(255, 92, 119, 85); font-size: 11px; font-weight: bold; padding: 0; }"
        "QPushButton:hover { background: rgba(255, 55, 90, 170); color: #ffffff; border: 1px solid #ff5c77; }"
    )
    btn_cls.clicked.connect(on_close)

    lay.addWidget(btn_min)
    lay.addWidget(btn_cls)
    bar.adjustSize()
    return bar

def _make_box(title):
    box = QFrame()
    box.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
    box.setStyleSheet(
        "QFrame { background: rgba(12, 22, 34, 170); border: 1px solid rgba(0, 240, 255, 55); }"
    )
    lay = QVBoxLayout(box)
    lay.setContentsMargins(7, 6, 7, 6)
    lay.setSpacing(3)
    lbl = QLabel(title)
    lbl.setStyleSheet(
        "color: #ff9114; font-weight: bold; font-size: 10px; border: none; "
        "padding-bottom: 2px; border-bottom: 1px solid rgba(255, 145, 20, 120);"
    )
    lay.addWidget(lbl)
    form = QFormLayout()
    form.setSpacing(3)
    form.setContentsMargins(0, 2, 0, 0)
    lay.addLayout(form)
    return box, form


class _DraggableBox(QFrame):
    moved_box = Signal(str, int, int)

    def __init__(self, box_key, title, parent=None):
        super().__init__(parent)
        self.box_key = box_key
        self._edit_mode = False
        self._drag_origin = None
        self._box_origin = None
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._apply_style()

        self.outer = QVBoxLayout(self)
        self.outer.setContentsMargins(7, 6, 7, 7)
        self.outer.setSpacing(5)

        self.lbl_title = QLabel(title)
        self.lbl_title.setStyleSheet(
            "color: #ff9114; font-weight: bold; font-size: 10px; "
            "padding-bottom: 2px; border-bottom: 1px solid rgba(255, 145, 20, 120);"
        )
        self.outer.addWidget(self.lbl_title)

        self.form = QFormLayout()
        self.form.setContentsMargins(0, 2, 0, 0)
        self.form.setHorizontalSpacing(6)
        self.form.setVerticalSpacing(2)
        self.form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        self.outer.addLayout(self.form)

    def _apply_style(self):
        if self._edit_mode:
            self.setStyleSheet(
                "_DraggableBox { background: rgba(20, 34, 52, 215); border: 1px dashed #00f0ff; }"
            )
        else:
            self.setStyleSheet(
                "_DraggableBox { background: rgba(12, 22, 34, 175); border: 1px solid rgba(0, 240, 255, 75); }"
            )

    def set_edit_mode(self, enabled: bool):
        self._edit_mode = bool(enabled)
        self._apply_style()
        self.setCursor(Qt.OpenHandCursor if self._edit_mode else Qt.ArrowCursor)

    def mousePressEvent(self, event):
        if self._edit_mode and event.button() == Qt.LeftButton:
            self._drag_origin = event.globalPosition().toPoint()
            self._box_origin = self.pos()
            self.setCursor(Qt.ClosedHandCursor)
            self.raise_()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._edit_mode and self._drag_origin is not None and self._box_origin is not None:
            delta = event.globalPosition().toPoint() - self._drag_origin
            nx = max(4, self._box_origin.x() + delta.x())
            ny = max(4, self._box_origin.y() + delta.y())
            self.move(nx, ny)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._edit_mode and self._drag_origin is not None:
            self.setCursor(Qt.OpenHandCursor)
            self._drag_origin = None
            self._box_origin = None
            self.moved_box.emit(self.box_key, self.x(), self.y())
            event.accept()
            return
        super().mouseReleaseEvent(event)


class TuningPanel(QFrame):
    closed_window = Signal()

    DEFAULT_BOX_RECTS = {
        "b1": [8, 8, 224, 152],
        "b2": [240, 8, 224, 152],
        "b3": [472, 8, 224, 152],
        "b4": [8, 168, 224, 152],
        "b5": [240, 168, 224, 152],
        "b6": [472, 168, 224, 152],
        "b7": [8, 328, 224, 152],
        "b8": [240, 328, 224, 152],
        "right_box": [704, 8, 224, 472],
    }

    def __init__(self, main_win):
        super().__init__(None, Qt.Window | Qt.FramelessWindowHint)
        self._win_drag_pos = None
        self.main_win = main_win
        self._edit_boxes_mode = False
        self.setWindowTitle("EDITOR DEL HUD // E46-320i [F6]")
        self.resize(960, 440)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(
            """
            TuningPanel {
                background: rgba(8, 15, 24, 250);
                border: 1px solid #ff9114;
                color: #e8f4fc;
            }
            QLabel { color: #cfe3f2; font-size: 10px; border: none; background: transparent; }
            QDoubleSpinBox {
                background: rgba(16, 28, 42, 240);
                color: #00f0ff;
                border: 1px solid rgba(0, 240, 255, 110);
                padding: 2px 4px;
                font-size: 10px;
            }
            QPushButton {
                background: rgba(255, 145, 20, 45);
                color: #ffffff;
                border: 1px solid #ff9114;
                padding: 4px 8px;
                font-size: 10px;
                font-weight: bold;
            }
            QPushButton:hover { background: rgba(255, 145, 20, 95); }
            QScrollArea { border: none; background: transparent; }
            """
        )

        self.sync_orientation_combo()
        cfg = self.main_win.layout_cfg
        st = cfg.get("style", {})
        wg = cfg.get("win_geom", DEFAULT_LAYOUT["win_geom"])
        bn = cfg.get("banner", DEFAULT_LAYOUT["banner"])
        gr = cfg.get("groups", DEFAULT_LAYOUT["groups"])

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        top_row = QHBoxLayout()
        hdr = QLabel("EDITOR HUD E46 — ARRASTRÁ CALLOUTS O AJUSTÁ PARÁMETROS")
        hdr.setStyleSheet("color: #ff9114; font-weight: bold; font-size: 10px;")

        self.btn_skin = QPushButton("SKIN: DEFAULT")
        self.btn_skin.clicked.connect(self.main_win.toggle_skin)
        top_row.addWidget(self.btn_skin)


        self.btn_close = QPushButton("CERRAR [F6]")
        self.btn_close.clicked.connect(self.hide)

        self._size_grip = QSizeGrip(self)
        self._size_grip.setFixedSize(16, 16)

        top_row.addWidget(hdr)
        top_row.addStretch()
        top_row.addWidget(self.btn_close)
        self._tp_win_controls = _make_win_control_bar(self, self.showMinimized, self.close, accent='#ff9114')
        top_row.addWidget(self._tp_win_controls)
        root.addLayout(top_row)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        self.canvas_area = QWidget()
        self.canvas_area.setMinimumSize(936, 425)
        scroll.setWidget(self.canvas_area)
        root.addWidget(scroll)

        self.b1 = _DraggableBox("b1", "1 · AUTO / HERO", self.canvas_area)
        self.sp_car_x = self._dspin(st.get("car_x_off", 0.0) * 100.0, -40.0, 40.0, 0.5)
        self.sp_car_y = self._dspin(st.get("car_y_off", 0.105) * 100.0, -40.0, 40.0, 0.5)
        self.sp_car_scale = self._dspin(st.get("car_scale", 1.74), 0.40, 2.50, 0.01)
        self.sp_hero = self._dspin(st.get("hero_ratio", 0.535), 0.25, 0.78, 0.005)
        self.sp_hud_shrink = self._dspin(st.get("hud_shrink_y", 0.0) * 100.0, 0.0, 35.0, 0.5)
        self.b1.form.addRow("Auto X (%):", self.sp_car_x)
        self.b1.form.addRow("Auto Y (%):", self.sp_car_y)
        self.b1.form.addRow("Escala auto:", self.sp_car_scale)
        self.b1.form.addRow("Alto hero:", self.sp_hero)
        self.b1.form.addRow("Recorte (%):", self.sp_hud_shrink)

        self.b2 = _DraggableBox("b2", "2 · BANNER DE FASE", self.canvas_area)
        self.sp_banner_x = self._dspin(bn[0] if len(bn) > 0 else 0.03, 0.0, 0.80, 0.005)
        self.sp_banner_y = self._dspin(bn[1] if len(bn) > 1 else 0.53, 0.05, 0.96, 0.005)
        self.sp_num_w = self._dspin(st.get("banner_num_w", 58.0), 25.0, 140.0, 1.0)
        self.sp_gap = self._dspin(st.get("banner_gap", 13.0), 0.0, 60.0, 1.0)
        self.b2.form.addRow("Banner X:", self.sp_banner_x)
        self.b2.form.addRow("Banner Y:", self.sp_banner_y)
        self.b2.form.addRow("Ancho núm.:", self.sp_num_w)
        self.b2.form.addRow("Separación:", self.sp_gap)
        self.sp_banner_scale = self._dspin(st.get("banner_scale", 1.0), 0.5, 2.5, 0.05)
        self.b2.form.addRow("Escala:", self.sp_banner_scale)

        gtm = gr.get("tel_mat", {"x": 0, "y": 0, "dw": 0, "dh": 0})
        self.b3 = _DraggableBox("b3", "3 · TELEMETRÍA + DTCs", self.canvas_area)
        self.sp_tm_x = self._dspin(gtm.get("x", 0), -250.0, 250.0, 2.0)
        self.sp_tm_y = self._dspin(gtm.get("y", 0), -250.0, 250.0, 2.0)
        self.sp_tm_w = self._dspin(gtm.get("dw", 0), -200.0, 260.0, 2.0)
        self.sp_tm_h = self._dspin(gtm.get("dh", 0), -180.0, 240.0, 2.0)
        self.b3.form.addRow("Mover X (px):", self.sp_tm_x)
        self.b3.form.addRow("Mover Y (px):", self.sp_tm_y)
        self.b3.form.addRow("Ancho dW:", self.sp_tm_w)
        self.b3.form.addRow("Alto dH:", self.sp_tm_h)

        glg = gr.get("log", {"x": 0, "y": 0, "dw": 0, "dh": 6})
        self.b4 = _DraggableBox("b4", "4 · REGISTRO DE OPERACIONES", self.canvas_area)
        self.sp_lg_x = self._dspin(glg.get("x", 0), -250.0, 250.0, 2.0)
        self.sp_lg_y = self._dspin(glg.get("y", 0), -250.0, 250.0, 2.0)
        self.sp_lg_w = self._dspin(glg.get("dw", 0), -200.0, 260.0, 2.0)
        self.sp_lg_h = self._dspin(glg.get("dh", 6), -180.0, 240.0, 2.0)
        self.b4.form.addRow("Mover X (px):", self.sp_lg_x)
        self.b4.form.addRow("Mover Y (px):", self.sp_lg_y)
        self.b4.form.addRow("Ancho dW:", self.sp_lg_w)
        self.b4.form.addRow("Alto dH:", self.sp_lg_h)

        gts = gr.get("topo_sig", {"x": 0, "y": 6, "dw": 0, "dh": 30})
        self.b5 = _DraggableBox("b5", "5 · TOPOLOGÍA + SEÑAL", self.canvas_area)
        self.sp_ts_x = self._dspin(gts.get("x", 0), -250.0, 250.0, 2.0)
        self.sp_ts_y = self._dspin(gts.get("y", 6), -250.0, 250.0, 2.0)
        self.sp_ts_w = self._dspin(gts.get("dw", 0), -200.0, 260.0, 2.0)
        self.sp_ts_h = self._dspin(gts.get("dh", 30), -180.0, 240.0, 2.0)
        self.b5.form.addRow("Mover X (px):", self.sp_ts_x)
        self.b5.form.addRow("Mover Y (px):", self.sp_ts_y)
        self.b5.form.addRow("Ancho dW:", self.sp_ts_w)
        self.b5.form.addRow("Alto dH:", self.sp_ts_h)

        from PySide6.QtWidgets import QFormLayout
        self.b6 = _DraggableBox("b6", "6 · TEXTOS", self.canvas_area)
        self.sp_val_size = self._dspin(st.get("metric_val_size", 0.44), 0.12, 0.55, 0.01)
        self.sp_lbl_size = self._dspin(st.get("metric_lbl_size", 0.30), 0.10, 0.45, 0.01)
        self.sp_pt_size = self._dspin(st.get("panel_title_size", 0.40), 0.18, 0.75, 0.01)
        self.sp_text_gap = self._dspin(st.get("metric_text_gap", -0.5), -6.0, 18.0, 0.5)
        self.sp_gap_shift = self._dspin(st.get("col_gap_shift", 11.0), -50.0, 50.0, 1.0)
        self.b6.form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        self.b6.form.addRow("Valores:", self.sp_val_size)
        self.b6.form.addRow("Etiquetas:", self.sp_lbl_size)
        self.b6.form.addRow("Títulos:", self.sp_pt_size)
        self.b6.form.addRow("Sep. txt:", self.sp_text_gap)
        self.b6.form.addRow("Sep. col:", self.sp_gap_shift)

        # NUEVA CAJA b8: TAMAÑOS DE VENTANA Y EDITOR
        self.b8 = _DraggableBox("b8", "8 · VENTANA Y EDITOR", self.canvas_area)
        self.sp_win_w = self._dspin(wg[2] if len(wg) > 2 else 640, 520, 2560, 10.0)
        self.sp_win_h = self._dspin(wg[3] if len(wg) > 3 else 839, 520, 1600, 10.0)
        self.sp_ed_w = self._dspin(float(self.width()), 480.0, 2560.0, 20.0)
        self.sp_ed_h = self._dspin(float(self.height()), 280.0, 1600.0, 20.0)
        self.sp_ed_w.valueChanged.connect(self._on_editor_size_changed)
        self.sp_ed_h.valueChanged.connect(self._on_editor_size_changed)
        self.b8.form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        self.b8.form.addRow("Ancho HUD:", self.sp_win_w)
        self.b8.form.addRow("Alto HUD:", self.sp_win_h)
        self.b8.form.addRow("Ancho ed.:", self.sp_ed_w)
        self.b8.form.addRow("Alto ed.:", self.sp_ed_h)

        crn = cfg.get("corners", [0.0, 0.0, 18.0, 0.0, 0.0])
        if not isinstance(crn, (list, tuple)) or len(crn) < 5:
            crn = [0.0, 0.0, 18.0, 0.0, 0.0]
        self.b7 = _DraggableBox("b7", "7 · ESQUINAS HUD", self.canvas_area)
        self.b7.outer.setContentsMargins(7, 6, 7, 7)
        self.b7.outer.setSpacing(5)
        self.b7.form.setContentsMargins(0, 2, 0, 0)
        self.b7.form.setHorizontalSpacing(6)
        self.b7.form.setVerticalSpacing(2)
        self.sp_corner_dx = self._dspin(crn[0], -120.0, 120.0, 1.0)
        self.sp_corner_dy = self._dspin(crn[1], -120.0, 120.0, 1.0)
        self.sp_corner_len = self._dspin(crn[2], 4.0, 60.0, 1.0)
        self.sp_corner_sep_x = self._dspin(crn[3], -100.0, 100.0, 1.0)
        self.sp_corner_sep_y = self._dspin(crn[4], -100.0, 100.0, 1.0)
        self.b7.form.addRow("Esq X:", self.sp_corner_dx)
        self.b7.form.addRow("Esq Y:", self.sp_corner_dy)
        self.b7.form.addRow("Largo esq:", self.sp_corner_len)
        self.b7.form.addRow("Sep. X:", self.sp_corner_sep_x)
        self.b7.form.addRow("Sep. Y:", self.sp_corner_sep_y)

        def _sync_boxes_symmetry():
            ref = self.b4 if hasattr(self, "b4") else (self.b5 if hasattr(self, "b5") else None)
            if ref is None:
                return
            ref_om = ref.outer.contentsMargins()
            ref_osp = ref.outer.spacing()
            ref_fm = ref.form.contentsMargins()
            ref_fh = max(8, ref.form.horizontalSpacing())
            ref_fv = max(6, ref.form.verticalSpacing())
            lbl_w = 82

            boxes = [
                getattr(self, name, None)
                for name in ("b1", "b2", "b3", "b4", "b5", "b6", "b7", "b8", "right_box")
            ]
            for box in boxes:
                if box is None or not hasattr(box, "outer") or not hasattr(box, "form"):
                    continue
                box.outer.setContentsMargins(ref_om.left(), ref_om.top(), ref_om.right(), ref_om.bottom())
                box.outer.setSpacing(ref_osp)
                box.form.setContentsMargins(ref_fm.left(), ref_fm.top(), ref_fm.right(), ref_fm.bottom())
                box.form.setHorizontalSpacing(ref_fh)
                box.form.setVerticalSpacing(ref_fv)
                box.form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
                box.form.setRowWrapPolicy(QFormLayout.DontWrapRows)
                for r in range(box.form.rowCount()):
                    l_it = box.form.itemAt(r, QFormLayout.LabelRole)
                    if l_it and l_it.widget():
                        l_it.widget().setMinimumWidth(lbl_w)
                        l_it.widget().setMaximumWidth(lbl_w)
                    f_it = box.form.itemAt(r, QFormLayout.FieldRole)
                    if f_it and f_it.widget():
                        w = f_it.widget()
                        w.setMinimumWidth(64)
                        w.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        self._sync_boxes_symmetry = _sync_boxes_symmetry
        self._sync_boxes_symmetry()
        self.right_box = _DraggableBox("right_box", "ESTADO / RESPALDO", self.canvas_area)
        desc = QLabel("Guardá estado para fijar cambios o copiá JSON/código.")
        desc.setWordWrap(True)
        self.right_box.outer.addWidget(desc)

        self.btn_save_state = QPushButton("GUARDAR ESTADO")
        self.btn_save_state.setStyleSheet(
            "background: rgba(80, 255, 140, 28); color: #50ff8c; border: 1px solid #50ff8c; padding: 6px; font-weight: bold;"
        )
        self.btn_save_state.clicked.connect(self.main_win.save_current_as_base)
        self.right_box.outer.addWidget(self.btn_save_state)
        from PySide6.QtWidgets import QComboBox
        lbl_ori = QLabel("Orientación HUD:")
        self.cmb_orientation = QComboBox(self)
        self.cmb_orientation.addItem("Vertical", "vertical")
        self.cmb_orientation.addItem("Horizontal", "horizontal")
        self.cmb_orientation.currentIndexChanged.connect(self._on_orientation_combo_changed)
        self.right_box.outer.addWidget(lbl_ori)
        self.right_box.outer.addWidget(self.cmb_orientation)

        self.btn_reset_boxes = QPushButton("RESET CUADROS")
        self.btn_reset_boxes.clicked.connect(self.reset_editor_boxes)
        self.right_box.outer.addWidget(self.btn_reset_boxes)

        self.btn_copy_json = QPushButton("COPIAR JSON")
        self.btn_copy_json.setStyleSheet(
            "background: rgba(0, 240, 255, 35); color: #00f0ff; border: 1px solid #00f0ff; padding: 6px; font-weight: bold;"
        )
        self.btn_copy_json.clicked.connect(self.main_win.copy_layout_json)
        self.right_box.outer.addWidget(self.btn_copy_json)

        self.btn_copy_code = QPushButton("COPIAR CÓDIGO")
        self.btn_copy_code.setStyleSheet(
        "background: rgba(255, 145, 20, 35); color: #ff9114; border: 1px solid #ff9114; padding: 6px; font-weight: bold;"
        )
        self.btn_copy_code.clicked.connect(self.main_win.copy_full_code)
        self.right_box.outer.addWidget(self.btn_copy_code)

        self.btn_backup_desk = QPushButton("BACKUP COMPLETO")
        self.btn_backup_desk.clicked.connect(self.main_win.backup_layout_to_desktop)
        self.right_box.outer.addWidget(self.btn_backup_desk)

        self.lbl_copy_status = QLabel("Listo.")
        self.lbl_copy_status.setWordWrap(True)
        self.lbl_copy_status.setStyleSheet("color: #50ff8c; font-size: 9px;")
        self.right_box.outer.addWidget(self.lbl_copy_status)

        self._boxes = {
        "b1": self.b1,
        "b2": self.b2,
        "b3": self.b3,
        "b4": self.b4,
        "b7": self.b7,
        "b5": self.b5,
        "b6": self.b6,
        "b8": self.b8,
        "right_box": self.right_box,
        }
        for key, bx in self._boxes.items():
            bx.moved_box.connect(self._on_box_moved)

            self.sync_orientation_combo()
        if hasattr(self, "lbl_copy_status"):
            ori_lbl = "HORIZONTAL" if str(cfg.get("orientation", "vertical")).lower() == "horizontal" else "VERTICAL"
            self.lbl_copy_status.setText(f"Orientación activa: {ori_lbl}")
        crn = cfg.get("corners", [0.0, 0.0, 18.0, 0.0, 0.0])
        if isinstance(crn, (list, tuple)) and len(crn) >= 5 and hasattr(self, "sp_corner_dx"):
            for _sb, _v in (
                (self.sp_corner_dx, crn[0]),
                (self.sp_corner_dy, crn[1]),
                (self.sp_corner_len, crn[2]),
                (self.sp_corner_sep_x, crn[3]),
                (self.sp_corner_sep_y, crn[4]),
            ):
                _sb.blockSignals(True)
                _sb.setValue(float(_v))
                _sb.blockSignals(False)
            self._apply_box_geometries()

        for sp in (
            self.sp_car_x, self.sp_car_y, self.sp_car_scale, self.sp_hero, self.sp_hud_shrink,
            self.sp_banner_x, self.sp_banner_y, self.sp_num_w, self.sp_gap,
            self.sp_tm_x, self.sp_tm_y, self.sp_tm_w, self.sp_tm_h,
            self.sp_lg_x, self.sp_lg_y, self.sp_lg_w, self.sp_lg_h,
            self.sp_ts_x, self.sp_ts_y, self.sp_ts_w, self.sp_ts_h,
            self.sp_val_size, self.sp_lbl_size, self.sp_pt_size,
            self.sp_text_gap, self.sp_gap_shift,
        ):
            sp.valueChanged.connect(self._on_changed)

        self.sp_win_w.valueChanged.connect(self._on_win_size_changed)
        for _csp in (self.sp_corner_dx, self.sp_corner_dy, self.sp_corner_len, self.sp_corner_sep_x, self.sp_corner_sep_y):
            _csp.valueChanged.connect(self._on_corner_params_changed)
            self.sp_win_h.valueChanged.connect(self._on_win_size_changed)

    def _apply_box_geometries(self):
        saved = self.main_win.layout_cfg.get("editor_boxes", {})
        max_r, max_b = 936, 425
        for key, bx in self._boxes.items():
            rect = saved.get(key) or self.DEFAULT_BOX_RECTS.get(key) or [8, 352, 226, 220]
            x, y, w, h = int(rect[0]), int(rect[1]), int(rect[2]), int(rect[3])
            bx.setGeometry(x, y, w, h)
            max_r = max(max_r, x + w + 12)
            max_b = max(max_b, y + h + 12)
        self.canvas_area.setMinimumSize(max_r, max_b)

    def _toggle_move_boxes(self, checked: bool):
        self._edit_boxes_mode = bool(checked)
        for bx in self._boxes.values():
            bx.set_edit_mode(self._edit_boxes_mode)
        self.lbl_copy_status.setText(
            "Modo mover activo: arrastrá cuadros y usá GUARDAR ESTADO."
            if self._edit_boxes_mode else "Modo mover desactivado."
        )

    def _on_box_moved(self, key: str, x: int, y: int):
        boxes = self.main_win.layout_cfg.setdefault("editor_boxes", {})
        cur = boxes.get(key) or list(self.DEFAULT_BOX_RECTS.get(key) or [8, 352, 226, 220])
        boxes[key] = [int(x), int(y), int(cur[2]), int(cur[3])]
        save_layout_file_atomic(self.main_win.layout_cfg)
        self.lbl_copy_status.setText(f"Cuadro {key} movido -> GUARDAR ESTADO.")

    def _dspin(self, val, lo, hi, step):
        sb = QDoubleSpinBox(self)
        sb.setRange(lo, hi)
        sb.setSingleStep(step)
        sb.setDecimals(3 if step < 0.01 else (2 if step < 0.1 else 1))
        sb.setValue(float(val))
        sb.setFixedSize(78, 24)
        return sb

    def _on_corner_params_changed(self, *args):
        cfg = self.main_win.layout_cfg
        new_corners = [
            float(self.sp_corner_dx.value()),
            float(self.sp_corner_dy.value()),
            float(self.sp_corner_len.value()),
            float(self.sp_corner_sep_x.value()),
            float(self.sp_corner_sep_y.value()),
        ]
        cfg["corners"] = new_corners
        ori = str(cfg.get("orientation", "horizontal") or "horizontal").lower()
        cfg.setdefault("orient_layouts", {}).setdefault(ori, {})["corners"] = list(new_corners)
        save_layout_file_atomic(cfg)
        if hasattr(self.main_win, "canvas"):
            self.main_win.canvas.update()

    def _on_win_size_changed(self):
        cfg = self.main_win.layout_cfg
        g = self.main_win.geometry()
        nw = int(round(self.sp_win_w.value()))
        nh = int(round(self.sp_win_h.value()))
        cfg["win_geom"] = [int(g.x()), int(g.y()), nw, nh]
        self.main_win.resize(nw, nh)
        save_layout_file_atomic(cfg)
        self.main_win.canvas.update()

    def _on_changed(self):
        cfg = self.main_win.layout_cfg
        st = cfg.setdefault("style", {})
        st["car_x_off"] = float(self.sp_car_x.value()) / 100.0
        st["car_y_off"] = float(self.sp_car_y.value()) / 100.0
        st["car_scale"] = float(self.sp_car_scale.value())
        st["hero_ratio"] = float(self.sp_hero.value())
        st["hud_shrink_y"] = float(self.sp_hud_shrink.value()) / 100.0
        st["banner_num_w"] = float(self.sp_num_w.value())
        st["banner_gap"] = float(self.sp_gap.value())
        st["banner_scale"] = float(self.sp_banner_scale.value())
        st["metric_val_size"] = float(self.sp_val_size.value())
        st["metric_lbl_size"] = float(self.sp_lbl_size.value())
        st["panel_title_size"] = float(self.sp_pt_size.value())
        st["metric_text_gap"] = float(self.sp_text_gap.value())
        st["col_gap_shift"] = float(self.sp_gap_shift.value())

        cfg["banner"] = [float(self.sp_banner_x.value()), float(self.sp_banner_y.value())]

        gr = cfg.setdefault("groups", {})
        gr["tel_mat"] = {
            "x": int(round(self.sp_tm_x.value())),
            "y": int(round(self.sp_tm_y.value())),
            "dw": int(round(self.sp_tm_w.value())),
            "dh": int(round(self.sp_tm_h.value())),
        }
        gr["log"] = {
            "x": int(round(self.sp_lg_x.value())),
            "y": int(round(self.sp_lg_y.value())),
            "dw": int(round(self.sp_lg_w.value())),
            "dh": int(round(self.sp_lg_h.value())),
        }
        gr["topo_sig"] = {
            "x": int(round(self.sp_ts_x.value())),
            "y": int(round(self.sp_ts_y.value())),
            "dw": int(round(self.sp_ts_w.value())),
            "dh": int(round(self.sp_ts_h.value())),
        }

        save_layout_file_atomic(cfg)
        self.main_win.canvas.update()

    def sync_orientation_combo(self):
        if not hasattr(self, "cmb_orientation"):
            return
        ori = str(self.main_win.layout_cfg.get("orientation", "vertical") or "vertical")
        idx = 1 if ori == "horizontal" else 0
        self.cmb_orientation.blockSignals(True)
        self.cmb_orientation.setCurrentIndex(idx)
        self.cmb_orientation.blockSignals(False)

    def _on_orientation_combo_changed(self, idx):
        if not hasattr(self, "cmb_orientation"):
            return
        val = self.cmb_orientation.itemData(idx) or ("horizontal" if idx == 1 else "vertical")
        if hasattr(self.main_win, "set_orientation"):
            self.main_win.set_orientation(val)

    def sync_from_layout(self):
        cfg = self.main_win.layout_cfg
        st = cfg.get("style", {})
        wg = cfg.get("win_geom", DEFAULT_LAYOUT["win_geom"])
        bn = cfg.get("banner", DEFAULT_LAYOUT["banner"])
        gr = cfg.get("groups", DEFAULT_LAYOUT["groups"])
        gtm = gr.get("tel_mat", {})
        glg = gr.get("log", {})
        gts = gr.get("topo_sig", {})

        pairs = (
            (self.sp_car_x, st.get("car_x_off", 0.0) * 100.0),
            (self.sp_car_y, st.get("car_y_off", 0.105) * 100.0),
            (self.sp_car_scale, st.get("car_scale", 1.74)),
            (self.sp_hero, st.get("hero_ratio", 0.535)),
            (self.sp_hud_shrink, st.get("hud_shrink_y", 0.0) * 100.0),
            (self.sp_banner_x, bn[0] if len(bn) > 0 else 0.03),
            (self.sp_banner_y, bn[1] if len(bn) > 1 else 0.53),
            (self.sp_num_w, st.get("banner_num_w", 58.0)),
            (self.sp_gap, st.get("banner_gap", 13.0)),
            (self.sp_banner_scale, st.get("banner_scale", 1.0)),
            (self.sp_tm_x, gtm.get("x", 0)),
            (self.sp_tm_y, gtm.get("y", 0)),
            (self.sp_tm_w, gtm.get("dw", 0)),
            (self.sp_tm_h, gtm.get("dh", 0)),
            (self.sp_lg_x, glg.get("x", 0)),
            (self.sp_lg_y, glg.get("y", 0)),
            (self.sp_lg_w, glg.get("dw", 0)),
            (self.sp_lg_h, glg.get("dh", 6)),
            (self.sp_ts_x, gts.get("x", 0)),
            (self.sp_ts_y, gts.get("y", 6)),
            (self.sp_ts_w, gts.get("dw", 0)),
            (self.sp_ts_h, gts.get("dh", 30)),
            (self.sp_val_size, st.get("metric_val_size", 0.44)),
            (self.sp_lbl_size, st.get("metric_lbl_size", 0.30)),
            (self.sp_pt_size, st.get("panel_title_size", 0.40)),
            (self.sp_text_gap, st.get("metric_text_gap", -0.5)),
            (self.sp_gap_shift, st.get("col_gap_shift", 11.0)),
            (self.sp_win_w, wg[2] if len(wg) > 2 else 640),
            (self.sp_win_h, wg[3] if len(wg) > 3 else 839),
        )
        for sb, val in pairs:
            sb.blockSignals(True)
            sb.setValue(float(val))
            sb.blockSignals(False)
        self._apply_box_geometries()

    def mousePressEvent(self, event):
        if not self._edit_boxes_mode and event.button() == Qt.LeftButton:
            self._win_drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if not self._edit_boxes_mode and self._win_drag_pos is not None and (event.buttons() & Qt.LeftButton):
            self.move(event.globalPosition().toPoint() - self._win_drag_pos)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._win_drag_pos is not None:
            self._win_drag_pos = None
            self._capture_editor_geom()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def reset_editor_boxes(self):
        self.main_win.layout_cfg["editor_boxes"] = {
            k: list(v) for k, v in self.DEFAULT_BOX_RECTS.items()
        }
        self.main_win.layout_cfg["corners"] = [0.0, 0.0, 18.0, 0.0, 0.0]
        if hasattr(self, "sp_corner_dx"):
            for _sb, _v in (
                (self.sp_corner_dx, 0.0),
                (self.sp_corner_dy, 0.0),
                (self.sp_corner_len, 18.0),
                (self.sp_corner_sep_x, 0.0),
                (self.sp_corner_sep_y, 0.0),
            ):
                _sb.blockSignals(True)
                _sb.setValue(float(_v))
                _sb.blockSignals(False)
        self._apply_box_geometries()
        self._capture_editor_geom()
        if hasattr(self, "lbl_copy_status"):
            self.lbl_copy_status.setText("Cuadros del editor reseteados.")

    def _capture_editor_geom(self):
        g = self.geometry()
        boxes = self.main_win.layout_cfg.setdefault("editor_boxes", {})
        for key, bx in self._boxes.items():
            bg = bx.geometry()
            boxes[key] = [int(bg.x()), int(bg.y()), int(bg.width()), int(bg.height())]
        self.main_win.layout_cfg["editor_geom"] = [int(g.x()), int(g.y()), int(g.width()), int(g.height())]
        save_layout_file_atomic(self.main_win.layout_cfg)

    def _on_editor_size_changed(self):
        ew = int(round(self.sp_ed_w.value()))
        eh = int(round(self.sp_ed_h.value()))
        if self.width() != ew or self.height() != eh:
            self.resize(ew, eh)
            if self.isVisible():
                self._capture_editor_geom()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "_size_grip"):
            self._size_grip.move(max(0, self.width() - self._size_grip.width() - 4),
                                   max(0, self.height() - self._size_grip.height() - 4))
        if hasattr(self, "sp_ed_w") and hasattr(self, "sp_ed_h"):
            self.sp_ed_w.blockSignals(True)
            self.sp_ed_h.blockSignals(True)
            self.sp_ed_w.setValue(float(self.width()))
            self.sp_ed_h.setValue(float(self.height()))
            self.sp_ed_w.blockSignals(False)
            self.sp_ed_h.blockSignals(False)
        if self.isVisible():
            self._capture_editor_geom()

    def moveEvent(self, event):
        super().moveEvent(event)
        if self.isVisible():
            self._capture_editor_geom()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.isVisible():
            self._capture_editor_geom()

    def showEvent(self, event):
        super().showEvent(event)
        self.sync_from_layout()
        if hasattr(self, "btn_skin") and hasattr(self.main_win, "layout_cfg"):
            sk = get_active_skin(self.main_win.layout_cfg)
            ori = str(self.main_win.layout_cfg.get("orientation", "horizontal") or "horizontal").upper()
            self.btn_skin.setText(f"SKIN: {sk['name']} [{ori[:1]}]")

    def hideEvent(self, event):
        self._capture_editor_geom()
        self.closed_window.emit()
        super().hideEvent(event)

    def closeEvent(self, event):
        self._capture_editor_geom()
        self.closed_window.emit()
        super().closeEvent(event)

def _resolve_e46_bg_path():
    candidates = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "e46_hud_bg.png")
    candidates.append(Path(__file__).resolve().parent / "e46_hud_bg.png")
    candidates.append(Path.home() / "e46_monitor_v1.0/e46_hud_bg.png")
    candidates.append(Path.home() / ".local/share/e46-monitor/e46_hud_bg.png")
    candidates.append(BG_IMAGE_PATH)
    for c in candidates:
        try:
            if c and Path(c).is_file():
                return str(c)
        except Exception:
            pass
    return ""


class E46HudCanvas(QWidget):
    def __init__(self, main_win):
        super().__init__(main_win)
        self.main_win = main_win
        self.setMinimumSize(360, 420)
        self.setAttribute(Qt.WA_OpaquePaintEvent, True)

        self.monitoring = False
        self.move_mode = False
        self.start_ts = time.time()
        self.phase_index = 0
        self.phase_transition = 1.0
        self.wheel_angle = 0.0

        self.current_data = {
            "refrig": None,
            "rpm": None,
            "admision": None,
            "carga": None,
            "maf": None,
            "mariposa": None,
            "stft1": None,
            "ltft1": None,
            "map": None,
            "vel": None,
            "avance": None,
            "run_s": None,
            "readiness": None,
            "status": "DESCONECTADO",
            "dtc_motor": 0,
            "dtc_egs": 0,
            "dtc_last_txt": "Sin lectura",
        }

        self.alerts_enabled = True
        self.alert_blink = False
        self.last_alert_ts = 0.0
        self.last_sample_ts = 0.0
        self.poll_step = 0
        self.poll_total = len(PIDS)

        self._temp_hist = collections.deque()
        self._temp_trend = None
        self.op_log = collections.deque(maxlen=16)
        self.push_log("INFO", "HUD E46-320i listo. F1 conecta.", 0.0)

        self.history = {
            k: collections.deque(maxlen=HISTORY_LEN)
            for k in ("rpm", "carga", "refrig", "vel")
        }

        self.bg_pixmap = None
        self._load_bg()

        self._callout_labels = {}
        self._callout_dots = {}
        self._dragging_callout = None
        self._drag_start_pos = None
        self._drag_orig_val = None
        self._font_cache = {}
        self._shared_lbl_font = None
        self._shared_val_font = None

        self.blink_timer = QTimer(self)
        self.blink_timer.timeout.connect(self._toggle_blink)
        self.blink_timer.start(500)

        self.phase_timer = QTimer(self)
        self.phase_timer.timeout.connect(self._advance_phase)

        self.anim_timer = QTimer(self)
        self.anim_timer.timeout.connect(self._tick_anim)
        self.anim_timer.start(33)

    def _load_bg(self):
        resolved = _resolve_e46_bg_path()
        if resolved:
            pm = QPixmap(resolved)
            self.bg_pixmap = pm if not pm.isNull() else None
        else:
            self.bg_pixmap = None

    def reload_image(self):
        self._load_bg()
        self.update()

    def _toggle_blink(self):
        self.alert_blink = not self.alert_blink

    def _advance_phase(self):
        if not self.monitoring:
            return
        self.phase_index = (self.phase_index + 1) % len(PHASES)
        self.phase_transition = 0.0
        for lvl, msg in PHASES[self.phase_index]["log"]:
            self.push_log(lvl, msg)

    def _tick_anim(self):
        if self.phase_transition < 1.0:
            self.phase_transition = min(1.0, self.phase_transition + 0.06)

        rpm = float(self.current_data.get("rpm") or 0.0)
        vel = float(self.current_data.get("vel") or 0.0)
        speed_rate = 0.04 + (max(vel, rpm * 0.02) / 140.0) * 0.42
        # Sentido antihorario
        self.wheel_angle = (self.wheel_angle - speed_rate) % (2.0 * math.pi)

    def push_log(self, lvl, msg, t=None):
        dt = (time.time() - self.start_ts) if t is None else t
        self.op_log.append((f"T+{dt:05.2f}", lvl, msg))
        LOG.info("[%s] %s", lvl, msg)

    def set_progress(self, step, total):
        self.poll_step = step
        self.poll_total = max(1, total)

    def set_status(self, st):
        self.current_data["status"] = st
        self.update()

    def set_dtcs(self, mode, payload):
        if mode == "read":
            m_codes = payload.get("motor", [])
            e_codes = payload.get("egs", [])
            self.current_data["dtc_motor"] = len(m_codes)
            self.current_data["dtc_egs"] = len(e_codes)
            m_txt = ",".join(m_codes) if m_codes else "OK"
            e_txt = ",".join(e_codes) if e_codes else "OK"
            self.current_data["dtc_last_txt"] = f"M:{m_txt} EGS:{e_txt}"
        elif mode == "verify":
            _, after = payload
            self.current_data["dtc_motor"] = len(after)
            self.current_data["dtc_egs"] = 0
            self.current_data["dtc_last_txt"] = ",".join(after) if after else "LIMPIO"
        self.update()

    def set_sample(self, row):
        for k, v in row.items():
            if k != "hora":
                self.current_data[k] = v
        self.last_sample_ts = time.time()

        ref = row.get("refrig")
        if ref is not None:
            now = time.time()
            self._temp_hist.append((now, float(ref)))
            while self._temp_hist and now - self._temp_hist[0][0] > TEMP_TREND_WINDOW_S:
                self._temp_hist.popleft()
            if len(self._temp_hist) >= 2 and (now - self._temp_hist[0][0] >= 20):
                self._temp_trend = (self._temp_hist[-1][1] - self._temp_hist[0][1]) / (
                    (now - self._temp_hist[0][0]) / 60.0
                )
            else:
                self._temp_trend = None

        self.history["rpm"].append(float(self.current_data.get("rpm") or 0.0))
        self.history["carga"].append(float(self.current_data.get("carga") or 0.0))
        self.history["refrig"].append(float(self.current_data.get("refrig") if self.current_data.get("refrig") is not None else 0.0))
        self.history["vel"].append(float(self.current_data.get("vel") or 0.0))

        if self.alerts_enabled and ref is not None and float(ref) >= 100.0:
            now = time.time()
            if now - self.last_alert_ts > 5.0:
                self.last_alert_ts = now
                self.push_log("WARN", f"temp refrigerante {float(ref):.0f}°C >= 100°C")

    def set_monitoring(self, m):
        self.monitoring = m
        if m:
            self.phase_index = 0
            self.phase_transition = 0.0
            self.phase_timer.start(int(PHASE_DURATION * 1000))
            for lvl, msg in PHASES[0]["log"]:
                self.push_log(lvl, msg)
        else:
            self.alert_blink = False
            self.phase_timer.stop()
            self.push_log("WARN", "monitoreo pausado")

    def reset_history(self):
        for k in self.history:
            self.history[k].clear()
        self._temp_hist.clear()
        self._temp_trend = None
        self.start_ts = time.time()
        self.phase_index = 0
        self.op_log.clear()
        self.push_log("INFO", "buffers y layout reseteados", 0.0)

    def _is_stale(self):
        if self.last_sample_ts == 0:
            return False
        return (time.time() - self.last_sample_ts) > WATCHDOG_TIMEOUT_S

    def paintEvent(self, e):
        sk = get_active_skin(self.main_win.layout_cfg)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)

        w, h = float(self.width()), float(self.height())
        cfg = self.main_win.layout_cfg
        st = cfg.get("style", {})
        gr = cfg.get("groups", {})

        m = max(10.0, min(w, h) * 0.018)
        gap = max(8.0, min(w, h) * 0.012)
        gap_y = float(st.get("panel_gap_y", 8.0))
        h_scale = float(st.get("panel_height_scale", 0.88))

        ori = str(cfg.get("orientation", "horizontal") or "horizontal")
        hero_ratio = float(st.get("hero_ratio", 0.50))

        if ori == "horizontal" and w > h * 1.15:
            top_y = m + 36.0
            bot_margin = m + 6.0
            full_h = max(220.0, h - top_y - bot_margin)

            hero_w = max(310.0, min(w * 0.48, (w - 2.0 * m - gap) * 0.47))
            hero = QRectF(m, top_y, hero_w, full_h)
            self._bg(p, int(w), int(h), hero, st)
            self._hero(p, hero, st, cfg.get("callouts", {}))

            rx = hero.right() + gap
            rw = max(280.0, w - rx - m)

            # Alineado con el borde izquierdo (rx) y ancho (rw) de los cuadros de la derecha,
            # permitiendo moverlo con Banner X/Y y escalarlo con banner_scale (default 1.0 si estaba en 0.5)
            # Banner en modo horizontal: anclado a la columna derecha (rx, rw) y escalable con banner_scale
            b_pos = cfg.get("banner", [0.0, 0.53])
            _bx_raw = float(b_pos[0]) if len(b_pos) > 0 else 0.0
            _by_raw = float(b_pos[1]) if len(b_pos) > 1 else 0.53
            eff_bs = max(0.50, min(2.40, float(st.get("banner_scale", 1.0))))
            banner_h = max(22.0, 54.0 * eff_bs)

            # Banner: coordenadas ABSOLUTAS de la ventana (no atadas a full_h ni a los paneles)
            _base_x = rx if "rx" in locals() else (m + 12.0)
            _right_limit = w - m
            _min_w = max(140.0, 220.0 * eff_bs)
            _x_span = max(0.0, _right_limit - (_base_x + _min_w))
            _tx = max(0.0, min(1.0, _bx_raw))
            banner_x = _base_x + _tx * _x_span
            banner_w = max(140.0, (_right_limit - banner_x) * min(1.15, max(0.55, 0.75 + 0.30 * eff_bs)))

            # Y: libre en TODA la ventana. b_pos[1] = 0 -> arriba, 1 -> abajo de todo.
            banner_y = max(0.0, min(float(h) - banner_h - 4.0, _by_raw * float(h)))

            banner_rect = QRectF(banner_x, banner_y, banner_w, banner_h)
            st_banner = dict(st)
            st_banner["banner_scale"] = eff_bs
            self._draw_phase_banner(p, banner_rect, st_banner, x_override=banner_x + 8.0, y_override=banner_y + 2.0)
            bars_y = banner_rect.bottom() + 6.0
            _bars_x = banner_x + 4.0
            _max_avail_w = max(120.0, (float(w) - float(m) - 10.0) - _bars_x)
            _desired_w = max(140.0, banner_w - 12.0)
            _bars_w = min(_desired_w, _max_avail_w)
            self._draw_banner_phase_bars(p, _bars_x, bars_y, _bars_w)

            # panels_top FIJO (no depende del banner)
            panels_top = top_y + 92.0 + gap_y
            panels_h = max(140.0, full_h - (panels_top - top_y))
            shrink_y = max(0.0, min(0.35, float(st.get("hud_shrink_y", 0.0))))
            avail = max(130.0, panels_h * (1.0 - shrink_y))

            mid_h = max(86.0, avail * 0.36 * h_scale)
            log_h = max(68.0, avail * 0.24 * h_scale)
            bot_h = max(72.0, (avail - mid_h - log_h - gap_y * 2.0) * 0.78)

            y_mid = panels_top
            y_log = y_mid + mid_h + gap_y
            y_bot = y_log + log_h + gap_y
            hw = max(120.0, (rw - gap) / 2.0)

            gtm = gr.get("tel_mat", {})
            tm_x, tm_y = float(gtm.get("x", 0)), float(gtm.get("y", 0))
            tm_dw, tm_dh = float(gtm.get("dw", 0)), float(gtm.get("dh", 0))
            tm_w = max(100.0, hw + tm_dw / 2.0)
            tm_h = max(65.0, mid_h + tm_dh)
            tel = QRectF(rx + tm_x, y_mid + tm_y, tm_w, tm_h)
            mat = QRectF(rx + tm_w + gap + tm_x, y_mid + tm_y, tm_w, tm_h)

            glg = gr.get("log", {})
            lg_x, lg_y = float(glg.get("x", 0)), float(glg.get("y", 0))
            lg_dw, lg_dh = float(glg.get("dw", 0)), float(glg.get("dh", 0))
            log = QRectF(
                rx + lg_x,
                y_log + lg_y,
                max(160.0, rw + lg_dw),
                max(54.0, log_h + lg_dh),
            )

            gts = gr.get("topo_sig", {})
            ts_x, ts_y = float(gts.get("x", 0)), float(gts.get("y", 0))
            ts_dw, ts_dh = float(gts.get("dw", 0)), float(gts.get("dh", 0))
            ts_w = max(100.0, hw + ts_dw / 2.0)
            ts_h = max(56.0, bot_h + ts_dh)
            topo = QRectF(rx + ts_x, y_bot + ts_y, ts_w, ts_h)
            sig = QRectF(rx + ts_w + gap + ts_x, y_bot + ts_y, ts_w, ts_h)
        else:
            hero_h = max(190.0, h * hero_ratio)
            hero = QRectF(m, m + 42.0, max(160.0, w - 2.0 * m), hero_h)

            self._bg(p, int(w), int(h), hero, st)
            self._hero(p, hero, st, cfg.get("callouts", {}))

            shrink_y = max(0.0, min(0.35, float(st.get("hud_shrink_y", 0.0))))
            avail = max(140.0, (h - hero.bottom() - m - gap_y * 2.0) * (1.0 - shrink_y))
            mid_h = max(92.0, ((avail * 0.44) - 16.0) * h_scale)
            log_h = max(72.0, (avail * 0.23) * h_scale)
            bot_h = max(88.0, (avail * 0.29) * h_scale)

            y_mid = hero.bottom() + gap_y
            y_log = y_mid + mid_h + gap_y
            y_bot = y_log + log_h + gap_y
            hw = max(140.0, (w - 2.0 * m - gap) / 2.0)

            gtm = gr.get("tel_mat", {})
            tm_x, tm_y = float(gtm.get("x", 0)), float(gtm.get("y", 0))
            tm_dw, tm_dh = float(gtm.get("dw", 0)), float(gtm.get("dh", 0))
            tm_w = max(100.0, hw + tm_dw / 2.0)
            tm_h = max(65.0, mid_h + tm_dh)
            tel = QRectF(m + tm_x, y_mid + tm_y, tm_w, tm_h)
            mat = QRectF(m + tm_w + gap + tm_x, y_mid + tm_y, tm_w, tm_h)

            glg = gr.get("log", {})
            lg_x, lg_y = float(glg.get("x", 0)), float(glg.get("y", 0))
            lg_dw, lg_dh = float(glg.get("dw", 0)), float(glg.get("dh", 0))
            log = QRectF(
                m + lg_x,
                y_log + lg_y,
                max(160.0, (w - 2.0 * m) + lg_dw),
                max(54.0, log_h + lg_dh),
            )

            gts = gr.get("topo_sig", {})
            ts_x, ts_y = float(gts.get("x", 0)), float(gts.get("y", 0))
            ts_dw, ts_dh = float(gts.get("dw", 0)), float(gts.get("dh", 0))
            ts_w = max(100.0, hw + ts_dw / 2.0)
            ts_h = max(65.0, bot_h + ts_dh)
            topo = QRectF(m + ts_x, y_bot + ts_y, ts_w, ts_h)
            sig = QRectF(m + ts_w + gap + ts_x, y_bot + ts_y, ts_w, ts_h)
        self._tel(p, tel, st)
        self._mat(p, mat, st)
        self._log(p, log, st)
        self._topo(p, topo, st)
        self._sig(p, sig, st)

        if self.move_mode:
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(COLOR_ORANGE, 1.5, Qt.DashLine))
            p.drawRect(self.rect().adjusted(2, 2, -2, -2))
            p.setFont(pick_font_px(_LOADED_MONO, 10, True))
            p.setPen(QPen(COLOR_ORANGE))
            p.drawText(QRectF(14, h - 20, w - 28, 16), Qt.AlignRight | Qt.AlignVCenter, "MODO MOVER ACTIVO")

        p.end()
        if self.main_win.layout_cfg.get('skin') == 'metaheart_y2k':
            _w, _h = self.width(), self.height()
            _grad = QLinearGradient(0.0, 0.0, float(_w), float(_h))
            _grad.setColorAt(0.0, QColor(255, 42, 157, 26))
            _grad.setColorAt(0.5, QColor(103, 245, 255, 16))
            _grad.setColorAt(1.0, QColor(215, 230, 255, 28))
            _p = QPainter(self)
            _p.fillRect(0, 0, _w, _h, _grad)
            _p.setPen(QPen(QColor(235, 242, 255, 165), 2.0))
            _p.drawRect(3, 3, max(1, _w - 6), max(1, _h - 6))
            _p.setPen(QPen(QColor(255, 42, 157, 130), 1.0))
            _p.drawRect(7, 7, max(1, _w - 14), max(1, _h - 14))
            _p.end()

    def _bg(self, p, w, h, hero, st, sk=None):
        sk = sk or get_active_skin(self.main_win.layout_cfg)
        c_top = _skin_qcolor(sk.get("bg_top"), COLOR_BG)
        c_bot = _skin_qcolor(sk.get("bg_bot"), COLOR_BG)
        c_acc1 = _skin_qcolor(sk.get("accent_primary"), COLOR_CYAN)
        c_acc2 = _skin_qcolor(sk.get("accent_secondary"), COLOR_ORANGE if "COLOR_ORANGE" in globals() else QColor(255, 145, 20))

        bg_grad = QLinearGradient(0, 0, 0, h)
        bg_grad.setColorAt(0.0, c_top)
        bg_grad.setColorAt(1.0, c_bot)
        p.fillRect(0, 0, w, h, QBrush(bg_grad))

        cx, cy = hero.center().x(), hero.center().y() + hero.height() * 0.04
        halo = QRadialGradient(cx, cy, hero.width() * 0.55)
        h1 = QColor(c_acc1)
        h1.setAlpha(42)
        h2 = QColor(c_acc2)
        h2.setAlpha(18)
        halo.setColorAt(0.0, h1)
        halo.setColorAt(0.55, h2)
        halo.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.fillRect(hero, QBrush(halo))

        if self.monitoring:
            for i in range(14):
                seed = i * 17.3
                px = hero.left() + (math.sin(time.time() * 0.3 + seed) * 0.5 + 0.5) * hero.width()
                py = hero.top() + (math.cos(time.time() * 0.2 + seed * 1.3) * 0.5 + 0.5) * hero.height()
                a = int(55 + 95 * (0.5 + 0.5 * math.sin(time.time() * 2 + seed)))
                dot = QColor(c_acc1 if i % 2 == 0 else c_acc2)
                dot.setAlpha(max(0, min(255, a)))
                p.setBrush(QBrush(dot))
                p.setPen(Qt.NoPen)
                p.drawEllipse(QPointF(px, py), 1.5, 1.5)

        scale = float(st.get("car_scale", 1.15))
        x_off = float(st.get("car_x_off", 0.0)) * hero.width()
        y_off = float(st.get("car_y_off", 0.02)) * hero.height()

        if self.bg_pixmap and not self.bg_pixmap.isNull():
            tgt = hero.adjusted(
                hero.width() * 0.05,
                hero.height() * 0.08,
                -hero.width() * 0.05,
                -hero.height() * 0.08,
            )
            sc = self.bg_pixmap.scaled(
                max(20, int(tgt.width() * scale)),
                max(20, int(tgt.height() * scale)),
                Qt.KeepAspectRatio,
                Qt.SmoothTransformation,
            )
            p.drawPixmap(
                int(tgt.center().x() + x_off - sc.width() / 2),
                int(tgt.center().y() + y_off - sc.height() / 2),
                sc,
            )
        else:
            self._e46_vector(p, hero, scale, x_off, y_off)

    def _draw_wheel_ccw(self, p, cx, cy, r):
        p.save()
        p.translate(cx, cy)

        deg = int(math.degrees(self.wheel_angle))
        p.setPen(QPen(COLOR_ORANGE, 2.0, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(QRectF(-r - 4, -r - 4, (r + 4) * 2, (r + 4) * 2), deg * 16, 110 * 16)

        p.setBrush(QBrush(QColor("#0a1018")))
        p.setPen(QPen(COLOR_CYAN, 1.8))
        p.drawEllipse(QPointF(0, 0), r, r)

        p.rotate(-math.degrees(self.wheel_angle))
        p.setPen(QPen(QColor("#cbd5e1"), 1.3))
        for i in range(6):
            ang = i * (math.pi / 3.0)
            p.drawLine(0, 0, int(math.cos(ang) * r * 0.84), int(math.sin(ang) * r * 0.84))

        p.setBrush(QBrush(COLOR_CYAN))
        p.setPen(Qt.NoPen)
        p.drawEllipse(QPointF(0, 0), 2.8, 2.8)
        p.restore()

    def _e46_vector(self, p, hero, scale=1.15, x_off=0.0, y_off=0.0):
        base_scale = min(135.0, max(85.0, hero.width() * 0.115)) * scale
        car_cx = hero.center().x() + x_off
        base_y = hero.bottom() - hero.height() * 0.16 + y_off

        def pt(x, y):
            return QPointF(car_cx + x * base_scale, base_y + y * base_scale)

        body = QPainterPath()
        body.moveTo(pt(-1.05, -0.18))
        body.lineTo(pt(-1.08, -0.44))
        body.lineTo(pt(-0.76, -0.46))
        body.lineTo(pt(-0.56, -0.78))
        body.lineTo(pt(-0.48, -0.82))
        body.lineTo(pt(0.06, -0.82))
        body.lineTo(pt(0.38, -0.50))
        body.lineTo(pt(0.96, -0.42))
        body.lineTo(pt(1.06, -0.26))
        body.lineTo(pt(1.04, -0.16))
        body.lineTo(pt(0.82, -0.16))
        body.arcTo(QRectF(car_cx + 0.43 * base_scale, base_y - 0.44 * base_scale, 0.40 * base_scale, 0.44 * base_scale), 0, 180)
        body.lineTo(pt(-0.43, -0.16))
        body.arcTo(QRectF(car_cx - 0.84 * base_scale, base_y - 0.44 * base_scale, 0.40 * base_scale, 0.44 * base_scale), 0, 180)
        body.closeSubpath()

        p.setBrush(QBrush(QColor("#141e2b")))
        p.setPen(QPen(COLOR_CYAN, 2.0))
        p.drawPath(body)

        win1 = QPainterPath()
        win1.moveTo(pt(-0.46, -0.76))
        win1.lineTo(pt(0.03, -0.76))
        win1.lineTo(pt(0.28, -0.50))
        win1.lineTo(pt(-0.04, -0.50))
        win1.closeSubpath()

        win2 = QPainterPath()
        win2.moveTo(pt(-0.10, -0.50))
        win2.lineTo(pt(-0.52, -0.74))
        win2.lineTo(pt(-0.63, -0.54))
        win2.lineTo(pt(-0.57, -0.50))
        win2.closeSubpath()

        p.setBrush(QBrush(QColor("#09131d")))
        p.setPen(QPen(COLOR_CYAN_DIM, 1.2))
        p.drawPath(win1)
        p.drawPath(win2)

        # Franjas M sutiles en parrilla
        p.setPen(QPen(QColor("#38bdf8"), 1.5))
        p.drawLine(pt(0.99, -0.39), pt(0.99, -0.28))
        p.setPen(QPen(QColor("#1d4ed8"), 1.5))
        p.drawLine(pt(1.01, -0.39), pt(1.01, -0.28))
        p.setPen(QPen(QColor("#ef4444"), 1.5))
        p.drawLine(pt(1.03, -0.39), pt(1.03, -0.28))

        wr = max(13.0, base_scale * 0.17)
        wy = base_y - 0.18 * base_scale
        self._draw_wheel_ccw(p, car_cx + 0.63 * base_scale, wy, wr)
        self._draw_wheel_ccw(p, car_cx - 0.64 * base_scale, wy, wr)

    def _brackets(self, p, r, color, size=14):
        p.setPen(QPen(color, 2))
        l, t, rr, b = int(r.left()), int(r.top()), int(r.right()), int(r.bottom())
        p.drawLine(l, t, l + size, t)
        p.drawLine(l, t, l, t + size)
        p.drawLine(rr, t, rr - size, t)
        p.drawLine(rr, t, rr, t + size)
        p.drawLine(l, b, l + size, b)
        p.drawLine(l, b, l, b - size)
        p.drawLine(rr, b, rr - size, b)
        p.drawLine(rr, b, rr, b - size)

    def _frame(self, p, r, title, tag, accent=COLOR_CYAN, alert=False, st=None):
        st = st or {}
        t_size = float(st.get("panel_title_size", 0.24))
        t_space = float(st.get("panel_title_spacing", 0.8))

        border = COLOR_RED if (alert and self.alert_blink) else accent
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(border.red(), border.green(), border.blue(), 110), 1))
        p.drawRect(r)
        self._brackets(p, r, border, 12)

        hh = max(18.0, r.height() * 0.16)
        px_title = max(11.0, min(16.0, round(13.5 * (t_size / 0.24), 1)))
        p.setFont(pick_font_px(_LOADED_TITLE, px_title, True, t_space))
        p.setPen(QPen(COLOR_TEXT))
        p.drawText(QRectF(r.left() + 10, r.top() + 3, r.width() * 0.72, hh), Qt.AlignVCenter | Qt.AlignLeft, title)

        p.setFont(pick_font_px(_LOADED_MONO, 10, True))
        p.setPen(QPen(border))
        p.drawText(QRectF(r.left(), r.top() + 3, r.width() - 10, hh), Qt.AlignVCenter | Qt.AlignRight, tag)

        ly = r.top() + hh + 2
        p.setPen(QPen(QColor(border.red(), border.green(), border.blue(), 70), 1))
        p.drawLine(int(r.left() + 8), int(ly), int(r.right() - 8), int(ly))
        return ly + 4

    def _make_shared_val_font(self, ref_bh):
        val_ratio = float(self.main_win.layout_cfg.get("style", {}).get("metric_val_size", 0.35))
        px = max(10, int(round(ref_bh * val_ratio * 1.45)))
        key = ("val", px)
        if key not in self._font_cache:
            f = QFont(_LOADED_TITLE)
            f.setPixelSize(px)
            f.setBold(True)
            f.setStyleHint(QFont.Monospace)
            self._font_cache[key] = f
        return self._font_cache[key]

    def _make_shared_lbl_font(self, ref_bh):
        lbl_ratio = float(self.main_win.layout_cfg.get("style", {}).get("metric_lbl_size", 0.25))
        px = max(9, int(round(ref_bh * lbl_ratio * 1.15)))
        key = ("lbl", px)
        if key not in self._font_cache:
            f = QFont(_LOADED_MONO)
            f.setPixelSize(px)
            f.setStyleHint(QFont.Monospace)
            self._font_cache[key] = f
        return self._font_cache[key]

    def _metric(self, p, r, label, value, vcol):
        p.setBrush(Qt.NoBrush)
        p.setPen(Qt.NoPen)

        text_gap = float(self.main_win.layout_cfg.get("style", {}).get("metric_text_gap", -0.5))
        lbl_font = self._shared_lbl_font or self._make_shared_lbl_font(r.height())
        val_font = self._shared_val_font or self._make_shared_val_font(r.height())

        lbl_h = max(11.0, float(lbl_font.pixelSize()) + 2.0)
        lbl_rect = QRectF(r.left() + 5.0, r.top() + 1.0, max(10.0, r.width() - 8.0), lbl_h)
        val_top = lbl_rect.bottom() + text_gap
        val_rect = QRectF(
            r.left() + 5.0,
            val_top,
            max(10.0, r.width() - 8.0),
            max(12.0, r.bottom() - val_top - 1.0),
        )

        p.setFont(lbl_font)
        p.setPen(QPen(COLOR_TEXT_DIM))
        p.drawText(lbl_rect, Qt.AlignTop | Qt.AlignLeft, label)

        p.setFont(val_font)
        p.setPen(QPen(vcol))
        p.drawText(val_rect, Qt.AlignVCenter | Qt.AlignLeft, value)

    def _draw_phase_banner(self, p, rect, st=None, x_override=None, y_override=None):
        st = st or {}
        ph = PHASES[self.phase_index]
        num_w = float(st.get("banner_num_w", 58.0))
        gap = max(8.0, float(st.get("banner_gap", 14.0)))
        b_pos = self.main_win.layout_cfg.get("banner", [0.03, 0.44])

        # Coordenadas ABSOLUTAS de la ventana (no del hero)
        win_w = float(self.width())
        win_h = float(self.height())
        bx = float(x_override) if x_override is not None else max(0.0, min(win_w - 240.0, float(b_pos[0]) * win_w))
        by = float(y_override) if y_override is not None else max(0.0, min(self.height() - 40.0, float(b_pos[1]) * self.height()))

        b_scale = max(0.50, min(2.40, float(st.get("banner_scale", 1.0))))
        s_num_w = max(36.0, num_w * b_scale)
        s_num_h = max(32.0, 38.0 * b_scale)
        s_num_rect = QRectF(bx, by, s_num_w, s_num_h)

        s_gap = max(6.0, gap * b_scale)
        s_txt_x = s_num_rect.right() + s_gap
        s_txt_w = max(80.0, win_w - s_txt_x - 8.0)

        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(ph["color"], 1.5))
        p.drawRect(s_num_rect)
        self._brackets(p, s_num_rect, ph["color"], max(6, int(round(8 * b_scale))))
        p.setFont(pick_font_px(_LOADED_TITLE, max(11, int(round(17 * b_scale))), True))
        p.drawText(s_num_rect, Qt.AlignCenter, ph["num"])

        t_px = max(12, int(round(15 * b_scale)))
        sub_px = max(9, int(round(11 * b_scale)))
        t_h = t_px + max(3.0, 4.0 * b_scale)
        sub_h = sub_px + max(3.0, 4.0 * b_scale)
        inner_gap = max(2.0, 3.0 * b_scale)
        text_block_h = t_h + inner_gap + sub_h
        text_top = by + max(0.0, (s_num_h - text_block_h) * 0.5)

        p.setFont(pick_font_px(_LOADED_TITLE, t_px, True))
        p.setPen(QPen(COLOR_TEXT))
        p.drawText(QRectF(s_txt_x, text_top, s_txt_w, t_h), Qt.AlignLeft | Qt.AlignVCenter, ph["title"])

        sub_y = text_top + t_h + inner_gap
        p.setFont(pick_font_px(_LOADED_MONO, sub_px, False))
        p.setPen(QPen(COLOR_TEXT_DIM))
        p.drawText(QRectF(s_txt_x, sub_y, s_txt_w, sub_h), Qt.AlignLeft | Qt.AlignVCenter, ph["sub"])

        # IMPORTANTE: NO tocar rect (no rect.setBottom). El banner es independiente del hero.
        p.setOpacity(1.0)

    def _draw_banner_phase_bars(self, p, x, y, width):
        if width <= 10 or len(PHASES) == 0:
            return
        bw = width / len(PHASES)
        for i, phh in enumerate(PHASES):
            bx_i = x + i * bw
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(QColor(0, 240, 255, 30)))
            p.drawRect(QRectF(bx_i, y, max(2.0, bw - 3.0), 2.0))
            if i < self.phase_index or (i == self.phase_index and self.monitoring):
                p.setBrush(QBrush(phh["color"]))
                p.drawRect(QRectF(bx_i, y, max(2.0, bw - 3.0), 2.0))
        p.setBrush(Qt.NoBrush)

    def _hero(self, p, r, st=None, callouts_cfg=None):
        st = st or {}
        callouts_cfg = callouts_cfg or {}
        num_w = float(st.get("banner_num_w", 58.0))
        gap = float(st.get("banner_gap", 16.0))
        c_scale = float(st.get("callout_scale", 1.15))
        b_pos = self.main_win.layout_cfg.get("banner", [0.03, 0.44])
        _ori_cfg = str(self.main_win.layout_cfg.get("orientation", "horizontal") or "horizontal").lower()
        _is_horiz = (_ori_cfg == "horizontal" and self.width() > self.height() * 1.15)

        _ori_key = str(self.main_win.layout_cfg.get("orientation", "horizontal") or "horizontal").lower()
        _ori_layout = self.main_win.layout_cfg.get("orient_layouts", {}).get(_ori_key, {})
        crn = _ori_layout.get("corners") if isinstance(_ori_layout, dict) else None
        if not isinstance(crn, (list, tuple)) or len(crn) < 5:
            crn = self.main_win.layout_cfg.get("corners", [0.0, 0.0, 18.0, 0.0, 0.0])
        if not isinstance(crn, (list, tuple)) or len(crn) < 5:
            crn = [0.0, 0.0, 18.0, 0.0, 0.0]
        c_dx, c_dy, c_len, c_sx, c_sy = (
            float(crn[0]),
            float(crn[1]),
            float(crn[2]),
            float(crn[3]),
            float(crn[4]),
        )

        sk = get_active_skin(self.main_win.layout_cfg)
        skey = str(self.main_win.layout_cfg.get("skin", "default") or "default").lower()
        if skey == "default":
            _base_col = COLOR_CYAN
        else:
            _base_col = _skin_qcolor(sk.get("accent_primary"), COLOR_CYAN)
        _col_h = QColor(_base_col.red(), _base_col.green(), _base_col.blue(), 165)
        _col_v = QColor(_base_col.red(), _base_col.green(), _base_col.blue(), 145)

        # Movimiento en X/Y (c_dx, c_dy) + expansión/contracción en X/Y (c_sx, c_sy)
        _left_d = c_dx - c_sx
        _top_d = c_dy - c_sy
        _right_d = c_dx + c_sx
        _bottom_d = c_dy + c_sy

        if _is_horiz:
            scale = float(st.get("car_scale", 1.15))
            x_off = float(st.get("car_x_off", 0.0)) * r.width()
            y_off = float(st.get("car_y_off", 0.02)) * r.height()
            if self.bg_pixmap and not self.bg_pixmap.isNull():
                tgt = r.adjusted(r.width() * 0.05, r.height() * 0.08, -r.width() * 0.05, -r.height() * 0.08)
                sc = self.bg_pixmap.scaled(
                    max(20, int(tgt.width() * scale)),
                    max(20, int(tgt.height() * scale)),
                    Qt.KeepAspectRatio,
                    Qt.SmoothTransformation,
                )
                bw, bh = float(sc.width()), float(sc.height())
                bx = tgt.center().x() + x_off - bw * 0.5
                by = tgt.center().y() + y_off - bh * 0.5
            else:
                base_scale = min(135.0, max(85.0, r.width() * 0.115)) * scale
                car_cx = r.center().x() + x_off
                base_y = r.bottom() - r.height() * 0.16 + y_off
                wr = max(13.0, base_scale * 0.17)
                wy = base_y - 0.18 * base_scale
                bw = base_scale * 2.16
                bh = (wy + wr) - (base_y - 0.84 * base_scale)
                bx = car_cx - base_scale * 1.08
                by = base_y - 0.84 * base_scale

            pad_x = 8.0
            pad_y = 6.0
            bx = max(r.left() + 4.0, bx - pad_x)
            by = max(r.top() + 34.0, by - pad_y)
            bw = min(r.right() - 4.0 - bx, bw + pad_x * 2.0)
            bh = min(r.bottom() - 4.0 - by, bh + pad_y * 2.0)
            if bw > 40.0 and bh > 40.0:
                _br = QRectF(bx, by, bw, bh).adjusted(_left_d, _top_d, _right_d, _bottom_d)
                self._brackets(p, _br, _col_h, max(4, int(round(c_len))))
        else:
            _br = QRectF(r).adjusted(_left_d, _top_d, _right_d, _bottom_d)
            self._brackets(p, _br, _col_v, max(4, int(round(c_len))))

        p.setFont(pick_font_px(_LOADED_MONO, max(10, int(r.height() * 0.024))))
        p.setPen(QPen(COLOR_CYAN_DIM))
        p.drawText(r.adjusted(14, 8, 0, 0), Qt.AlignTop | Qt.AlignLeft, "IDENT // BMW E46-320i (2000)")

        p.setFont(pick_font_px(_LOADED_TITLE, max(16, int(r.height() * 0.044)), True))
        p.setPen(QPen(COLOR_TEXT))
        p.drawText(r.adjusted(14, 8 + r.height() * 0.032, 0, 0), Qt.AlignTop | Qt.AlignLeft, "NODO K-LINE")

        ph = PHASES[self.phase_index]
        p.setFont(pick_font_px(_LOADED_MONO, max(10, int(r.height() * 0.022))))
        p.setPen(QPen(COLOR_ORANGE))
        p.drawText(
            r.adjusted(14, 8 + r.height() * 0.088, 0, 0),
            Qt.AlignTop | Qt.AlignLeft,
            f"FASE {ph['num']} // {ph['id']}" if self.monitoring else "ESPERA // PAUSADO",
        )

        st_txt = self.current_data["status"]
        if "EN LÍNEA" in st_txt and self._is_stale():
            st_txt = "SIN SEÑAL (>4s)"
            bc = COLOR_YELLOW
        elif "EN LÍNEA" in st_txt:
            bc = COLOR_GREEN
        elif "ESPERANDO IGNICIÓN" in st_txt:
            bc = COLOR_YELLOW
        elif "ERROR" in st_txt or "RECONECTANDO" in st_txt:
            bc = COLOR_YELLOW
        else:
            bc = COLOR_RED if not self.monitoring else ph["color"]

        p.setFont(pick_font_px(_LOADED_MONO, max(10, int(r.height() * 0.022))))
        p.setPen(QPen(COLOR_TEXT_DIM))
        p.drawText(r.adjusted(0, 8, -14, 0), Qt.AlignTop | Qt.AlignRight, "OP. ACTUAL")

        p.setFont(pick_font_px(_LOADED_TITLE, max(14, int(r.height() * 0.038)), True))
        p.setPen(QPen(bc))
        p.drawText(r.adjusted(0, 8 + r.height() * 0.032, -14, 0), Qt.AlignTop | Qt.AlignRight, st_txt)

        p.setFont(pick_font_px(_LOADED_MONO, max(9, int(r.height() * 0.020))))
        p.setPen(QPen(COLOR_TEXT_DIM))
        p.drawText(
            r.adjusted(0, 8 + r.height() * 0.086, -14, 0),
            Qt.AlignTop | Qt.AlignRight,
            f"KKL 409.1 // {time.strftime('%H:%M:%S')}",
        )

        d = self.current_data
        ref = d.get("refrig")
        vel = d.get("vel")
        carga = d.get("carga")
        has_dtc = (d.get("dtc_motor", 0) + d.get("dtc_egs", 0)) > 0

        temp_col = COLOR_RED if (ref is not None and ref >= 100) else (COLOR_ORANGE if (ref is not None and ref >= 92) else COLOR_CYAN)
        items = [
            ("thermal", f"TEMP {ref:.0f}°C" if ref is not None else "TEMP --°C", temp_col),
            ("chassis", f"DTC M:{d.get('dtc_motor', 0)} EGS:{d.get('dtc_egs', 0)}", COLOR_RED if has_dtc else COLOR_CYAN),
            ("drivetrain", f"CARGA {carga:.0f}%" if carga is not None else "CARGA --%", COLOR_ORANGE),
            ("wheel", f"VEL {vel:.0f} km/h" if vel is not None else "VEL -- km/h", COLOR_CYAN),
        ]

        self._callout_labels.clear()
        self._callout_dots.clear()
        p.setBrush(Qt.NoBrush)
        lbl_px = max(8, int(round(10 * c_scale)))
        for key, val_str, col in items:
            c = callouts_cfg.get(key, {})
            pg = QPointF(r.left() + float(c.get("gx", 0.5)) * r.width(), r.top() + float(c.get("gy", 0.5)) * r.height())
            lx = r.left() + float(c.get("lx", 0.1)) * r.width()
            ly = r.top() + float(c.get("ly", 0.2)) * r.height()
            lbl_rect = QRectF(lx, ly, 155.0 * c_scale, 22.0 * c_scale)
            self._callout_labels[key] = lbl_rect
            self._callout_dots[key] = QRectF(pg.x() - 10.0, pg.y() - 10.0, 20.0, 20.0)

            p.setPen(QPen(col, 1.2))
            p.drawEllipse(pg, 4.0, 4.0)
            p.setPen(QPen(QColor(col.red(), col.green(), col.blue(), 90), 1.0))
            p.drawEllipse(pg, 8.0, 8.0)
            p.setPen(QPen(col, 1.2))
            mid = QPointF(lbl_rect.left() + 4.0, pg.y())
            p.drawLine(pg, mid)
            p.drawLine(mid, QPointF(lbl_rect.left() + 4.0, lbl_rect.center().y()))
            p.setFont(pick_font_px(_LOADED_MONO, lbl_px, True))
            p.drawText(lbl_rect.adjusted(6, 0, -2, 0), Qt.AlignVCenter | Qt.AlignLeft, val_str)

        p.setOpacity(self.phase_transition if self.monitoring else 1.0)
        _is_h_banner = (str(self.main_win.layout_cfg.get("orientation", "horizontal") or "horizontal") == "horizontal" and self.width() > self.height() * 1.15)
        if not _is_h_banner:
            self._draw_phase_banner(p, r, st)

        if not _is_h_banner:
            py = r.bottom() - 6
            pw = r.width() - 28
            px0 = r.left() + 14.0
            self._draw_banner_phase_bars(p, px0, py, pw)

        if self.poll_step > 0:
            bar = QRectF(r.left() + 14, r.bottom() - 12, r.width() - 28, 3)
            p.setBrush(QBrush(COLOR_DIM))
            p.drawRect(bar)
            p.setBrush(QBrush(COLOR_CYAN))
            frac = min(1.0, self.poll_step / float(self.poll_total))
            p.drawRect(QRectF(bar.left(), bar.top(), bar.width() * frac, bar.height()))


    def _tel(self, p, r, st=None):
        st = st or {}
        d = self.current_data
        ref = d.get("refrig")
        al = self.alerts_enabled and ref is not None and float(ref) >= 100.0 and self.monitoring
        top = self._frame(p, r, "DISPOSITIVO / TELEMETRÍA", "MODO 01", COLOR_CYAN, al, st)
        pad_x = float(st.get("panel_pad_x", 12.0))
        inner = QRectF(r.left() + pad_x, top, r.width() - pad_x * 2.0, r.bottom() - top - 7)
        if inner.height() <= 10 or inner.width() <= 10:
            return

        g = 4.0
        gap_shift = float(st.get("col_gap_shift", 8.0))
        bw = max(10.0, (inner.width() - g - gap_shift) / 2.0)
        row_h = max(16.0, inner.height() * 0.31)
        bh = max(15.0, row_h - 2.0)

        self._shared_lbl_font = self._make_shared_lbl_font(bh)
        self._shared_val_font = self._make_shared_val_font(bh)

        rpm = d.get("rpm")
        vel = d.get("vel")
        carga = d.get("carga")
        maf = d.get("maf")

        tc = COLOR_RED if (ref is not None and ref >= 100) else (COLOR_ORANGE if (ref is not None and ref >= 92) else COLOR_CYAN)
        self._metric(p, QRectF(inner.left(), inner.top(), bw, bh), "REFRIGERANTE", f"{ref:.0f}°C" if ref is not None else "--°C", tc)
        self._metric(
            p,
            QRectF(inner.left() + bw + g + gap_shift, inner.top(), bw, bh),
            "RPM MOTOR",
            f"{int(round(rpm))}" if rpm is not None else "----",
            COLOR_CYAN,
        )

        r2 = inner.top() + row_h
        self._metric(
            p,
            QRectF(inner.left(), r2, bw, bh),
            "CARGA MOTOR",
            f"{carga:.0f}%" if carga is not None else "--%",
            COLOR_ORANGE,
        )
        self._metric(
            p,
            QRectF(inner.left() + bw + g + gap_shift, r2, bw, bh),
            "VELOCIDAD",
            f"{vel:.0f} km/h" if vel is not None else "-- km/h",
            COLOR_CYAN,
        )

        by = r2 + row_h + 2.0
        bah = max(16.0, inner.bottom() - by)
        half_w = max(40.0, bw)
        trend_txt = f"{self._temp_trend:+.1f}°C/m" if self._temp_trend is not None else "--"

        p.setBrush(Qt.NoBrush)
        p.setFont(pick_font_px(_LOADED_MONO, 8.0))
        p.setPen(QPen(COLOR_TEXT_DIM))
        p.drawText(QRectF(inner.left() + 4, by, half_w - 4, bah * 0.48), Qt.AlignVCenter | Qt.AlignLeft, f"TENDENCIA: {trend_txt}")
        p.drawText(
            QRectF(inner.left() + bw + g + gap_shift + 4, by, half_w - 4, bah * 0.48),
            Qt.AlignVCenter | Qt.AlignLeft,
            f"MAF: {maf:.2f} g/s" if maf is not None else "MAF: -- g/s",
        )

        gy = by + bah * 0.55
        gh = max(5.0, bah * 0.34)
        p.setPen(QPen(COLOR_CYAN_DIM, 1.0))
        p.drawRect(QRectF(inner.left() + 4, gy, half_w - 6, gh))
        p.drawRect(QRectF(inner.left() + bw + g + gap_shift + 4, gy, half_w - 6, gh))

        p.setPen(Qt.NoPen)
        if ref is not None:
            gd1 = QLinearGradient(inner.left() + 4, 0, inner.left() + 4 + half_w - 6, 0)
            gd1.setColorAt(0.0, COLOR_TEAL)
            gd1.setColorAt(1.0, COLOR_RED if ref >= 100 else COLOR_CYAN)
            p.setBrush(QBrush(gd1))
            p.drawRect(QRectF(inner.left() + 4, gy, max(2.0, (half_w - 6) * max(0.0, min(1.0, ref / 130.0))), gh))

        if rpm is not None:
            x2 = inner.left() + bw + g + gap_shift + 4
            gd2 = QLinearGradient(x2, 0, x2 + half_w - 6, 0)
            gd2.setColorAt(0.0, COLOR_TEAL)
            gd2.setColorAt(1.0, COLOR_CYAN)
            p.setBrush(QBrush(gd2))
            p.drawRect(QRectF(x2, gy, max(2.0, (half_w - 6) * max(0.0, min(1.0, rpm / 7000.0))), gh))
        p.setBrush(Qt.NoBrush)

    def _mat(self, p, r, st=None):
        st = st or {}
        d = self.current_data
        top = self._frame(p, r, "ESTADO ECU & DTCs", "ISO 9141-2", COLOR_ORANGE, False, st)
        pad_x = float(st.get("panel_pad_x", 12.0))
        inner = QRectF(r.left() + pad_x, top, r.width() - pad_x * 2.0, r.bottom() - top - 6)
        if inner.height() <= 10 or inner.width() <= 10:
            return

        g = 4.0
        gap_shift = float(st.get("col_gap_shift", 8.0))
        bw = max(10.0, (inner.width() - g - gap_shift) / 2.0)
        bh = max(14.0, inner.height() * 0.28)

        self._shared_lbl_font = self._make_shared_lbl_font(bh)
        self._shared_val_font = self._make_shared_val_font(bh)

        adm = d.get("admision")
        tps = d.get("mariposa")
        adv = d.get("avance")
        run_s = d.get("run_s")

        self._metric(p, QRectF(inner.left(), inner.top(), bw, bh), "ADMISIÓN", f"{adm:.0f}°C" if adm is not None else "--°C", COLOR_CYAN)
        self._metric(
            p,
            QRectF(inner.left() + bw + g + gap_shift, inner.top(), bw, bh),
            "MARIPOSA",
            f"{tps:.1f}%" if tps is not None else "--%",
            COLOR_ORANGE,
        )

        r2 = inner.top() + bh + 2.0
        self._metric(
            p,
            QRectF(inner.left(), r2, bw, bh),
            "AVANCE",
            f"{adv:.1f}°" if adv is not None else "--°",
            COLOR_TEXT,
        )
        self._metric(
            p,
            QRectF(inner.left() + bw + g + gap_shift, r2, bw, bh),
            "TIEMPO ACTIVO",
            f"{int(round(run_s))} s" if run_s is not None else "-- s",
            COLOR_CYAN,
        )

        low_top = r2 + bh + 6.0
        avail_low = max(18.0, inner.bottom() - low_top)
        row_rect = QRectF(inner.left() + 4, low_top, inner.width() - 8, avail_low)
        p.setFont(pick_font_px(_LOADED_MONO, 9.5))
        p.setPen(QPen(COLOR_TEXT_DIM))
        p.drawText(row_rect, Qt.AlignLeft | Qt.AlignVCenter, "ÚLTIMO DTC:")
        p.setFont(pick_font_px(_LOADED_MONO, 9.5, True))
        p.setPen(QPen(COLOR_GREEN if "LIMPIO" in d.get("dtc_last_txt", "") or "OK" in d.get("dtc_last_txt", "") else COLOR_ORANGE))
        p.drawText(row_rect, Qt.AlignRight | Qt.AlignVCenter, d.get("dtc_last_txt", "Sin lectura"))

    def _log(self, p, r, st=None):
        st = st or {}
        top = self._frame(p, r, "* / REGISTRO DE OPERACIONES", "EVENTOS K-LINE", COLOR_CYAN, False, st)
        pad_x = float(st.get("panel_pad_x", 12.0)) + 2.0
        inner = QRectF(r.left() + pad_x, top, r.width() - pad_x * 2.0, r.bottom() - top - 6)
        if inner.height() < 14:
            return

        # --- Fuente fija: no se achica con la cantidad de líneas ---
        # Altura fija por línea (en px). Ajustá LOG_LINE_H si querés más/menos líneas visibles.
        LOG_LINE_H = 15.0
        ml = max(2, int(inner.height() // LOG_LINE_H))
        lines = list(self.op_log)[-ml:]  # las más recientes

        # Siempre dibujamos desde abajo hacia arriba, las más nuevas al final
        # y las viejas desaparecen por arriba
        y_top = inner.bottom() - len(lines) * LOG_LINE_H
        p.setFont(pick_font_px(_LOADED_MONO, 9.5))  # fuente fija
        for i, (ts, lvl, msg) in enumerate(lines):
            y = y_top + i * LOG_LINE_H
            c = COLOR_GREEN if lvl == "OK" else (COLOR_ORANGE if lvl == "WARN" else COLOR_CYAN)
            p.setPen(QPen(COLOR_TEXT_DIM))
            p.drawText(QRectF(inner.left(), y, 72, LOG_LINE_H), Qt.AlignLeft | Qt.AlignVCenter, f"[{ts}]")
            p.setPen(QPen(c))
            p.drawText(QRectF(inner.left() + 74, y, 42, LOG_LINE_H), Qt.AlignLeft | Qt.AlignVCenter, lvl)
            p.setPen(QPen(COLOR_TEXT))
            p.drawText(QRectF(inner.left() + 118, y, inner.width() - 118, LOG_LINE_H), Qt.AlignLeft | Qt.AlignVCenter, msg)

    def _topo(self, p, r, st=None):
        st = st or {}
        top = self._frame(p, r, "* / TOPOLOGÍA DE BUS", "PIN 7 K-LINE", COLOR_CYAN, False, st)
        pad_x = float(st.get("panel_pad_x", 12.0))
        inner = QRectF(r.left() + pad_x, top, r.width() - pad_x * 2.0, r.bottom() - top - 6)
        cx = inner.center().x()
        bw = min(165.0, inner.width() * 0.68)
        bh = max(20.0, min(28.0, inner.height() * 0.22))

        hb = QRectF(cx - bw / 2, inner.top() + 4, bw, bh)
        mb = QRectF(cx - bw / 2, inner.center().y() - bh / 2, bw, bh)
        eb = QRectF(cx - bw / 2, inner.bottom() - bh - 4, bw, bh)

        p.setPen(QPen(QColor(0, 240, 255, 130), 2))
        p.drawLine(QPointF(cx, hb.bottom()), QPointF(cx, mb.top()))
        p.drawLine(QPointF(cx, mb.bottom()), QPointF(cx, eb.top()))

        if self.monitoring:
            tf = (time.time() * 1.4) % 1.0
            sl = max(1.0, (mb.top() - hb.bottom()) + (eb.top() - mb.bottom()))
            dist = tf * sl
            if dist < (mb.top() - hb.bottom()):
                py = hb.bottom() + dist
            else:
                py = mb.bottom() + (dist - (mb.top() - hb.bottom()))
            p.setBrush(QBrush(COLOR_ORANGE))
            p.setPen(Qt.NoPen)
            p.drawEllipse(QPointF(cx, py), 3.2, 3.2)

        for box, lab, c in [
            (hb, "KKL 409.1 // HOST", COLOR_TEXT_DIM),
            (mb, "DME 0x33 // MOTOR", COLOR_CYAN),
            (eb, "EGS 0x02 // TRANS.", COLOR_ORANGE),
        ]:
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(c, 1.4))
            p.drawRect(box)
            p.setFont(pick_font_px(_LOADED_MONO, 9.5, True))
            p.setPen(QPen(c))
            p.drawText(box, Qt.AlignCenter, lab)

    def _sig(self, p, r, st=None):
        st = st or {}
        top = self._frame(p, r, "* / SEÑAL DE TELEMETRÍA", "ONDA", COLOR_CYAN, False, st)
        pad_x = float(st.get("panel_pad_x", 12.0)) + 2.0
        plot = QRectF(r.left() + pad_x, top + 3, r.width() - pad_x * 2.0, r.bottom() - top - 18)
        if plot.width() < 20 or plot.height() < 20:
            return
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(0, 240, 255, 45), 1))
        p.drawRect(plot)
        p.setPen(QPen(QColor(0, 240, 255, 22), 1))
        for i in range(1, 4):
            yy = plot.top() + plot.height() * i / 4.0
            p.drawLine(int(plot.left()), int(yy), int(plot.right()), int(yy))
        for i in range(1, 6):
            xx = plot.left() + plot.width() * i / 6.0
            p.drawLine(int(xx), int(plot.top()), int(xx), int(plot.bottom()))

        self._wave(p, plot, self.history["rpm"], 0.0, 6500.0, COLOR_CYAN, True)
        self._wave(p, plot, self.history["refrig"], 20.0, 120.0, COLOR_ORANGE, False)

        p.setFont(pick_font_px(_LOADED_MONO, 9, True))
        p.setPen(QPen(COLOR_CYAN))
        p.drawText(QRectF(plot.left(), plot.bottom() + 1, plot.width() * 0.5, 14), Qt.AlignLeft | Qt.AlignVCenter, "- RPM")
        p.setPen(QPen(COLOR_ORANGE))
        p.drawText(QRectF(plot.left(), plot.bottom() + 1, plot.width(), 14), Qt.AlignRight | Qt.AlignVCenter, "- TEMP °C")

    def _wave(self, p, plot, hist, vmin, vmax, color, fill=False):
        data = list(hist)
        if len(data) < 2:
            return
        n = HISTORY_LEN
        off = n - len(data)
        pts = []
        for i, v in enumerate(data):
            fr = (off + i) / max(1, n - 1)
            x = plot.left() + fr * plot.width()
            nm = max(0.0, min(1.0, (v - vmin) / max(1e-6, vmax - vmin)))
            y = plot.bottom() - nm * (plot.height() - 6) - 3
            pts.append(QPointF(x, y))
        path = QPainterPath()
        path.moveTo(pts[0])
        for pt in pts[1:]:
            path.lineTo(pt)
        if fill:
            ar = QPainterPath(path)
            ar.lineTo(pts[-1].x(), plot.bottom())
            ar.lineTo(pts[0].x(), plot.bottom())
            ar.closeSubpath()
            gd = QLinearGradient(0, plot.top(), 0, plot.bottom())
            gd.setColorAt(0.0, QColor(color.red(), color.green(), color.blue(), 65))
            gd.setColorAt(1.0, QColor(color.red(), color.green(), color.blue(), 4))
            p.fillPath(ar, QBrush(gd))
        p.setPen(QPen(color, 2))
        p.drawPath(path)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            pos = event.position()
            for key, dot_r in self._callout_dots.items():
                if dot_r.contains(pos):
                    self._dragging_callout = ("dot", key)
                    self._drag_start_pos = pos
                    c = self.main_win.layout_cfg.get("callouts", {}).get(key, {})
                    self._drag_orig_val = (float(c.get("gx", 0.5)), float(c.get("gy", 0.5)))
                    event.accept()
                    return
            for key, lbl_r in self._callout_labels.items():
                if lbl_r.contains(pos):
                    self._dragging_callout = ("lbl", key)
                    self._drag_start_pos = pos
                    c = self.main_win.layout_cfg.get("callouts", {}).get(key, {})
                    self._drag_orig_val = (float(c.get("lx", 0.1)), float(c.get("ly", 0.2)))
                    event.accept()
                    return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._dragging_callout is not None and self._drag_start_pos is not None:
            mode, key = self._dragging_callout
            pos = event.position()
            dx = pos.x() - self._drag_start_pos.x()
            dy = pos.y() - self._drag_start_pos.y()
            hero_h = max(190.0, float(self.height()) * float(self.main_win.layout_cfg.get("style", {}).get("hero_ratio", 0.435)))
            hero_w = max(160.0, float(self.width()) - 28.0)
            c = self.main_win.layout_cfg.setdefault("callouts", {}).setdefault(key, {})
            if mode == "dot":
                ngx = max(0.02, min(0.98, self._drag_orig_val[0] + dx / hero_w))
                ngy = max(0.05, min(0.95, self._drag_orig_val[1] + dy / hero_h))
                c["gx"] = round(ngx, 4)
                c["gy"] = round(ngy, 4)
            else:
                nlx = max(0.0, min(0.85, self._drag_orig_val[0] + dx / hero_w))
                nly = max(0.02, min(0.95, self._drag_orig_val[1] + dy / hero_h))
                c["lx"] = round(nlx, 4)
                c["ly"] = round(nly, 4)
            self.update()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._dragging_callout is not None:
            self._dragging_callout = None
            self._drag_start_pos = None
            self._drag_orig_val = None
            save_layout_file_atomic(self.main_win.layout_cfg)
            event.accept()
            return
        super().mouseReleaseEvent(event)




_EXTRA_SKINS = {'CYBERPUNK': {'name': 'CYBERPUNK 2077', 'bg': '#0A0B0E', 'panel': '#161922', 'border': '#FCEE0A', 'accent': '#00F0FF', 'accent_alt': '#FCEE0A', 'text': '#FCEE0A', 'text_dim': '#00F0FF', 'alert': '#FF003C', 'alert_alt': '#D92638', 'ok': '#00F0FF'}, 'ARASAKA': {'name': 'ARASAKA CORP', 'bg': '#08080A', 'panel': '#181A1F', 'border': '#3F444D', 'accent': '#D91628', 'accent_alt': '#9E0B19', 'text': '#EAEAEA', 'text_dim': '#3F444D', 'alert': '#D91628', 'alert_alt': '#9E0B19', 'ok': '#EAEAEA'}}


def _get_skin_palette(skin_name):
    key = (skin_name or "DEFAULT").upper()
    if key in _EXTRA_SKINS:
        return _EXTRA_SKINS[key]
    return None


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowFlags(self.windowFlags() | Qt.FramelessWindowHint)
        self._main_drag_pos = None
        self._mw_win_controls = _make_win_control_bar(self, self.showMinimized, self.close, accent='#00f0ff')
        self._position_mw_controls()
        self.setWindowTitle("E46-320i // HUD K-Line Telemetry")
        load_custom_fonts()

        self.layout_cfg = load_layout_file()
        geom = self.layout_cfg.get("win_geom", DEFAULT_LAYOUT["win_geom"])
        self.setGeometry(int(geom[0]), int(geom[1]), int(geom[2]), int(geom[3]))

        self.canvas = E46HudCanvas(self)
        self.setCentralWidget(self.canvas)

        self.topbar = TopControlBar(self)
        self.tuning = TuningPanel(self)
        self.tuning.closed_window.connect(lambda: self._sync_tune_button(False))
        self._apply_skin_to_ui()
        self._reposition()

        self.worker = None
        self.live_rows = []
        self.dtc_history = []
        self.show_txrx = False

        self.repaint_timer = QTimer(self)
        self.repaint_timer.timeout.connect(self.canvas.update)
        self.repaint_timer.start(33)

        self.topbar.connect_clicked.connect(self.toggle_monitoring)
        self.topbar.read_dtc_clicked.connect(self.action_read_dtc)
        self.topbar.clear_verify_clicked.connect(self.confirm_clear_verify)
        self.topbar.probe_clicked.connect(self.action_probe)
        self.topbar.csv_live_clicked.connect(self.export_live_csv)
        self.topbar.csv_dtc_clicked.connect(self.export_dtc_csv)
        self.topbar.reload_clicked.connect(self.reload_hud_image)
        self.topbar.reset_clicked.connect(self.reset_config)
        self.topbar.alerts_toggled.connect(self._on_alerts)
        self.topbar.txrx_toggled.connect(self._on_txrx_toggle)
        self.topbar.move_toggled.connect(self.set_move_mode)
        self.topbar.tune_toggled.connect(self.toggle_tuning)
        if hasattr(self.topbar, "btn_orient"):
            self.topbar.btn_orient.clicked.connect(self.toggle_orientation)
            self._sync_orient_button()
        self.topbar.copy_clicked.connect(self.copy_layout_json)
        self.topbar.appimage_clicked.connect(self._on_create_appimage_clicked)

        QShortcut(QKeySequence("F1"), self, activated=self.toggle_monitoring)
        QShortcut(QKeySequence("F2"), self, activated=self.action_read_dtc)
        QShortcut(QKeySequence("F3"), self, activated=self.confirm_clear_verify)
        QShortcut(QKeySequence("F4"), self, activated=self.action_probe)
        QShortcut(QKeySequence("F5"), self, activated=self.export_live_csv)
        QShortcut(QKeySequence("F6"), self, activated=lambda: self.toggle_tuning(not self.tuning.isVisible()))
        QShortcut(QKeySequence("F11"), self, activated=self.toggle_fullscreen)
        QShortcut(QKeySequence("Escape"), self, activated=self.close)

        saved_alerts = bool(self.layout_cfg.get("alerts_enabled", True))
        self.canvas.alerts_enabled = saved_alerts
        self.topbar.chk_alerts.blockSignals(True)
        self.topbar.chk_alerts.setChecked(saved_alerts)
        self.topbar.chk_alerts.blockSignals(False)

    def _reposition(self):
        cur_ori = str(self.layout_cfg.get("orientation", "horizontal") or "horizontal")
        if hasattr(self.topbar, "apply_orientation_layout"):
            self.topbar.apply_orientation_layout(cur_ori)
        else:
            self.topbar.adjustSize()
        tb = self.layout_cfg.get("topbar", [0.02, 0.008])
        tx = max(4, min(max(4, self.width() - self.topbar.width() - 4), int(float(tb[0]) * self.width())))
        ty = max(4, min(max(4, self.height() - self.topbar.height() - 4), int(float(tb[1]) * self.height())))
        self.topbar.move(tx, ty)

    def set_move_mode(self, enabled):
        self.canvas.move_mode = bool(enabled)
        self.topbar.btn_move.blockSignals(True)
        self.topbar.btn_move.setChecked(self.canvas.move_mode)
        self.topbar.btn_move.blockSignals(False)
        self.canvas.update()

    def _sync_tune_button(self, state):
        self.topbar.btn_tune.blockSignals(True)
        self.topbar.btn_tune.setChecked(bool(state))
        self.topbar.btn_tune.blockSignals(False)

    _ORIENT_KEYS = ("style", "groups", "callouts", "corners", "topbar", "banner", "win_geom")

    def _snapshot_current_orientation(self):
        cfg = self.layout_cfg
        ori = str(cfg.get("orientation", "vertical") or "vertical")
        if ori not in ("vertical", "horizontal"):
            ori = "vertical"
        cfg["win_geom"] = [int(self.x()), int(self.y()), int(self.width()), int(self.height())]
        snap = {}
        for k in self._ORIENT_KEYS:
            if k in cfg:
                snap[k] = json.loads(json.dumps(cfg[k]))
        store = cfg.setdefault("orient_layouts", {})
        store[ori] = snap

    def _restore_orientation_snapshot(self, target_ori: str):
        cfg = self.layout_cfg
        store = cfg.setdefault("orient_layouts", {})
        snap = store.get(target_ori)
        if isinstance(snap, dict):
            for k in self._ORIENT_KEYS:
                if k in snap:
                    cfg[k] = json.loads(json.dumps(snap[k]))
        wg = cfg.get("win_geom")
        if isinstance(wg, (list, tuple)) and len(wg) == 4:
            nw, nh = max(480, int(wg[2])), max(360, int(wg[3]))
            self.resize(nw, nh)
        else:
            if target_ori == "horizontal":
                self.resize(1120, 620)
            else:
                self.resize(640, 884)

    def set_orientation(self, ori: str):
        if hasattr(self, "_sync_all_geometries"):
            self._sync_all_geometries()
        if hasattr(self, "tuning") and hasattr(self.tuning, "_capture_editor_geom"):
            self.tuning._capture_editor_geom()
        if hasattr(self, "_snapshot_current_orientation"):
            self._snapshot_current_orientation()
        ori = "horizontal" if str(ori).lower() == "horizontal" else "vertical"
        self.layout_cfg["orientation"] = ori
        ol = self.layout_cfg.setdefault("orient_layouts", {}).get(ori)
        if isinstance(ol, dict):
            if isinstance(ol.get("style"), dict):
                self.layout_cfg["style"] = json.loads(json.dumps(ol["style"]))
            if isinstance(ol.get("groups"), dict):
                self.layout_cfg["groups"] = json.loads(json.dumps(ol["groups"]))
            if isinstance(ol.get("callouts"), dict):
                self.layout_cfg["callouts"] = json.loads(json.dumps(ol["callouts"]))
            if isinstance(ol.get("corners"), list) and len(ol["corners"]) == 5:
                self.layout_cfg["corners"] = list(ol["corners"])
            if isinstance(ol.get("topbar"), list) and len(ol["topbar"]) == 2:
                self.layout_cfg["topbar"] = list(ol["topbar"])
            if isinstance(ol.get("banner"), list) and len(ol["banner"]) == 2:
                self.layout_cfg["banner"] = list(ol["banner"])
            wg = ol.get("win_geom")
            if isinstance(wg, list) and len(wg) == 4:
                self.setGeometry(int(wg[0]), int(wg[1]), int(wg[2]), int(wg[3]))
        self._sync_orient_button()
        if hasattr(self, "topbar") and hasattr(self.topbar, "apply_orientation_layout"):
            self.topbar.apply_orientation_layout(ori)
        self._reposition()
        if hasattr(self, "tuning"):
            self.tuning.sync_from_layout()
        save_layout_file_atomic(self.layout_cfg)
        if hasattr(self, "canvas"):
            self.canvas.update()


    def _sync_orient_button(self):
        if hasattr(self, "topbar") and hasattr(self.topbar, "btn_orient"):
            ori = str(self.layout_cfg.get("orientation", "vertical") or "vertical")
            self.topbar.btn_orient.setText("ORIENT: H" if ori == "horizontal" else "ORIENT: V")

    def toggle_orientation(self):
        cur_ori = str(self.layout_cfg.get("orientation", "vertical") or "vertical")
        self.set_orientation("horizontal" if cur_ori != "horizontal" else "vertical")

    def toggle_tuning(self, show=None):
        target = (not self.tuning.isVisible()) if show is None else bool(show)
        if target:
            self.tuning.sync_from_layout()
            eg = self.layout_cfg.get("editor_geom")
            if isinstance(eg, (list, tuple)) and len(eg) == 4:
                self.tuning.setGeometry(int(eg[0]), int(eg[1]), int(eg[2]), int(eg[3]))
            else:
                g = self.geometry()
                self.tuning.move(max(20, g.x() + 40), max(20, g.y() + 40))
            self.tuning.show()
            self.tuning.raise_()
            self.tuning.activateWindow()
        else:
            self.tuning._capture_editor_geom()
            save_layout_file_atomic(self.layout_cfg)
            self.tuning.hide()
        self._sync_tune_button(target)

    def _sync_all_geometries(self):
        g = self.geometry()
        self.layout_cfg["win_geom"] = [int(g.x()), int(g.y()), int(g.width()), int(g.height())]
        if hasattr(self, "tuning"):
            eg = self.tuning.geometry()
            self.layout_cfg["editor_geom"] = [int(eg.x()), int(eg.y()), int(eg.width()), int(eg.height())]
        self.layout_cfg["alerts_enabled"] = bool(self.canvas.alerts_enabled)

    def save_all_editor_state(self):
        self._sync_all_geometries()
        if hasattr(self, 'tuning'):
            self.tuning._capture_editor_geom()
        save_layout_file_atomic(self.layout_cfg)
        self.tuning.lbl_copy_status.setText(f"Guardado en {LAYOUT_FILE}.")
        self.canvas.push_log("OK", "layout JSON guardado")

    def backup_layout_to_desktop(self):
        self._sync_all_geometries()
        save_layout_file_atomic(self.layout_cfg)
        desktop = Path.home() / "Escritorio"
        if not desktop.exists():
            desktop = Path.home() / "Desktop"
        desktop.mkdir(parents=True, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        bkp_path = desktop / f"e46_hud_backup_{stamp}.json"
        bkp_path.write_text(json.dumps(self.layout_cfg, indent=2, ensure_ascii=False), encoding="utf-8")
        self.tuning.lbl_copy_status.setText(f"Backup creado: {bkp_path.name}")
        self.canvas.push_log("OK", f"backup -> {bkp_path.name}")

    def toggle_skin(self):
        order = list(SKINS.keys())
        cur = str(self.layout_cfg.get("skin", "default") or "default")
        idx = order.index(cur) if cur in order else 0
        nxt = order[(idx + 1) % len(order)]
        self.layout_cfg["skin"] = nxt
        self._apply_skin_to_ui()
        save_layout_file_atomic(self.layout_cfg)
        if hasattr(self, "canvas"):
            self.canvas.push_log("INFO", f"skin activa: {SKINS[nxt]['name']}")
            self.canvas.update()

    def _apply_skin_to_ui(self):
        sk = get_active_skin(self.layout_cfg)
        g = globals()
        if "_BASE_SKIN_COLORS" not in g:
            g["_BASE_SKIN_COLORS"] = (
                QColor(g["COLOR_CYAN"]),
                QColor(g["COLOR_CYAN_DIM"]),
                QColor(g["COLOR_TEXT"]),
                QColor(g["COLOR_TEXT_DIM"]),
            )
        b_cyan, b_dim, b_txt, b_tdim = g["_BASE_SKIN_COLORS"]
        skey = str(self.layout_cfg.get("skin", "default") or "default")
        if skey == "default":
            g["COLOR_CYAN"] = QColor(b_cyan)
            g["COLOR_CYAN_DIM"] = QColor(b_dim)
            g["COLOR_TEXT"] = QColor(b_txt)
            g["COLOR_TEXT_DIM"] = QColor(b_tdim)
        else:
            c_pri = _skin_qcolor(sk.get("accent_primary"), b_cyan)
            c_sec = _skin_qcolor(sk.get("accent_secondary"), b_dim)
            c_txt = _skin_qcolor(sk.get("text_main"), b_txt)
            c_mut = _skin_qcolor(sk.get("text_muted"), b_tdim)
            c_dim = QColor(c_sec)
            c_dim.setAlpha(185)
            g["COLOR_CYAN"] = c_pri
            g["COLOR_CYAN_DIM"] = c_dim
            g["COLOR_TEXT"] = c_txt
            g["COLOR_TEXT_DIM"] = c_mut
        if hasattr(self, "canvas") and self.canvas is not None:
            self.canvas.update()
        if hasattr(self, "btn_skin"):
            self.btn_skin.setText(f"SKIN: {sk['name']}")
            skey = self.layout_cfg.get("skin", "default")
            if skey == "metaheart_y2k":
                self.btn_skin.setStyleSheet(
                    "QPushButton { background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 rgba(255,42,157,95), stop:1 rgba(103,245,255,75)); "
                    "color: #ffffff; border: 1px solid #ffffff; padding: 3px 8px; font-size: 10px; font-weight: bold; }"
                )
            elif skey == "cyberpunk_2077":
                self.btn_skin.setStyleSheet(
                    "QPushButton { background: rgba(252, 238, 10, 45); color: #FCEE0A; "
                    "border: 1px solid #00F0FF; padding: 3px 8px; font-size: 10px; font-weight: bold; }"
                )
            elif skey == "arasaka":
                self.btn_skin.setStyleSheet(
                    "QPushButton { background: rgba(217, 22, 40, 65); color: #EAEAEA; "
                    "border: 1px solid #D91628; padding: 3px 8px; font-size: 10px; font-weight: bold; }"
                )
            else:
                self.btn_skin.setStyleSheet(
                    "QPushButton { background: rgba(0, 240, 255, 35); color: #00f0ff; "
                    "border: 1px solid #00f0ff; padding: 3px 8px; font-size: 10px; font-weight: bold; }"
                )
        if hasattr(self, "tuning") and self.tuning is not None:
            bcol = str(sk.get("panel_border") or sk.get("accent_primary") or "#ff9114")
            tcol = str(sk.get("accent_primary") or "#ff9114")
            self.tuning.setStyleSheet(
                f"""
                TuningPanel {{
                    background: rgba(8, 15, 24, 250);
                    border: 1px solid {bcol};
                    color: #e8f4fc;
                }}
                QLabel {{ color: #cfe3f2; font-size: 10px; border: none; background: transparent; }}
                QDoubleSpinBox {{
                    background: rgba(16, 28, 42, 240);
                    color: {tcol};
                    border: 1px solid {bcol};
                    padding: 2px 4px;
                    font-size: 10px;
                }}
                QPushButton {{
                    background: rgba(255, 145, 20, 45);
                    color: #ffffff;
                    border: 1px solid {bcol};
                    padding: 4px 8px;
                    font-size: 10px;
                    font-weight: bold;
                }}
                QPushButton:hover {{ background: rgba(255, 145, 20, 95); }}
                QScrollArea {{ border: none; background: transparent; }}
                """
            )
        if hasattr(self, "tuning") and hasattr(self.tuning, "btn_skin"):
            self.tuning.btn_skin.setText(f"SKIN: {sk['name']}")

    def save_current_as_base(self):
        self._sync_all_geometries()
        save_layout_file_atomic(self.layout_cfg)
        self._snapshot_current_orientation()
        base_copy = json.loads(json.dumps(self.layout_cfg))
        BASE_LAYOUT_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = BASE_LAYOUT_FILE.with_suffix(".json.tmp")
        tmp_path.write_text(json.dumps(base_copy, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp_path, BASE_LAYOUT_FILE)
        if hasattr(self, "tuning"):
            self.tuning.lbl_copy_status.setText(f"Base guardada en {BASE_LAYOUT_FILE.name}.")
        self.canvas.push_log("OK", "estado actual fijado como base")

    def _get_base_layout(self):
        if BASE_LAYOUT_FILE.exists():
            try:
                data = json.loads(BASE_LAYOUT_FILE.read_text(encoding="utf-8"))
                return deep_merge_layout(DEFAULT_LAYOUT, data)
            except Exception as e:
                LOG.warning("No se pudo leer base %s: %s", BASE_LAYOUT_FILE, e)
        return json.loads(json.dumps(DEFAULT_LAYOUT))

    def copy_full_code(self):
        import shutil, subprocess, tempfile
        try:
            if hasattr(self, "_sync_all_geometries"):
                self._sync_all_geometries()
            save_layout_file_atomic(self.layout_cfg)
            src_path = Path(__file__).resolve()
            code_txt = src_path.read_text(encoding="utf-8")

            copied_ok = False
            cb = QGuiApplication.clipboard()
            if cb is not None:
                cb.clear()
                cb.setText(code_txt)
                QGuiApplication.processEvents()
                if cb.text():
                    copied_ok = True

            if not copied_ok:
                for cmd in (["wl-copy"], ["xclip", "-selection", "clipboard"], ["xsel", "--clipboard", "--input"]):
                    if shutil.which(cmd[0]):
                        res = subprocess.run(cmd, input=code_txt, text=True, timeout=5)
                        if res.returncode == 0:
                            copied_ok = True
                            break

            if copied_ok:
                status_msg = f"Código completo copiado ({len(code_txt)} chars)."
                log_msg = "código completo copiado"
                lvl = "OK"
            else:
                fb_path = Path(tempfile.gettempdir()) / "e46_monitor_full_code.py"
                fb_path.write_text(code_txt, encoding="utf-8")
                status_msg = f"Portapapeles ocupado; guardado en {fb_path}"
                log_msg = f"código guardado en {fb_path.name}"
                lvl = "WARN"

            if hasattr(self, "tuning") and hasattr(self.tuning, "lbl_copy_status"):
                self.tuning.lbl_copy_status.setText(status_msg)
            if hasattr(self, "canvas") and hasattr(self.canvas, "push_log"):
                self.canvas.push_log(lvl, log_msg)
        except Exception as exc:
            if hasattr(self, "tuning") and hasattr(self.tuning, "lbl_copy_status"):
                self.tuning.lbl_copy_status.setText(f"Error al copiar código: {exc}")
            if hasattr(self, "canvas") and hasattr(self.canvas, "push_log"):
                self.canvas.push_log("WARN", f"error al copiar código: {exc}")

    def _position_mw_controls(self):
        if hasattr(self, "_mw_win_controls"):
            self._mw_win_controls.adjustSize()
            x = max(4, self.width() - self._mw_win_controls.width() - 8)
            y = 6
            self._mw_win_controls.move(x, y)
            self._mw_win_controls.raise_()


    def _push_op_log(self, lvl, msg):
        c = getattr(self, "canvas", None)
        if c is not None and hasattr(c, "push_log"):
            c.push_log(lvl, msg)
        elif hasattr(self, "op_log") and isinstance(self.op_log, list):
            ts = time.strftime("%H:%M:%S")
            self.op_log.append((ts, lvl, msg))
        if c is not None:
            c.update()

    def _skin_dialog_qss(self) -> str:
        sk = get_active_skin(getattr(self, "layout_cfg", {}))
        bg_top = sk.get("bg_top", "#070c14")
        bg_bot = sk.get("bg_bot", "#0b1320")
        panel_bg = sk.get("panel_bg", "rgba(10, 18, 30, 225)")
        border = sk.get("panel_border", "rgba(0, 240, 255, 130)")
        acc1 = sk.get("accent_primary", "#00f0ff")
        acc2 = sk.get("accent_secondary", "#ff9114")
        txt = sk.get("text_main", "#e8f4fc")
        muted = sk.get("text_muted", "#8fb2c9")
        return f"""
            QDialog {{
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {bg_top}, stop:1 {bg_bot});
                color: {txt};
                border: 2px solid {border};
            }}
            QLabel#titleLbl {{
                color: {acc1};
                font-size: 13px;
                font-weight: bold;
                letter-spacing: 1px;
            }}
            QLabel#bodyLbl {{
                color: {txt};
                font-size: 12px;
            }}
            QLabel#subLbl {{
                color: {muted};
                font-size: 11px;
            }}
            QPushButton#btnYes {{
                background-color: {panel_bg};
                color: {acc1};
                border: 1px solid {acc1};
                padding: 6px 16px;
                font-weight: bold;
            }}
            QPushButton#btnYes:hover {{
                background-color: {acc1};
                color: {bg_top};
            }}
            QPushButton#btnNo {{
                background-color: {panel_bg};
                color: {acc2};
                border: 1px solid {acc2};
                padding: 6px 16px;
                font-weight: bold;
            }}
            QPushButton#btnNo:hover {{
                background-color: {acc2};
                color: {bg_top};
            }}
            QFileDialog {{
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {bg_top}, stop:1 {bg_bot});
                color: {txt};
            }}
            QFileDialog QWidget {{
                background-color: {panel_bg};
                color: {txt};
                border: 1px solid {border};
            }}
            QFileDialog QPushButton {{
                background-color: {panel_bg};
                color: {acc1};
                border: 1px solid {acc1};
                padding: 5px 12px;
                font-weight: bold;
            }}
            QFileDialog QPushButton:hover {{
                background-color: {acc1};
                color: {bg_top};
            }}
            QFileDialog QLineEdit, QFileDialog QComboBox {{
                background-color: {bg_top};
                color: {txt};
                border: 1px solid {border};
                padding: 3px 6px;
            }}
        """

    def _on_create_appimage_clicked(self):
        from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QFileDialog

        dlg = QDialog(self)
        dlg.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        dlg.setWindowTitle("FORJA APPIMAGE // K-LINE")
        dlg.setModal(True)
        dlg.setMinimumWidth(420)
        dlg.setStyleSheet(self._skin_dialog_qss())

        lay = QVBoxLayout(dlg)
        lbl_t = QLabel("FORJA APPIMAGE // K-LINE")
        lbl_t.setObjectName("titleLbl")
        lbl_q = QLabel("¿Querés crear/actualizar el AppImage ahora?")
        lbl_q.setObjectName("bodyLbl")
        lbl_s = QLabel("Si elegís Sí, vas a poder elegir la carpeta de destino con el tema activo.")
        lbl_s.setObjectName("subLbl")
        lbl_s.setWordWrap(True)

        lay.addWidget(lbl_t)
        lay.addWidget(lbl_q)
        lay.addWidget(lbl_s)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        btn_yes = QPushButton("Sí")
        btn_yes.setObjectName("btnYes")
        btn_no = QPushButton("No")
        btn_no.setObjectName("btnNo")
        btn_no.setDefault(True)
        btn_row.addWidget(btn_yes)
        btn_row.addWidget(btn_no)
        lay.addLayout(btn_row)

        choice = {"confirmed": False}
        btn_yes.clicked.connect(lambda: (choice.update(confirmed=True), dlg.accept()))
        btn_no.clicked.connect(dlg.reject)
        dlg.exec()

        if not choice["confirmed"]:
            self._push_op_log("WARN", "FORJA APPIMAGE // Cancelada por operador")
            return

        default_dir = str(Path.home() / "Escritorio")
        if not Path(default_dir).is_dir():
            default_dir = str(Path.home())

        f_dlg = QFileDialog(self, "Elegir carpeta destino del AppImage", default_dir)
        f_dlg.setOption(QFileDialog.DontUseNativeDialog, True)
        f_dlg.setFileMode(QFileDialog.Directory)
        f_dlg.setOption(QFileDialog.ShowDirsOnly, True)
        f_dlg.setStyleSheet(self._skin_dialog_qss())
        if not f_dlg.exec() or not f_dlg.selectedFiles():
            self._push_op_log("WARN", "FORJA APPIMAGE // Selección de ruta cancelada")
            return

        target_dir = f_dlg.selectedFiles()[0]
        self._push_op_log("OK", f"FORJA APPIMAGE // Destino: {target_dir}")

        script_path = Path.home() / "e46_monitor_v1.0/build_appimage.sh"
        if not script_path.is_file():
            self._push_op_log("WARN", "FORJA APPIMAGE // Falta build_appimage.sh")
            return

        import os, shlex, shutil, subprocess, tempfile
        from PySide6.QtCore import QTimer

        local_bin = str(Path.home() / ".local/bin")
        rc_file = Path(tempfile.gettempdir()) / f"e46_appimage_rc_{os.getpid()}.status"
        try:
            if rc_file.exists():
                rc_file.unlink()
        except Exception:
            pass

        cmd_body = (
            f"export PATH={shlex.quote(local_bin)}:\"$PATH\"; "
            f"export E46_APPIMAGE_OUT_DIR={shlex.quote(target_dir)} DEST_DIR={shlex.quote(target_dir)}; "
            f"cd {shlex.quote(str(script_path.parent))} && "
            f"{shlex.quote(str(script_path))}; "
            f"__rc=$?; echo $__rc > {shlex.quote(str(rc_file))}; exit $__rc"
        )

        term_candidates = [
            ("foot", ["foot", "-e", "bash", "-lc", cmd_body]),
            ("kitty", ["kitty", "bash", "-lc", cmd_body]),
            ("alacritty", ["alacritty", "-e", "bash", "-lc", cmd_body]),
            ("konsole", ["konsole", "-e", "bash", "-lc", cmd_body]),
            ("xfce4-terminal", ["xfce4-terminal", "-x", "bash", "-lc", cmd_body]),
            ("xterm", ["xterm", "-e", "bash", "-lc", cmd_body]),
        ]

        launched_argv = None
        for bin_name, argv in term_candidates:
            if shutil.which(bin_name):
                launched_argv = argv
                break

        env = os.environ.copy()
        env["PATH"] = local_bin + os.pathsep + env.get("PATH", "")
        env["E46_APPIMAGE_OUT_DIR"] = target_dir
        env["DEST_DIR"] = target_dir

        try:
            if launched_argv is not None:
                proc = subprocess.Popen(
                    launched_argv,
                    cwd=str(script_path.parent),
                    env=env,
                    start_new_session=True,
                )
                self._push_op_log("INFO", f"FORJA APPIMAGE // Compilando en {launched_argv[0]}...")

                watcher = QTimer(self)
                watcher.setInterval(400)

                def _check_done():
                    polled = proc.poll()
                    if polled is None:
                        return
                    watcher.stop()
                    watcher.deleteLater()
                    final_rc = polled
                    try:
                        if rc_file.is_file():
                            raw = rc_file.read_text(encoding="utf-8").strip()
                            if raw:
                                final_rc = int(raw)
                            rc_file.unlink()
                    except Exception:
                        pass
                    if final_rc == 0:
                        self._push_op_log("OK", "FORJA APPIMAGE // AppImage creada y actualizada")
                    else:
                        self._push_op_log("WARN", f"FORJA APPIMAGE // Terminó con error (rc={final_rc})")

                watcher.timeout.connect(_check_done)
                watcher.start()
            else:
                proc = subprocess.run(
                    [str(script_path)],
                    cwd=str(script_path.parent),
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=300,
                )
                if proc.returncode == 0:
                    self._push_op_log("OK", "FORJA APPIMAGE // AppImage creada y actualizada")
                else:
                    self._push_op_log("WARN", f"FORJA APPIMAGE // Error al crear (rc={proc.returncode})")
        except Exception as exc:
            self._push_op_log("WARN", f"FORJA APPIMAGE // Fallo al lanzar: {exc}")

    def _sync_editor_on_resize(self):
        cfg = getattr(self, "layout_cfg", None)
        if not isinstance(cfg, dict):
            return
        wg = cfg.get("win_geom")
        if isinstance(wg, list):
            if len(wg) >= 4:
                cfg["win_geom"] = [wg[0], wg[1], int(self.width()), int(self.height())]
            elif len(wg) >= 2:
                cfg["win_geom"] = [int(self.width()), int(self.height())]
            else:
                cfg["win_geom"] = [int(self.width()), int(self.height())]
        else:
            cfg["win_geom"] = [int(self.width()), int(self.height())]

        for attr in ("tune_panel", "tune_win", "layout_editor", "editor_win", "tuning_dialog"):
            w = getattr(self, attr, None)
            if w is not None and hasattr(w, "sync_from_layout"):
                try:
                    w.sync_from_layout()
                except Exception:
                    pass

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._sync_editor_on_resize()
        self._position_mw_controls()
        if hasattr(self, "layout_cfg"):
            self.layout_cfg["win_geom"] = [int(self.x()), int(self.y()), int(self.width()), int(self.height())]
            if hasattr(self, "_move_save_timer"):
                self._move_save_timer.start(300)
        if hasattr(self, "tuning") and self.tuning.isVisible():
            self.tuning.sp_win_w.blockSignals(True)
            self.tuning.sp_win_h.blockSignals(True)
            self.tuning.sp_win_w.setValue(float(self.width()))
            self.tuning.sp_win_h.setValue(float(self.height()))
            self.tuning.sp_win_w.blockSignals(False)
            self.tuning.sp_win_h.blockSignals(False)
        if hasattr(self, "_reposition"):
            self._reposition()

    def moveEvent(self, e):
        super().moveEvent(e)
        self.layout_cfg["win_geom"] = [int(self.x()), int(self.y()), int(self.width()), int(self.height())]
        if hasattr(self, "_move_save_timer"):
            self._move_save_timer.start(300)

    def copy_layout_json(self):
        if hasattr(self, "_sync_all_geometries"):
            self._sync_all_geometries()
        if hasattr(self, "tuning") and hasattr(self.tuning, "_capture_editor_geom"):
            self.tuning._capture_editor_geom()
        if hasattr(self, "_snapshot_current_orientation"):
            self._snapshot_current_orientation()
        save_layout_file_atomic(self.layout_cfg)
        payload = json.dumps(self.layout_cfg, indent=2, ensure_ascii=False)
        cb = QGuiApplication.clipboard()
        if cb is not None:
            cb.setText(payload)
            QGuiApplication.processEvents()
        if hasattr(self, "tuning") and hasattr(self.tuning, "lbl_copy_status"):
            self.tuning.lbl_copy_status.setText("JSON copiado al portapapeles.")
        if hasattr(self, "canvas") and hasattr(self.canvas, "push_log"):
            self.canvas.push_log("OK", "JSON copiado al portapapeles")

    def toggle_monitoring(self):
        if self.worker and self.worker.isRunning():
            self.stop_monitoring()
        else:
            self.start_monitoring()

    def start_monitoring(self):
        if self.worker and self.worker.isRunning():
            return
        port = self.topbar.port_combo.currentText().strip()
        err = validate_port(port)
        if err:
            LOG.error(err)
            QMessageBox.warning(self, "Puerto inválido", err)
            self.canvas.push_log("WARN", err)
            return

        self.worker = WorkerThread(port, interval_s=1.2)
        self.worker.log_signal.connect(lambda m: self.canvas.push_log("INFO", m))
        self.worker.txrx_signal.connect(self._on_txrx)
        self.worker.status_signal.connect(self.canvas.set_status)
        self.worker.sample_signal.connect(self._on_sample)
        self.worker.dtc_signal.connect(self._on_dtc)
        self.worker.progress_signal.connect(self.canvas.set_progress)
        self.worker.finished_signal.connect(self._on_worker_finished)

        self.topbar.set_monitoring(True)
        self.topbar.set_diag_enabled(True)
        self.canvas.set_monitoring(True)
        self.worker.start()

    def stop_monitoring(self):
        if self.worker:
            self.worker.stop()
            self.worker.wait(2000)
            self.worker = None
        self.topbar.set_monitoring(False)
        self.topbar.set_diag_enabled(False)
        self.canvas.set_monitoring(False)
        self.canvas.set_status("DESCONECTADO")

    def _on_worker_finished(self):
        self.topbar.set_monitoring(False)
        self.topbar.set_diag_enabled(False)
        self.canvas.set_monitoring(False)
        self.canvas.set_status("DESCONECTADO")

    def _on_txrx_toggle(self, checked):
        self.show_txrx = bool(checked)

    def _on_txrx(self, msg):
        if self.show_txrx:
            print(msg)

    def _on_alerts(self, c):
        self.canvas.alerts_enabled = bool(c)
        self.layout_cfg["alerts_enabled"] = bool(c)
        save_layout_file_atomic(self.layout_cfg)

    def _on_sample(self, row):
        self.live_rows.append(row)
        self.canvas.set_sample(row)

    def _on_dtc(self, mode, payload):
        now_s = datetime.datetime.now().strftime("%H:%M:%S")
        self.canvas.set_dtcs(mode, payload)
        if mode == "read":
            motor = payload.get("motor", [])
            egs = payload.get("egs", [])
            self.dtc_history.append((now_s, "Lectura", motor, [], motor))
            self.canvas.push_log(
                "OK",
                f"DTC Motor: {', '.join(motor) if motor else 'ninguno'} | EGS: {', '.join(egs) if egs else 'ninguno'}",
            )
        elif mode == "verify":
            before, after = payload
            b_set, a_set = set(before), set(after)
            cleared = sorted(b_set - a_set)
            persisted = sorted(a_set)
            self.dtc_history.append((now_s, "Borrar+Re-verificar", sorted(before), cleared, persisted))
            self.canvas.push_log(
                "OK",
                f"Verif DTC -> Borrados: {', '.join(cleared) if cleared else 'ninguno'} | Persisten: {', '.join(persisted) if persisted else 'ninguno'}",
            )

    def action_read_dtc(self):
        if self.worker and self.worker.isRunning():
            self.worker.request_action("read_dtc")

    def action_probe(self):
        if self.worker and self.worker.isRunning():
            self.worker.request_action("probe_addrs")

    def confirm_clear_verify(self):
        if not self.worker or not self.worker.isRunning():
            return
        resp = QMessageBox.question(
            self,
            "Confirmar borrado",
            "¿Borrar códigos DTC (Modo 04) y volver a leer para verificar cuáles persisten?",
            QMessageBox.Yes | QMessageBox.No,
        )
        if resp == QMessageBox.Yes:
            self.worker.request_action("clear_verify_dtc")

    def reload_hud_image(self):
        self.canvas.reload_image()
        self.canvas.push_log("INFO", f"HUD imagen recargada ({BG_IMAGE_PATH})")

    def export_live_csv(self):
        if not self.live_rows:
            QMessageBox.information(self, "Sin datos", "Todavía no hay lecturas en vivo.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Guardar CSV de telemetría",
            datetime.datetime.now().strftime("e46_live_%Y%m%d_%H%M%S.csv"),
            "CSV (*.csv)",
        )
        if not path:
            return
        cols = ["hora"] + [p[1] for p in PIDS]
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            for r in self.live_rows:
                w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in cols})
        self.canvas.push_log("OK", f"CSV Live -> {path}")

    def export_dtc_csv(self):
        if not self.dtc_history:
            QMessageBox.information(self, "Sin datos", "Todavía no hay lecturas DTC.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Guardar CSV de DTC",
            datetime.datetime.now().strftime("e46_dtc_%Y%m%d_%H%M%S.csv"),
            "CSV (*.csv)",
        )
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["hora", "accion", "codigos_antes", "codigos_borrados", "codigos_que_se_mantienen"])
            for hora, accion, before, cleared, persisted in self.dtc_history:
                w.writerow([hora, accion, "|".join(before), "|".join(cleared), "|".join(persisted)])
        self.canvas.push_log("OK", f"CSV DTC -> {path}")

    def reset_config(self):
        self.layout_cfg = json.loads(json.dumps(DEFAULT_LAYOUT))
        save_layout_file_atomic(self.layout_cfg)
        geom = self.layout_cfg["win_geom"]
        self.setGeometry(int(geom[0]), int(geom[1]), int(geom[2]), int(geom[3]))
        self.canvas.reset_history()
        self.topbar.chk_alerts.setChecked(True)
        self.canvas.alerts_enabled = True
        self.tuning.sync_from_layout()
        self._reposition()
        self.canvas.push_log("OK", "layout y buffers reseteados")

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            child = self.childAt(event.position().toPoint())
            if child is not None and hasattr(self, "_mw_win_controls") and self._mw_win_controls.isAncestorOf(child):
                super().mousePressEvent(event)
                return
            self._main_drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._main_drag_pos is not None and (event.buttons() & Qt.LeftButton):
            self.move(event.globalPosition().toPoint() - self._main_drag_pos)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._main_drag_pos is not None:
            self._main_drag_pos = None
            self.layout_cfg["win_geom"] = [int(self.x()), int(self.y()), int(self.width()), int(self.height())]
            save_layout_file_atomic(self.layout_cfg)
        super().mouseReleaseEvent(event)

    def _find_usb_serial_ports(self):
        ports = []
        for dev in sorted(glob.glob("/dev/serial/by-id/*")):
            if dev and dev not in ports:
                ports.append(dev)
        try:
            from serial.tools import list_ports
            found = list(list_ports.comports())
            found.sort(key=lambda info: (
                0 if ("ftdi" in (info.manufacturer or "").lower() or "ftdi" in (info.description or "").lower()) else (
                1 if ("usb" in (info.device or "").lower() or "serial" in (info.description or "").lower()) else 2
                ),
                info.device or ""
            ))
            for info in found:
                dev = getattr(info, "device", "") or ""
                if dev and dev not in ports:
                    ports.append(dev)
        except Exception:
            pass
        for pat in ("/dev/ttyUSB*", "/dev/ttyACM*"):
            for dev in sorted(glob.glob(pat)):
                if dev not in ports:
                    ports.append(dev)
        return ports

    def auto_scan_and_connect(self, reason="F1"):
        candidates = self._find_usb_serial_ports()
        if hasattr(self, "canvas"):
            self.canvas.push_log("INFO", f"auto-scan USB ({reason}): {len(candidates)} puerto(s)")
        if not candidates:
            if hasattr(self, "canvas"):
                self.canvas.push_log("WARN", "no se detectó ningún puerto USB serie")
            return False

        for dev in candidates:
            try:
                for attr in ("cmb_port", "cb_port", "port_combo", "combo_port"):
                    w = getattr(self, attr, None)
                    if w is not None and hasattr(w, "findText") and hasattr(w, "setCurrentIndex"):
                        idx = w.findText(dev)
                        if idx >= 0:
                            w.setCurrentIndex(idx)
                if hasattr(self, "port"):
                    self.port = dev

                for mname in ("connect_serial", "connect_port", "start_monitoring", "start_scan", "toggle_connection", "on_connect"):
                    fn = getattr(self, mname, None)
                    if callable(fn):
                        try:
                            fn(dev)
                        except TypeError:
                            fn()
                        if hasattr(self, "canvas"):
                            self.canvas.push_log("OK", f"USB detectado e iniciado en {dev}")
                        return True
            except Exception as e:
                if hasattr(self, "canvas"):
                    self.canvas.push_log("WARN", f"falló {dev}: {e}")
        return False

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_F1:
            self.auto_scan_and_connect("F1")
            event.accept()
            return
        super().keyPressEvent(event)

    def closeEvent(self, e):
        self._sync_all_geometries()
        save_layout_file_atomic(self.layout_cfg)
        self.tuning.close()
        self.stop_monitoring()
        super().closeEvent(e)


def main():
    app = QApplication(sys.argv)
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()

