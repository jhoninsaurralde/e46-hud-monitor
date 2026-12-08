#!/usr/bin/env python3
import csv
import glob
import json
import os
import sys
import time
from collections import deque
from datetime import datetime

import serial
from PySide6.QtCore import QPointF, QRectF, Qt, QThread, QTimer, Signal
from PySide6.QtGui import (
    QColor, QFont, QKeySequence, QPainter, QPainterPath, QPen, QPixmap, QShortcut
)
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QLabel,
    QMainWindow, QMessageBox, QPushButton, QVBoxLayout, QWidget
)

ECU_ADDR = 0x33
EGS_ADDR = 0x02
BG_IMAGE_PATH = os.path.expanduser("~/e46_hud_bg.png")
ANCHORS_PATH = os.path.expanduser("~/e46_hud_anchors.json")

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

CYAN = QColor("#22d3ee")
ORANGE = QColor("#f97316")
PURPLE = QColor("#a855f7")
GREEN = QColor("#22c55e")
RED = QColor("#ef4444")
DIM = QColor("#1e3a52")
TEXT = QColor("#e2e8f0")
BG = QColor("#04080d")
PANEL_FILL = QColor(6, 16, 26, 205)

DEFAULT_ANCHORS = {
    "thermal":    {"pos": [0.28, 0.38], "label": "NÚCLEO TÉRMICO",   "side": "left"},
    "chassis":    {"pos": [0.72, 0.30], "label": "CHASIS / FABRIC",  "side": "right"},
    "drivetrain": {"pos": [0.62, 0.72], "label": "TREN MOTRIZ",      "side": "right"},
    "wheel":      {"pos": [0.82, 0.65], "label": "RUEDA / 04",       "side": "right"},
}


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
    finished_signal = Signal()

    def __init__(self, port, interval_s):
        super().__init__()
        self.port = port
        self.interval_s = interval_s
        self.running = True
        self.pending_action = None

    def request_action(self, action):
        self.pending_action = action

    def stop(self):
        self.running = False

    def run(self):
        set_latency_1(self.port)
        k = None
        try:
            self.status_signal.emit("CONECTANDO")
            k = KLineOBD(self.port, txrx_cb=self.txrx_signal.emit)
            kb = k.init_addr(ECU_ADDR, "OBD_0x33")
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
                    self.status_signal.emit("EN LÍNEA // K-LINE")

                elif self.pending_action == "clear_verify_dtc":
                    self.pending_action = None
                    self.status_signal.emit("LEYENDO ANTES DE BORRAR")
                    before = k.read_dtcs()
                    self.status_signal.emit("BORRANDO MODO 04")
                    ok = k.clear_dtcs()
                    self.log_signal.emit(f"Borrar DTC -> {'ACK' if ok else 'SIN ACK'}")
                    time.sleep(1.5)
                    self.status_signal.emit("RE-VERIFICANDO DTC")
                    after = k.read_dtcs()
                    self.dtc_signal.emit("verify", [before, after])
                    self.status_signal.emit("EN LÍNEA // K-LINE")

                elif self.pending_action == "probe_addrs":
                    self.pending_action = None
                    self.status_signal.emit("ESCANEANDO DIRECCIONES")
                    responded = []
                    for addr, name in PROBE_ADDRS:
                        if not self.running:
                            break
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
                    self.log_signal.emit(
                        "Escaneo completo -> " + (", ".join(responded) if responded else "solo 0x33 / sin extra")
                    )
                    self.status_signal.emit("EN LÍNEA // K-LINE")

                now = time.time()
                if now - last_poll >= self.interval_s:
                    last_poll = now
                    row = {"hora": datetime.now().strftime("%H:%M:%S")}
                    for pid, name, n, fn, _ in PIDS:
                        if not self.running:
                            break
                        try:
                            raw = k.req_pid(pid, n)
                            row[name] = round(fn(raw), 2)
                        except Exception:
                            row[name] = None
                        time.sleep(0.05)
                    self.sample_signal.emit(row)

                time.sleep(0.04)
        except Exception as e:
            self.log_signal.emit(f"ERR enlace cerrado: {e}")
            self.status_signal.emit("DESCONECTADO")
        finally:
            if k:
                k.close()
            self.finished_signal.emit()


def load_anchors():
    if os.path.exists(ANCHORS_PATH):
        try:
            with open(ANCHORS_PATH) as f:
                data = json.load(f)
            if isinstance(data, dict) and all(k in data for k in DEFAULT_ANCHORS):
                return data
        except Exception:
            pass
    return json.loads(json.dumps(DEFAULT_ANCHORS))


def save_anchors(data):
    try:
        with open(ANCHORS_PATH, "w") as f:
            json.dump(data, f, indent=2)
    except Exception:
        pass


class E46HudCanvas(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(1280, 720)
        self.setFocusPolicy(Qt.StrongFocus)
        self.pixmap = QPixmap(BG_IMAGE_PATH) if os.path.exists(BG_IMAGE_PATH) else QPixmap()
        self.anchors = load_anchors()
        self._img_rect = QRectF(0, 0, 1, 1)

        self.data = {
            "refrig": None, "rpm": None, "carga": None, "admision": None,
            "maf": None, "mariposa": None, "stft1": None, "ltft1": None,
            "map": None, "vel": None, "avance": None, "run_s": None,
            "readiness": None,
            "status": "DESCONECTADO", "dtcs": [],
            "dtc_motor": 0, "dtc_egs": 0,
        }
        self.log_lines = deque(maxlen=6)
        self.dtc_count = 0
        self.signal_hist = [deque(maxlen=120) for _ in range(4)]

        self.calibrating = False
        self.calib_index = None
        self._drag_offset = None

        self._t0 = time.time()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(33)

    def reload_image(self):
        if os.path.exists(BG_IMAGE_PATH):
            self.pixmap = QPixmap()
            self.pixmap.load(BG_IMAGE_PATH)
            self.update()
            self.repaint()

    def toggle_calibration(self):
        self.calibrating = not self.calibrating
        self.calib_index = None
        self._drag_offset = None
        self.update()

    def update_sample(self, row):
        for k, v in row.items():
            if k != "hora":
                self.data[k] = v
        self.update()

    def update_status(self, st):
        self.data["status"] = st
        self.update()

    def update_dtcs(self, mode, codes):
        if mode == "read":
            self.data["dtc_motor"] = len(codes.get("motor", []))
            self.data["dtc_egs"] = len(codes.get("egs", []))
            self.dtc_count = self.data["dtc_motor"] + self.data["dtc_egs"]
        elif mode == "verify":
            self.data["dtc_motor"] = len(codes[1]) if len(codes) > 1 else 0
            self.data["dtc_egs"] = 0
            self.dtc_count = self.data["dtc_motor"]
        self.update()

    def append_log(self, msg):
        self.log_lines.append(msg)
        self.update()

    def _tick(self):
        vals = [
            self.data.get("rpm") or 0,
            self.data.get("carga") or 0,
            self.data.get("maf") or 0,
            self.data.get("vel") or 0,
        ]
        for i, v in enumerate(vals):
            self.signal_hist[i].append(v)
        self.update()

    def _panel(self, p, rect, title=None, accent=CYAN):
        p.setPen(QPen(accent, 1.4))
        p.setBrush(PANEL_FILL)
        p.drawRect(rect)
        L = 10
        for (x, y, dx, dy) in [
            (rect.left(), rect.top(), 1, 1),
            (rect.right(), rect.top(), -1, 1),
            (rect.left(), rect.bottom(), 1, -1),
            (rect.right(), rect.bottom(), -1, -1),
        ]:
            p.drawLine(QPointF(x, y), QPointF(x + dx * L, y))
            p.drawLine(QPointF(x, y), QPointF(x, y + dy * L))
        if title:
            p.setPen(accent)
            p.setFont(QFont("Orbitron", 9, QFont.Bold))
            p.drawText(rect.adjusted(10, 4, -10, 0), Qt.AlignLeft | Qt.AlignTop, title)

    def _value_font(self, size=10):
        return QFont("Share Tech Mono", size)

    def _anchor_screen_pos(self, key):
        a = self.anchors[key]
        rel = a["pos"]
        return QPointF(
            self._img_rect.left() + rel[0] * self._img_rect.width(),
            self._img_rect.top() + rel[1] * self._img_rect.height(),
        )

    def _draw_anchor(self, p, key, value_txt):
        a = self.anchors[key]
        pt = self._anchor_screen_pos(key)
        bw, bh = 230, 65
        side = a["side"]

        if side == "left":
            box = QRectF(pt.x() - bw - 40, pt.y() - bh / 2, bw, bh)
            dot = QPointF(box.right(), pt.y())
            line_end = QPointF(pt.x() - 6, pt.y())
        else:
            box = QRectF(pt.x() + 40, pt.y() - bh / 2, bw, bh)
            dot = QPointF(box.left(), pt.y())
            line_end = QPointF(pt.x() + 6, pt.y())

        p.setPen(QPen(CYAN, 1.2, Qt.DashLine))
        p.drawLine(dot, line_end)
        p.setPen(Qt.NoPen)
        p.setBrush(CYAN)
        p.drawEllipse(dot, 4, 4)
        p.setBrush(ORANGE)
        p.drawEllipse(line_end, 3, 3)

        accent = ORANGE if self.calibrating and self.calib_index == key else CYAN
        self._panel(p, box, a["label"], accent=accent)
        p.setPen(TEXT)
        p.setFont(self._value_font(10))
        p.drawText(box.adjusted(10, 24, -10, -4), Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap, value_txt)

        if self.calibrating:
            p.setPen(QPen(ORANGE, 1.5))
            p.setBrush(QColor(249, 115, 22, 90))
            p.drawEllipse(pt, 8, 8)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, BG)

        # 1) PRIMERO la grilla (queda debajo del auto)
       # p.setPen(QPen(QColor(34, 211, 238, 16), 1))
       # for x in range(0, w, 40):
       #     p.drawLine(x, 0, x, h)
       # for y in range(0, h, 40):
       #     p.drawLine(0, y, w, y)

        # 2) DESPUÉS el auto (queda encima de la grilla)
        if not self.pixmap.isNull():
            scaled = self.pixmap.scaled(w, h, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            self._img_rect = QRectF(
                (w - scaled.width()) / 2, (h - scaled.height()) / 2,
                scaled.width(), scaled.height()
            )
            p.drawPixmap(self._img_rect.toRect(), scaled)
        else:
            self._img_rect = QRectF(0, 0, w, h)
            p.setPen(CYAN)
            p.setFont(QFont("Monospace", 12))
            p.drawText(30, 40, f"Falta {BG_IMAGE_PATH}")

        # 3) Encima de todo: header, anclajes y paneles
        self._header(p)

        d = self.data
        self._draw_anchor(p, "thermal",
                          f"TEMP: {d['refrig'] if d['refrig'] is not None else '--'} °C")
        self._draw_anchor(p, "chassis",
                          f"ESTRÉS: NOMINAL\nDTC M: {self.data['dtc_motor']} | EGS: {self.data['dtc_egs']}")
        self._draw_anchor(p, "drivetrain",
                          f"CARGA: {d['carga'] if d['carga'] is not None else '--'} %")
        self._draw_anchor(p, "wheel",
                          f"VEL: {d['vel'] if d['vel'] is not None else '--'} km/h")

        self._panel_telemetry(p)
        self._panel_topology(p)
        self._panel_signal(p)

        if self.calibrating:
            p.setPen(ORANGE)
            p.setFont(QFont("Orbitron", 10, QFont.Bold))
            p.drawText(20, h - 20, "CALIBRACIÓN — arrastrá los puntos / F7 para salir / F8 guarda")

    def _header(self, p):
        w = self.width()
        r1 = QRectF(20, 16, 340, 54)
        self._panel(p, r1, "IDENT / E46-320i")
        p.setPen(TEXT)
        p.setFont(self._value_font(10))
        p.drawText(r1.adjusted(10, 28, -10, -4), Qt.AlignLeft | Qt.AlignTop,
                   "NODO VEHÍCULO // ENLACE K-LINE ACTIVO")

        r2 = QRectF(20, 80, 340, 54)
        accent = ORANGE if "EN LÍNEA" in self.data["status"] else RED
        self._panel(p, r2, "OP. ACTUAL // EN VIVO", accent=accent)
        p.setPen(TEXT)
        p.setFont(self._value_font(10))
        p.drawText(r2.adjusted(10, 28, -10, -4), Qt.AlignLeft | Qt.AlignTop,
                   self.data["status"])

        pulse = (int(time.time() * 2) % 2) == 0
        p.setPen(Qt.NoPen)
        p.setBrush(GREEN if pulse else DIM)
        p.drawEllipse(QPointF(r2.right() - 16, r2.top() + 14), 4, 4)

    def _panel_telemetry(self, p):
        d = self.data
        h = self.height()
        box = QRectF(20, h - 200, 380, 180)
        self._panel(p, box, "DISPOSITIVO / TELEMETRÍA")

        read_val = d.get("readiness")
        if read_val is not None:
            readiness_txt = "OK" if read_val == 0 else "INCOMPLETO"
        else:
            readiness_txt = "--"

        p.setPen(TEXT)
        p.setFont(self._value_font(10))
        lines = [
            f"TEMP NÚCLEO : {d['refrig'] if d['refrig'] is not None else '--'} °C",
            f"RPM         : {d['rpm'] if d['rpm'] is not None else '----'}",
            f"CARGA MOTOR : {d['carga'] if d['carga'] is not None else '--'} %",
            f"MAF         : {d['maf'] if d['maf'] is not None else '--'} g/s",
            f"MARIPOSA    : {d['mariposa'] if d['mariposa'] is not None else '--'} %",
            f"MAP         : {d['map'] if d['map'] is not None else '--'} kPa",
            f"VELOCIDAD   : {d['vel'] if d['vel'] is not None else '--'} km/h",
            f"MONITORES   : {readiness_txt}",
        ]
        y = box.top() + 30
        for t in lines:
            p.drawText(QRectF(box.left() + 10, y, box.width() - 20, 16),
                       Qt.AlignLeft | Qt.AlignVCenter, t)
            y += 17

        bar = QRectF(box.left() + 10, box.bottom() - 16, box.width() - 20, 6)
        p.setPen(Qt.NoPen)
        p.setBrush(DIM)
        p.drawRect(bar)
        if d["refrig"] is not None:
            frac = max(0.0, min(1.0, d["refrig"] / 130.0))
            p.setBrush(RED if d["refrig"] >= 100 else CYAN)
            p.drawRect(QRectF(bar.left(), bar.top(), bar.width() * frac, bar.height()))

    def _panel_topology(self, p):
        w, h = self.width(), self.height()
        box = QRectF(w / 2 - 300, h - 200, 440, 180)
        self._panel(p, box, "TOPOLOGÍA // K-LINE")

        nodes = [
            ("HOST / ECU",   QPointF(box.left() + 70, box.center().y() + 10)),
            ("ENGINE / DME", QPointF(box.center().x() + 20, box.top() + 55)),
            ("TRANS / EGS",  QPointF(box.center().x() + 20, box.bottom() - 50)),
            ("ABS / DSC",    QPointF(box.right() - 70, box.top() + 55)),
            ("SRS / AIRBAG", QPointF(box.right() - 70, box.bottom() - 50)),
        ]
        p.setPen(QPen(CYAN, 1))
        for i in range(1, len(nodes)):
            p.drawLine(nodes[0][1], nodes[i][1])
        p.setFont(self._value_font(8))
        for name, pt in nodes:
            p.setBrush(QColor(6, 16, 26))
            p.setPen(QPen(CYAN, 1.2))
            r = QRectF(pt.x() - 60, pt.y() - 11, 120, 22)
            p.drawRect(r)
            p.setPen(TEXT)
            p.drawText(r, Qt.AlignCenter, name)

    def _panel_signal(self, p):
        w, h = self.width(), self.height()
        box = QRectF(w - 440, h - 200, 420, 180)
        self._panel(p, box, "SEÑAL SIM / PEER", accent=ORANGE)
        plot = box.adjusted(12, 30, -12, -22)

        p.setPen(QPen(QColor(34, 211, 238, 25), 1))
        for i in range(1, 4):
            x = plot.left() + i * plot.width() / 4
            p.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))
        for i in range(1, 4):
            y = plot.top() + i * plot.height() / 4
            p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))

        colors = [CYAN, ORANGE, PURPLE, GREEN]
        for ch, hist in enumerate(self.signal_hist):
            if len(hist) < 2:
                continue
            mx = max(hist) or 1
            path = QPainterPath()
            for i, v in enumerate(hist):
                x = plot.left() + i * plot.width() / (len(hist) - 1)
                y = plot.bottom() - (v / mx) * plot.height()
                if i == 0:
                    path.moveTo(x, y)
                else:
                    path.lineTo(x, y)
            p.setPen(QPen(colors[ch % len(colors)], 1.4))
            p.drawPath(path)

        p.setPen(TEXT)
        p.setFont(self._value_font(8))
        p.drawText(box.adjusted(10, 0, -10, -4), Qt.AlignLeft | Qt.AlignBottom,
                   "CANALES: RPM | CARGA | MAF | VEL")

    def mousePressEvent(self, ev):
        if not self.calibrating:
            return
        for key in self.anchors:
            pt = self._anchor_screen_pos(key)
            if (ev.position() - pt).manhattanLength() < 20:
                self.calib_index = key
                self._drag_offset = ev.position() - pt
                self.update()
                return

    def mouseMoveEvent(self, ev):
        if not self.calibrating or self.calib_index is None:
            return
        new_pt = ev.position() - self._drag_offset
        if self._img_rect.width() <= 0 or self._img_rect.height() <= 0:
            return
        rx = (new_pt.x() - self._img_rect.left()) / self._img_rect.width()
        ry = (new_pt.y() - self._img_rect.top()) / self._img_rect.height()
        rx = max(0.0, min(1.0, rx))
        ry = max(0.0, min(1.0, ry))
        self.anchors[self.calib_index]["pos"] = [round(rx, 4), round(ry, 4)]
        self.update()

    def mouseReleaseEvent(self, ev):
        if self.calibrating:
            self.calib_index = None
            self._drag_offset = None

    def save_anchor_positions(self):
        save_anchors(self.anchors)


class FloatingControls(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet("""
            QWidget { background-color: rgba(6,16,26,210); border: 1px solid #22d3ee;
                      border-radius: 6px; color: #e2e8f0; font-family: 'Share Tech Mono'; font-size: 11px; }
            QPushButton { background-color: #0e1d2b; border: 1px solid #22d3ee; border-radius: 4px;
                          padding: 4px 8px; color: #e2e8f0; }
            QPushButton:hover { background-color: #163047; }
            QPushButton:disabled { color: #64748b; border-color: #1e293b; }
            QComboBox { background-color: #091018; border: 1px solid #1c3549; color: #e2e8f0; padding: 2px; }
            QCheckBox { background: transparent; }
        """)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(4)

        row1 = QHBoxLayout()
        self.port_combo = QComboBox()
        self.port_combo.setMinimumWidth(120)
        row1.addWidget(QLabel("PUERTO:"))
        row1.addWidget(self.port_combo)
        self.btn_refresh = QPushButton("↻")
        self.btn_refresh.setFixedWidth(28)
        row1.addWidget(self.btn_refresh)
        self.btn_connect = QPushButton("Conectar [F1]")
        row1.addWidget(self.btn_connect)
        lay.addLayout(row1)

        row2 = QHBoxLayout()
        self.btn_read_dtc = QPushButton("Leer DTC [F2]")
        self.btn_clear_verify = QPushButton("Borrar+Verif [F3]")
        self.btn_probe = QPushButton("Sondear [F4]")
        self.btn_csv_live = QPushButton("CSV Live [F5]")
        self.btn_reload = QPushButton("HUD ↻ [F6]")
        self.btn_calib = QPushButton("Calibrar [F7]")
        for b in (self.btn_read_dtc, self.btn_clear_verify, self.btn_probe,
                  self.btn_csv_live, self.btn_reload, self.btn_calib):
            row2.addWidget(b)
        lay.addLayout(row2)

        row3 = QHBoxLayout()
        self.chk_warn = QCheckBox("Alerta ≥100°C")
        self.chk_warn.setChecked(True)
        self.chk_txrx = QCheckBox("Ver TX/RX (consola)")
        self.chk_txrx.setChecked(False)
        row3.addWidget(self.chk_warn)
        row3.addWidget(self.chk_txrx)
        row3.addStretch(1)
        lay.addLayout(row3)

    def refresh_ports(self):
        self.port_combo.clear()
        ports = sorted(glob.glob("/dev/ttyUSB*")) + sorted(glob.glob("/dev/ttyACM*"))
        self.port_combo.addItems(ports if ports else ["/dev/ttyUSB0"])


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("E46-320i // HUD K-Line")
        self.resize(1600, 900)

        self.live_rows = []
        self.dtc_history = []
        self.worker = None
        self.temp_hist = deque()

        self.hud = E46HudCanvas()
        self.setCentralWidget(self.hud)

        self.controls = FloatingControls(self)
        self.controls.refresh_ports()
        self.controls.adjustSize()
        self._reposition_controls()

        self.controls.btn_refresh.clicked.connect(self.controls.refresh_ports)
        self.controls.btn_connect.clicked.connect(self.toggle_monitor)
        self.controls.btn_read_dtc.clicked.connect(self.action_read_dtc)
        self.controls.btn_clear_verify.clicked.connect(self.confirm_clear_verify)
        self.controls.btn_probe.clicked.connect(self.action_probe)
        self.controls.btn_csv_live.clicked.connect(self.export_live_csv)
        self.controls.btn_reload.clicked.connect(self.reload_hud_image)
        self.controls.btn_calib.clicked.connect(self.hud.toggle_calibration)

        QShortcut(QKeySequence("F1"), self, activated=self.toggle_monitor)
        QShortcut(QKeySequence("F2"), self, activated=self.action_read_dtc)
        QShortcut(QKeySequence("F3"), self, activated=self.confirm_clear_verify)
        QShortcut(QKeySequence("F4"), self, activated=self.action_probe)
        QShortcut(QKeySequence("F5"), self, activated=self.export_live_csv)
        QShortcut(QKeySequence("F6"), self, activated=self.reload_hud_image)
        QShortcut(QKeySequence("F7"), self, activated=self.hud.toggle_calibration)
        QShortcut(QKeySequence("F8"), self, activated=self.hud.save_anchor_positions)
        QShortcut(QKeySequence("F11"), self, activated=self.toggle_fullscreen)
        QShortcut(QKeySequence("Escape"), self, activated=self.close)
        QShortcut(QKeySequence("Ctrl+Q"), self, activated=self.close)

        self.hud.append_log("HUD listo. F1 conecta.")
        self._update_controls_enabled(False)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._reposition_controls()

    def _reposition_controls(self):
        self.controls.adjustSize()
        cw, ch = self.controls.width(), self.controls.height()
        x = self.width() - cw - 20
        y = 20
        self.controls.move(x, y)

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def _update_controls_enabled(self, online):
        self.controls.btn_read_dtc.setEnabled(online)
        self.controls.btn_clear_verify.setEnabled(online)
        self.controls.btn_probe.setEnabled(online)
        self.controls.btn_calib.setEnabled(True)
        self.controls.btn_reload.setEnabled(True)

    def toggle_monitor(self):
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            self.controls.btn_connect.setEnabled(False)
            return

        port = self.controls.port_combo.currentText().strip()
        self.worker = WorkerThread(port, interval_s=1.2)
        self.worker.log_signal.connect(self._on_log)
        self.worker.txrx_signal.connect(self._on_txrx)
        self.worker.status_signal.connect(self.hud.update_status)
        self.worker.sample_signal.connect(self._on_sample)
        self.worker.dtc_signal.connect(self._on_dtc)
        self.worker.finished_signal.connect(self._on_worker_finished)

        self.controls.btn_connect.setText("Detener [F1]")
        self._update_controls_enabled(True)
        self.worker.start()

    def _on_log(self, msg):
        self.hud.append_log(msg)

    def _on_txrx(self, msg):
        if self.controls.chk_txrx.isChecked():
            print(msg)

    def _on_sample(self, row):
        self.live_rows.append(row)
        self.hud.update_sample(row)

        ref = row.get("refrig")
        if self.controls.chk_warn.isChecked() and ref is not None and ref >= 100.0:
            self.hud.append_log(f"ALERTA: temp {ref}°C")

    def _on_dtc(self, mode, payload):
        now_s = datetime.now().strftime("%H:%M:%S")
        if mode == "read":
            self.hud.update_dtcs("read", payload)
            motor = payload.get("motor", [])
            egs = payload.get("egs", [])
            self.dtc_history.append((now_s, "Lectura", motor, [], motor))
            self.hud.append_log(
                f"DTC Motor -> {', '.join(motor) if motor else 'ninguno'} | "
                f"EGS -> {', '.join(egs) if egs else 'ninguno'}"
            )
        elif mode == "verify":
            before, after = payload
            b_set, a_set = set(before), set(after)
            cleared = sorted(b_set - a_set)
            persisted = sorted(a_set)
            self.hud.update_dtcs("verify", payload)
            self.dtc_history.append((now_s, "Borrar+Re-verificar",
                                     sorted(before), cleared, persisted))
            self.hud.append_log(
                f"DTC Verif -> Borrados: {', '.join(cleared) if cleared else 'ninguno'} | "
                f"Persisten: {', '.join(persisted) if persisted else 'ninguno'}"
            )

    def _on_worker_finished(self):
        self.controls.btn_connect.setText("Conectar [F1]")
        self.controls.btn_connect.setEnabled(True)
        self.hud.update_status("DESCONECTADO")
        self._update_controls_enabled(False)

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
            self, "Confirmar borrado",
            "¿Borrar códigos DTC (Modo 04) y re-leer para verificar cuáles persisten?",
            QMessageBox.Yes | QMessageBox.No,
        )
        if resp == QMessageBox.Yes:
            self.worker.request_action("clear_verify_dtc")

    def reload_hud_image(self):
        self.hud.reload_image()
        self.hud.append_log(f"HUD recargado desde {BG_IMAGE_PATH}")

    def export_live_csv(self):
        if not self.live_rows:
            QMessageBox.information(self, "Sin datos", "Todavía no hay lecturas en vivo.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Guardar CSV de telemetría",
            datetime.now().strftime("e46_live_%Y%m%d_%H%M%S.csv"),
            "CSV (*.csv)",
        )
        if not path:
            return
        cols = ["hora"] + [p[1] for p in PIDS]
        with open(path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            for r in self.live_rows:
                w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in cols})
        self.hud.append_log(f"CSV Live -> {path}")

    def export_dtc_csv(self):
        if not self.dtc_history:
            QMessageBox.information(self, "Sin datos", "Todavía no hay lecturas DTC.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Guardar CSV de DTC",
            datetime.now().strftime("e46_dtc_%Y%m%d_%H%M%S.csv"),
            "CSV (*.csv)",
        )
        if not path:
            return
        with open(path, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["hora", "accion", "codigos_antes", "codigos_borrados", "codigos_que_se_mantienen"])
            for row in self.dtc_history:
                hora, accion, before, cleared, persisted = row
                w.writerow([hora, accion, "|".join(before), "|".join(cleared), "|".join(persisted)])
        self.hud.append_log(f"CSV DTC -> {path}")

    def closeEvent(self, e):
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            self.worker.wait(2000)
        e.accept()


def main():
    app = QApplication(sys.argv)
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
