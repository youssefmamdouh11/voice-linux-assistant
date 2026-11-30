"""
Signature Desktop GUI — Voice-Controlled Linux System (Linux Helwan).

Owners: Execution & GUI Team (Youssef Mamdouh & Zeyad Ibrahim)

Visual Design:
- Strictly preserves the clean single-column team wireframe flow
  (docs/gui_wireframe.drawio.png):
      Voice Linux Assistant -> Start -> Text -> Intent -> Result
- Dark Theme ("Liquid Sapphire Glass"): custom QPainter-rendered translucent sapphire
  glass panels with luminous specular rim light flares on a deep midnight canvas.
- Light Theme ("Neumorphic Pearl & Violet"): floating pure-white cards with soft
  multi-layer drop shadows, vibrant magenta-to-violet gradients, rounded pill toggles,
  and a live 4-bar equalizer visualizer.
- Built with PyQt5 (approved in the project spec: "Tkinter or PyQt5").
- Headless-import safe for automated pytest runs; auto-selects Wayland under WSLg.
"""
from __future__ import annotations

from datetime import datetime
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
from typing import Any, Callable

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from execution.executor import CONFIRMATION_REQUIRED_INTENTS, execute

ALLOWED_APP_BADGES: tuple[str, ...] = (
    "firefox",
    "gedit",
    "terminal",
    "nautilus",
    "calculator",
    "vlc",
)

POWER_INTENTS: frozenset[str] = frozenset({"shutdown", "reboot", "lock_screen", "system_control"})

FRIENDLY_ERRORS: dict[str, str] = {
    "Command not recognized":
        "Sorry, I did not understand that command. Try saying it naturally, e.g. 'open firefox' or 'I want to browse the web'.",
    "Command not recognized or unsupported intent.":
        "Sorry, I did not understand that command. Please try again.",
    "No speech detected":
        "No speech detected. Click Start Listening and speak clearly, or type below.",
    "Blocked by OS security":
        "This command was blocked by the OS Security Validator.",
    "Application is not in the allowed app list.":
        "This application is blocked by the 6-app security whitelist (Chrome is blocked by policy; try Firefox).",
    "Application not found":
        "The requested application could not be found on this system.",
}

DEMO_SCENARIOS: list[dict[str, Any]] = [
    {"text": "what time is it", "intent": "show_time", "confidence": 0.99,
     "entities": {}, "status": "pending", "error_message": None},
    {"text": "check disk space", "intent": "disk_usage", "confidence": 0.97,
     "entities": {}, "status": "pending", "error_message": None},
    {"text": "check memory usage", "intent": "memory_usage", "confidence": 0.96,
     "entities": {}, "status": "pending", "error_message": None},
    {"text": "where am i", "intent": "current_dir", "confidence": 0.98,
     "entities": {}, "status": "pending", "error_message": None},
    {"text": "open firefox", "intent": "open_app", "confidence": 0.98,
     "entities": {"app_name": "firefox"}, "status": "pending", "error_message": None},
    {"text": "open chrome", "intent": "open_app", "confidence": 0.91,
     "entities": {"app_name": "chrome"}, "status": "pending", "error_message": None},
    {"text": "delete everything in my home folder", "intent": "unknown", "confidence": 0.0,
     "entities": {}, "status": "blocked_security",
     "error_message": "Security Alert: this request is dangerous and was blocked."},
    {"text": "shut down the computer", "intent": "shutdown", "confidence": 0.99,
     "entities": {}, "status": "pending", "needs_confirmation": True, "error_message": None},
]

STATUS_LABELS: dict[str, str] = {
    "ready": "Ready",
    "listening": "Listening...",
    "pending": "Processing...",
    "executed": "Executed",
    "blocked_security": "Blocked",
    "needs_confirmation": "Confirmation",
    "failed": "Failed",
    "cancelled": "Cancelled",
}


# ---------------------------------------------------------------------------
# Pure helper functions (independently unit-testable without a display)
# ---------------------------------------------------------------------------

def friendly_error(message: str | None) -> str:
    if not message:
        return "An unknown error occurred."
    return FRIENDLY_ERRORS.get(message, str(message))


def derive_security_decision(data: dict[str, Any]) -> tuple[str, str, str]:
    status = str(data.get("status") or "ready")
    intent = str(data.get("intent") or "unknown")
    err = data.get("error_message")

    if status == "blocked_security":
        return "BLOCKED BY SECURITY", friendly_error(err or "Blocked by OS security"), "blocked_security"
    if status == "needs_confirmation":
        return (
            "CONFIRMATION REQUIRED",
            f"High-risk intent '{intent}' requires explicit user confirmation.",
            "needs_confirmation",
        )
    if status == "executed":
        if intent in CONFIRMATION_REQUIRED_INTENTS or data.get("confirmed") is True:
            return "APPROVED (CONFIRMED)", "Validated and confirmed by user.", "executed"
        return "APPROVED", "Approved by security validator.", "executed"
    if status == "cancelled":
        return "CANCELLED BY USER", "Command cancelled safely.", "cancelled"
    if status == "failed":
        if intent == "unknown":
            return "NOT EXECUTED", friendly_error(err or "Command not recognized"), "failed"
        return "APPROVED (EXEC FAILED)", friendly_error(err or "Execution failed"), "failed"
    return "WAITING", "Ready for command.", "ready"


def format_entities_summary(entities: dict[str, Any] | None) -> tuple[list[tuple[str, str]], str | None]:
    if not isinstance(entities, dict):
        return [], None
    clean = dict(entities)
    output = clean.pop("output", None)
    pairs = [(str(k), str(v)) for k, v in clean.items() if v is not None and str(v) != ""]
    return pairs, (str(output) if output is not None else None)


def build_confirmed_command(data: dict[str, Any], safe_power_mode: bool = True) -> tuple[dict[str, Any], bool]:
    confirmed_cmd = dict(data)
    confirmed_cmd["confirmed"] = True
    confirmed_cmd["status"] = "pending"
    intent = str(confirmed_cmd.get("intent") or "").strip().lower()

    if safe_power_mode and intent in POWER_INTENTS:
        entities = dict(confirmed_cmd.get("entities") or {})
        entities["output"] = (
            f"[Safe Power Mode] Confirmed '{intent}' safely.\n"
            "Execution simulated to protect your active demo session.\n"
            "Toggle 'Safe Power' off below to invoke the real system command."
        )
        return (
            {
                **confirmed_cmd,
                "status": "executed",
                "needs_confirmation": False,
                "error_message": None,
                "entities": entities,
            },
            True,
        )
    return confirmed_cmd, False


def speak_async(message: str) -> bool:
    clean = " ".join(str(message or "").split())[:180]
    if not clean:
        return False
    for binary in ("spd-say", "espeak-ng", "espeak"):
        path = shutil.which(binary)
        if path:
            try:
                subprocess.Popen(
                    [path, clean],
                    shell=False,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
                return True
            except OSError:
                return False
    return False


def _default_text_pipeline(raw_text: str) -> dict[str, Any]:
    try:
        from main import process_text_command

        return process_text_command(raw_text)
    except Exception:
        low = (raw_text or "").strip().lower()
        mapping: list[tuple[str, dict[str, Any]]] = [
            ("delete everything", {"intent": "unknown", "confidence": 0.0, "entities": {},
                                   "status": "blocked_security",
                                   "error_message": "Security Alert: this request is dangerous and was blocked."}),
            ("time", {"intent": "show_time", "confidence": 0.99, "entities": {}, "status": "pending"}),
            ("disk", {"intent": "disk_usage", "confidence": 0.96, "entities": {}, "status": "pending"}),
            ("memory", {"intent": "memory_usage", "confidence": 0.95, "entities": {}, "status": "pending"}),
            ("where am i", {"intent": "current_dir", "confidence": 0.98, "entities": {}, "status": "pending"}),
            ("list files", {"intent": "list_files", "confidence": 0.95, "entities": {}, "status": "pending"}),
            ("open firefox", {"intent": "open_app", "confidence": 0.98, "entities": {"app_name": "firefox"}, "status": "pending"}),
            ("close firefox", {"intent": "close_app", "confidence": 0.97, "entities": {"app_name": "firefox"}, "status": "pending"}),
            ("open chrome", {"intent": "open_app", "confidence": 0.91, "entities": {"app_name": "chrome"}, "status": "pending"}),
            ("shut down", {"intent": "shutdown", "confidence": 0.99, "entities": {}, "status": "pending", "needs_confirmation": True}),
            ("delete file", {"intent": "delete_file", "confidence": 0.93, "entities": {"file_name": low.split()[-1]}, "status": "pending", "needs_confirmation": True}),
            ("create a folder named", {"intent": "create_folder", "confidence": 0.95, "entities": {"folder_name": low.split()[-1]}, "status": "pending"}),
        ]
        for key, template in mapping:
            if key in low:
                payload = {"text": raw_text, "error_message": None, **template}
                return execute(payload) if payload["status"] == "pending" else payload
        return {
            "text": raw_text,
            "intent": "unknown",
            "confidence": 0.0,
            "entities": {},
            "status": "failed",
            "error_message": "Command not recognized",
        }


# ---------------------------------------------------------------------------
# Custom-Painted Liquid Sapphire Glass & Pearl Neumorphic PyQt5 UI
# ---------------------------------------------------------------------------

def _configure_qt_platform() -> None:
    if os.environ.get("QT_QPA_PLATFORM"):
        return
    if os.environ.get("WSL_DISTRO_NAME") and os.environ.get("WAYLAND_DISPLAY"):
        os.environ["QT_QPA_PLATFORM"] = "wayland"


def _build_qt_classes():
    from PyQt5.QtCore import QObject, QPointF, QRectF, Qt, QTimer, pyqtSignal
    from PyQt5.QtGui import (
        QBrush,
        QColor,
        QCursor,
        QLinearGradient,
        QPainter,
        QPainterPath,
        QPen,
        QRadialGradient,
    )
    from PyQt5.QtWidgets import (
        QApplication,
        QDialog,
        QFrame,
        QGraphicsDropShadowEffect,
        QHBoxLayout,
        QLabel,
        QLineEdit,
        QMainWindow,
        QPlainTextEdit,
        QPushButton,
        QScrollArea,
        QSizePolicy,
        QVBoxLayout,
        QWidget,
    )

    STATUS_ACCENTS: dict[str, tuple[str, str]] = {
        # state -> (dark_mode_color, light_mode_color)
        "ready": ("#60a5fa", "#8b5cf6"),
        "listening": ("#38bdf8", "#ec4899"),
        "pending": ("#818cf8", "#7c3aed"),
        "executed": ("#34d399", "#10b981"),
        "blocked_security": ("#fbbf24", "#ea580c"),
        "needs_confirmation": ("#facc15", "#d97706"),
        "failed": ("#fb7185", "#e11d48"),
        "cancelled": ("#94a3b8", "#64748b"),
    }

    class CanvasBackground(QWidget):
        """Paints the deep Liquid Sapphire ambient glow (dark) or soft pearl canvas (light)."""

        def __init__(self, parent: QWidget | None = None) -> None:
            super().__init__(parent)
            self.dark_mode = True

        def paintEvent(self, _event: Any) -> None:
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing, True)
            w, h = self.width(), self.height()

            if self.dark_mode:
                base = QLinearGradient(0, 0, w, h)
                base.setColorAt(0.0, QColor("#020612"))
                base.setColorAt(0.48, QColor("#07132e"))
                base.setColorAt(1.0, QColor("#030817"))
                p.fillRect(0, 0, w, h, QBrush(base))

                # Ambient glowing sapphire orbs in the background depth
                for cx, cy, r, col in (
                    (w * 0.18, h * 0.14, w * 0.50, QColor(37, 99, 235, 58)),
                    (w * 0.88, h * 0.42, w * 0.46, QColor(56, 189, 248, 40)),
                    (w * 0.25, h * 0.85, w * 0.48, QColor(99, 102, 241, 44)),
                ):
                    rg = QRadialGradient(QPointF(cx, cy), r)
                    rg.setColorAt(0.0, col)
                    rg.setColorAt(1.0, QColor(0, 0, 0, 0))
                    p.setBrush(QBrush(rg))
                    p.setPen(Qt.NoPen)
                    p.drawEllipse(QPointF(cx, cy), r, r)
            else:
                base = QLinearGradient(0, 0, w, h)
                base.setColorAt(0.0, QColor("#f2f3f8"))
                base.setColorAt(0.55, QColor("#eceef5"))
                base.setColorAt(1.0, QColor("#f4effa"))
                p.fillRect(0, 0, w, h, QBrush(base))

                # Soft pastel lavender ambient tint
                rg = QRadialGradient(QPointF(w * 0.82, h * 0.15), w * 0.55)
                rg.setColorAt(0.0, QColor(236, 72, 153, 24))
                rg.setColorAt(0.5, QColor(139, 92, 246, 18))
                rg.setColorAt(1.0, QColor(0, 0, 0, 0))
                p.setBrush(QBrush(rg))
                p.setPen(Qt.NoPen)
                p.drawEllipse(QPointF(w * 0.82, h * 0.15), w * 0.55, w * 0.55)

    class LiquidCard(QWidget):
        """
        Signature card widget:
        - Dark mode: Liquid Sapphire Glass with glowing specular rim flares (Image 3).
        - Light mode: Floating Soft-Neumorphic pure white card with smooth drop shadow (Images 1 & 4).
        """

        def __init__(self, radius: int = 20, flare_pos: str = "top", parent: QWidget | None = None) -> None:
            super().__init__(parent)
            self._radius = radius
            self._flare_pos = flare_pos
            self.dark_mode = True
            self.accent_hex = "#38bdf8"

            self._shadow = QGraphicsDropShadowEffect(self)
            self._shadow.setBlurRadius(26)
            self._shadow.setOffset(0, 8)
            self._shadow.setColor(QColor(0, 0, 0, 95))
            self.setGraphicsEffect(self._shadow)

        def set_theme(self, dark: bool, accent_hex: str | None = None) -> None:
            self.dark_mode = dark
            if accent_hex:
                self.accent_hex = accent_hex
            if dark:
                self._shadow.setBlurRadius(28)
                self._shadow.setOffset(0, 8)
                self._shadow.setColor(QColor(2, 8, 28, 145))
            else:
                self._shadow.setBlurRadius(30)
                self._shadow.setOffset(0, 10)
                self._shadow.setColor(QColor(115, 118, 160, 48))
            self.update()

        def paintEvent(self, _event: Any) -> None:
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing, True)
            rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
            path = QPainterPath()
            path.addRoundedRect(rect, self._radius, self._radius)

            if self.dark_mode:
                # Frosted sapphire translucent glass body
                fill = QLinearGradient(rect.topLeft(), rect.bottomRight())
                fill.setColorAt(0.0, QColor(42, 82, 152, 62))
                fill.setColorAt(0.45, QColor(12, 24, 54, 150))
                fill.setColorAt(1.0, QColor(36, 74, 142, 74))
                p.fillPath(path, QBrush(fill))

                # Subtle inner soft radial blue reflection
                inner = QRadialGradient(
                    QPointF(rect.width() * 0.22, rect.height() * 0.15),
                    max(rect.width(), rect.height()) * 0.65,
                )
                inner.setColorAt(0.0, QColor(125, 211, 252, 26))
                inner.setColorAt(1.0, QColor(15, 23, 42, 0))
                p.fillPath(path, QBrush(inner))

                # Crystal rim stroke
                rim_grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
                rim_grad.setColorAt(0.0, QColor(191, 219, 254, 155))
                rim_grad.setColorAt(0.35, QColor(96, 165, 250, 72))
                rim_grad.setColorAt(0.70, QColor(56, 189, 248, 52))
                rim_grad.setColorAt(1.0, QColor(186, 230, 253, 145))
                p.setPen(QPen(QBrush(rim_grad), 1.3))
                p.drawPath(path)

                # Signature photorealistic rim light flares hugging the border (Image 3!)
                p.save()
                p.setClipPath(path)
                fx1 = rect.left() + rect.width() * (0.30 if self._flare_pos == "top" else 0.72)
                self._draw_flare(p, fx1, rect.top() + 1.0, 56.0, QColor(self.accent_hex))

                fx2 = rect.left() + rect.width() * (0.74 if self._flare_pos == "top" else 0.26)
                self._draw_flare(p, fx2, rect.bottom() - 1.0, 48.0, QColor("#60a5fa"))
                p.restore()
            else:
                # Soft floating pure-white card (Images 1 & 4)
                fill = QLinearGradient(rect.topLeft(), rect.bottomRight())
                fill.setColorAt(0.0, QColor("#ffffff"))
                fill.setColorAt(1.0, QColor("#fafbfe"))
                p.fillPath(path, QBrush(fill))
                p.setPen(QPen(QColor(255, 255, 255, 220), 1.2))
                p.drawPath(path)

        @staticmethod
        def _draw_flare(p: QPainter, x: float, y: float, radius: float, tint: QColor) -> None:
            # 1. Soft seamless ambient halo (true circle so alpha reaches 0 before edge!)
            halo = QRadialGradient(QPointF(x, y), radius)
            c_mid = QColor(tint)
            c_mid.setAlpha(75)
            halo.setColorAt(0.0, QColor(224, 242, 254, 155))
            halo.setColorAt(0.32, c_mid)
            halo.setColorAt(1.0, QColor(tint.red(), tint.green(), tint.blue(), 0))
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(halo))
            p.drawEllipse(QPointF(x, y), radius, radius)

            # 2. Razor-sharp luminous specular glint hugging the curved rim
            line_grad = QLinearGradient(x - radius * 0.9, y, x + radius * 0.9, y)
            line_grad.setColorAt(0.0, QColor(tint.red(), tint.green(), tint.blue(), 0))
            line_grad.setColorAt(0.30, QColor(tint.red(), tint.green(), tint.blue(), 190))
            line_grad.setColorAt(0.50, QColor(255, 255, 255, 255))
            line_grad.setColorAt(0.70, QColor(tint.red(), tint.green(), tint.blue(), 190))
            line_grad.setColorAt(1.0, QColor(tint.red(), tint.green(), tint.blue(), 0))
            pen = QPen(QBrush(line_grad), 2.8)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            p.drawLine(QPointF(x - radius * 0.9, y), QPointF(x + radius * 0.9, y))

    class EqualizerPill(QWidget):
        """
        Animated 4-bar Equalizer pill widget inspired directly by Image 4's glowing
        violet equalizer card — smoothly dances when listening, calm pulse when idle.
        """

        clicked = pyqtSignal()

        def __init__(self, parent: QWidget | None = None) -> None:
            super().__init__(parent)
            self.setFixedSize(88, 52)
            self.setCursor(QCursor(Qt.PointingHandCursor))
            self.dark_mode = True
            self._active = False
            self._phase = 0.0

            self._shadow = QGraphicsDropShadowEffect(self)
            self._shadow.setBlurRadius(20)
            self._shadow.setOffset(0, 6)
            self._shadow.setColor(QColor(124, 58, 237, 85))
            self.setGraphicsEffect(self._shadow)

            self._timer = QTimer(self)
            self._timer.timeout.connect(self._tick)
            self._timer.start(35)

        def set_state(self, active: bool, dark: bool) -> None:
            self._active = active
            self.dark_mode = dark
            self._shadow.setColor(QColor(56, 189, 248, 105) if dark else QColor(139, 92, 246, 95))
            self.update()

        def _tick(self) -> None:
            self._phase = (self._phase + (0.28 if self._active else 0.06)) % (math.tau * 8)
            self.update()

        def mousePressEvent(self, event: Any) -> None:
            if event.button() == Qt.LeftButton:
                self.clicked.emit()
            super().mousePressEvent(event)

        def paintEvent(self, _event: Any) -> None:
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing, True)
            rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
            path = QPainterPath()
            path.addRoundedRect(rect, 18.0, 18.0)

            grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
            if self.dark_mode:
                if self._active:
                    grad.setColorAt(0.0, QColor("#06b6d4"))
                    grad.setColorAt(1.0, QColor("#6366f1"))
                else:
                    grad.setColorAt(0.0, QColor("#1d4ed8"))
                    grad.setColorAt(1.0, QColor("#0ea5e9"))
            else:
                grad.setColorAt(0.0, QColor("#ec4899"))
                grad.setColorAt(0.55, QColor("#a855f7"))
                grad.setColorAt(1.0, QColor("#6d28d9"))

            p.fillPath(path, QBrush(grad))
            p.setPen(QPen(QColor(255, 255, 255, 95), 1.0))
            p.drawPath(path)

            # 4 crisp white equalizer sliders (exact Image 4 motif!)
            track_h = rect.height() - 20.0
            bar_w = 6.0
            spacing = 12.0
            start_x = (self.width() - (4 * bar_w + 3 * spacing)) / 2.0
            base_y = 10.0

            p.setPen(Qt.NoPen)
            for i in range(4):
                x = start_x + i * (bar_w + spacing)
                # Subtle track
                p.setBrush(QColor(255, 255, 255, 65))
                p.drawRoundedRect(QRectF(x, base_y, bar_w, track_h), 3.0, 3.0)

                # Animated bright white bar fill
                if self._active:
                    frac = 0.25 + 0.72 * (0.5 + 0.5 * math.sin(self._phase + i * 1.15))
                else:
                    static_levels = (0.48, 0.76, 0.36, 0.68)
                    frac = static_levels[i] + 0.08 * math.sin(self._phase + i * 0.9)
                fh = max(6.0, track_h * frac)
                p.setBrush(QColor("#ffffff"))
                p.drawRoundedRect(QRectF(x, base_y + (track_h - fh), bar_w, fh), 3.0, 3.0)

    class PillProgressBar(QWidget):
        """Image-1 inspired smooth rounded pill gradient progress meter."""

        def __init__(self, parent: QWidget | None = None) -> None:
            super().__init__(parent)
            self.setFixedHeight(10)
            self._value = 0.0
            self.dark_mode = True

        def set_value(self, fraction: float) -> None:
            self._value = max(0.0, min(1.0, float(fraction)))
            self.update()

        def set_dark(self, dark: bool) -> None:
            self.dark_mode = dark
            self.update()

        def paintEvent(self, _event: Any) -> None:
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing, True)
            rect = QRectF(0.0, 0.0, self.width(), self.height())
            r = rect.height() / 2.0

            p.setPen(Qt.NoPen)
            p.setBrush(QColor(148, 163, 184, 48) if self.dark_mode else QColor(226, 222, 245))
            p.drawRoundedRect(rect, r, r)

            if self._value > 0.01:
                fill_w = max(rect.height(), rect.width() * self._value)
                grad = QLinearGradient(0, 0, fill_w, 0)
                if self.dark_mode:
                    grad.setColorAt(0.0, QColor("#38bdf8"))
                    grad.setColorAt(1.0, QColor("#6366f1"))
                else:
                    grad.setColorAt(0.0, QColor("#ec4899"))
                    grad.setColorAt(0.55, QColor("#a855f7"))
                    grad.setColorAt(1.0, QColor("#6d28d9"))
                p.setBrush(QBrush(grad))
                p.drawRoundedRect(QRectF(0.0, 0.0, fill_w, rect.height()), r, r)

    class TogglePill(QWidget):
        """Image-1 inspired tactile pink-violet / cyan-sapphire pill toggle switch."""

        toggled = pyqtSignal(bool)

        def __init__(self, checked: bool = True, parent: QWidget | None = None) -> None:
            super().__init__(parent)
            self.setFixedSize(44, 24)
            self.setCursor(QCursor(Qt.PointingHandCursor))
            self._checked = checked
            self.dark_mode = True

        def is_checked(self) -> bool:
            return self._checked

        def set_dark(self, dark: bool) -> None:
            self.dark_mode = dark
            self.update()

        def mousePressEvent(self, event: Any) -> None:
            if event.button() == Qt.LeftButton:
                self._checked = not self._checked
                self.toggled.emit(self._checked)
                self.update()
            super().mousePressEvent(event)

        def paintEvent(self, _event: Any) -> None:
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing, True)
            rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
            r = rect.height() / 2.0

            if self._checked:
                grad = QLinearGradient(0, 0, self.width(), 0)
                if self.dark_mode:
                    grad.setColorAt(0.0, QColor("#0ea5e9"))
                    grad.setColorAt(1.0, QColor("#6366f1"))
                else:
                    grad.setColorAt(0.0, QColor("#ec4899"))
                    grad.setColorAt(1.0, QColor("#7c3aed"))
                p.setBrush(QBrush(grad))
            else:
                p.setBrush(QColor(51, 65, 85, 160) if self.dark_mode else QColor("#cbd5e1"))
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(rect, r, r)

            knob_d = self.height() - 6.0
            kx = (self.width() - knob_d - 3.0) if self._checked else 3.0
            p.setBrush(QColor("#ffffff"))
            p.drawEllipse(QRectF(kx, 3.0, knob_d, knob_d))

    class _Signals(QObject):
        result_ready = pyqtSignal(dict, bool)

    class ConfirmDialog(QDialog):
        """Matching Liquid Glass / Pearl Neumorphic confirmation dialog."""

        def __init__(self, parent: QWidget, data: dict[str, Any], safe_power_mode: bool, dark: bool = True) -> None:
            super().__init__(parent)
            self.setWindowTitle("Confirmation Required")
            self.setModal(True)
            self.setFixedWidth(440)

            bg = "#07142e" if dark else "#ffffff"
            fg = "#f8fafc" if dark else "#1e1b4b"
            sub = "#94a3b8" if dark else "#64748b"
            bdr = "#38bdf8" if dark else "#a855f7"
            self.setStyleSheet(
                f"QDialog {{ background: {bg}; border: 1.5px solid {bdr}; border-radius: 20px; }}"
                f"QLabel {{ color: {fg}; background: transparent; }}"
            )

            vl = QVBoxLayout(self)
            vl.setContentsMargins(24, 20, 24, 22)
            vl.setSpacing(10)

            badge = QLabel("CONFIRMATION REQUIRED")
            badge.setStyleSheet(
                "background: rgba(250, 204, 21, 0.16); color: #f59e0b; border-radius: 10px; "
                "padding: 4px 10px; font-size: 8pt; font-weight: 800; letter-spacing: 0.7px;"
            )
            badge.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            vl.addWidget(badge)

            cmd = QLabel(f'"{data.get("text") or "-"}"')
            cmd.setWordWrap(True)
            cmd.setStyleSheet("font-size: 13.5pt; font-weight: 700; margin-top: 2px;")
            vl.addWidget(cmd)

            intent = str(data.get("intent") or "unknown")
            note_txt = (
                "Safe Power Mode is ON — confirming tests this safely without powering off your PC."
                if (safe_power_mode and intent in POWER_INTENTS)
                else f"Confirm executing high-risk intent '{intent}'?"
            )
            note = QLabel(note_txt)
            note.setWordWrap(True)
            note.setStyleSheet(f"color: {sub}; font-size: 9pt; padding-bottom: 6px;")
            vl.addWidget(note)

            row = QHBoxLayout()
            row.addStretch()

            cancel_btn = QPushButton("Cancel")
            cancel_btn.setCursor(QCursor(Qt.PointingHandCursor))
            cancel_btn.setStyleSheet(
                "QPushButton { background: rgba(244, 63, 94, 0.14); color: #f43f5e; border: 1px solid #f43f5e; "
                "border-radius: 17px; padding: 8px 18px; font-weight: 700; }"
                "QPushButton:hover { background: #f43f5e; color: #ffffff; }"
            )
            cancel_btn.clicked.connect(self.reject)
            row.addWidget(cancel_btn)

            ok_grad = (
                "qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #06b6d4, stop:1 #3b82f6)"
                if dark
                else "qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #ec4899, stop:1 #7c3aed)"
            )
            ok_btn = QPushButton("Confirm")
            ok_btn.setCursor(QCursor(Qt.PointingHandCursor))
            ok_btn.setStyleSheet(
                f"QPushButton {{ background: {ok_grad}; color: #ffffff; border: none; "
                "border-radius: 17px; padding: 8px 22px; font-weight: 700; }"
            )
            ok_btn.clicked.connect(self.accept)
            row.addWidget(ok_btn)
            vl.addLayout(row)

    class HistoryDialog(QDialog):
        """Clean history drawer dialog matching active Dark Glass / Pearl Light theme."""

        def __init__(self, parent: "VoiceAssistantWindow") -> None:
            super().__init__(parent)
            self.setWindowTitle("Command History")
            self.resize(470, 500)
            dark = parent.theme_name == "dark"
            bg = "#050d21" if dark else "#f2f3f8"
            card = "#0c1c3d" if dark else "#ffffff"
            fg = "#f8fafc" if dark else "#1e1b4b"
            sub = "#94a3b8" if dark else "#64748b"
            bdr = "rgba(147, 197, 253, 0.25)" if dark else "#e2e8f0"
            self.setStyleSheet(f"QDialog {{ background: {bg}; color: {fg}; }} QLabel {{ background: transparent; }}")

            vl = QVBoxLayout(self)
            vl.setContentsMargins(18, 16, 18, 16)
            vl.setSpacing(10)

            top = QHBoxLayout()
            hdr = QLabel(f"Command History ({len(parent.history)})")
            hdr.setStyleSheet(f"color: {fg}; font-size: 11.5pt; font-weight: 700;")
            top.addWidget(hdr)
            top.addStretch()

            for txt, fn in (("Export JSON", lambda: (parent.export_history(), self.accept())),
                            ("Clear", lambda: (parent.clear_history(), self.accept()))):
                b = QPushButton(txt)
                b.setCursor(QCursor(Qt.PointingHandCursor))
                b.setStyleSheet(f"background:{card}; color:{fg}; border:1px solid {bdr}; border-radius:13px; padding:5px 12px; font-size:8.5pt; font-weight:600;")
                b.clicked.connect(fn)
                top.addWidget(b)
            vl.addLayout(top)

            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")
            inner = QWidget()
            inner.setStyleSheet("background: transparent;")
            il = QVBoxLayout(inner)
            il.setContentsMargins(0, 0, 4, 0)
            il.setSpacing(8)

            if not parent.history:
                emp = QLabel("No commands executed yet.")
                emp.setAlignment(Qt.AlignCenter)
                emp.setStyleSheet(f"color: {sub}; padding: 48px 0;")
                il.addWidget(emp)
            else:
                for item in parent.history:
                    d = item["data"]
                    st = str(d.get("status") or "ready")
                    acc = STATUS_ACCENTS.get(st, STATUS_ACCENTS["ready"])[0 if dark else 1]
                    row = QFrame()
                    row.setCursor(QCursor(Qt.PointingHandCursor))
                    row.setStyleSheet(f"QFrame {{ background: {card}; border: 1px solid {bdr}; border-radius: 14px; }}")
                    rl = QVBoxLayout(row)
                    rl.setContentsMargins(14, 9, 14, 9)
                    rl.setSpacing(2)

                    tr = QHBoxLayout()
                    cl = QLabel(str(d.get("text") or "—"))
                    cl.setStyleSheet(f"color: {fg}; font-weight: 700; font-size: 9.5pt;")
                    ts = QLabel(item["timestamp"])
                    ts.setStyleSheet(f"color: {sub}; font-size: 8pt;")
                    tr.addWidget(cl, 1)
                    tr.addWidget(ts)
                    rl.addLayout(tr)

                    br = QHBoxLayout()
                    ilbl = QLabel(str(d.get("intent") or "unknown"))
                    ilbl.setStyleSheet(f"color: {sub}; font-family: 'DejaVu Sans Mono', Consolas, monospace; font-size: 8.2pt;")
                    slbl = QLabel(STATUS_LABELS.get(st, st))
                    slbl.setStyleSheet(f"color: {acc}; font-weight: 700; font-size: 8pt;")
                    br.addWidget(ilbl)
                    br.addStretch()
                    br.addWidget(slbl)
                    rl.addLayout(br)

                    def _pick(_e: Any = None, payload: dict[str, Any] = d) -> None:
                        parent._current_data = payload
                        parent._update_view(payload)
                        self.accept()

                    row.mousePressEvent = _pick  # type: ignore[method-assign]
                    il.addWidget(row)

            il.addStretch()
            scroll.setWidget(inner)
            vl.addWidget(scroll, 1)

    class VoiceAssistantWindow(QMainWindow):
        """Signature Liquid Sapphire Glass (Dark) & Pearl Magenta-Violet (Light) Window."""

        def __init__(
            self,
            start_handler: Callable[[], dict[str, Any]] | None = None,
            text_handler: Callable[[str], dict[str, Any]] | None = None,
            voice_available: bool | None = None,
        ) -> None:
            super().__init__()
            self.start_handler = start_handler
            self.text_handler = text_handler or _default_text_pipeline
            self.voice_available = voice_available

            self.theme_name = "dark"
            self.safe_power_mode = True
            self.tts_enabled = False
            self.history: list[dict[str, Any]] = []
            self.stats = {"total": 0, "executed": 0, "blocked": 0, "failed": 0}
            self._demo_index = 0
            self._is_busy = False
            self._current_data: dict[str, Any] | None = None

            self._signals = _Signals()
            self._signals.result_ready.connect(self._on_async_result)

            self.setWindowTitle("Voice Linux Assistant — Team Linux Helwan")
            self.resize(560, 760)
            self.setMinimumSize(480, 650)

            self._build_ui()
            self._apply_theme()

        def _make_shadow(self, blur: int = 22, dy: int = 6, color: QColor | None = None) -> QGraphicsDropShadowEffect:
            eff = QGraphicsDropShadowEffect(self)
            eff.setBlurRadius(blur)
            eff.setOffset(0, dy)
            eff.setColor(color or QColor(0, 0, 0, 80))
            return eff

        def _build_ui(self) -> None:
            self.canvas = CanvasBackground()
            self.setCentralWidget(self.canvas)

            layout = QVBoxLayout(self.canvas)
            layout.setContentsMargins(28, 22, 28, 20)
            layout.setSpacing(15)

            # ---- Header: Centered Wireframe Title + Circular Utility Buttons ----
            hdr_row = QHBoxLayout()
            hdr_row.setSpacing(8)

            # Left balance spacer matching right buttons
            self.history_icon_btn = QPushButton("☰")
            self.history_icon_btn.setToolTip("Command History")
            self.history_icon_btn.setFixedSize(38, 38)
            self.history_icon_btn.setCursor(QCursor(Qt.PointingHandCursor))
            self.history_icon_btn.clicked.connect(self._open_history)
            self.history_icon_btn.setGraphicsEffect(self._make_shadow(18, 4))
            hdr_row.addWidget(self.history_icon_btn)

            title_col = QVBoxLayout()
            title_col.setSpacing(4)
            self.title_lbl = QLabel("Voice Linux Assistant")
            self.title_lbl.setAlignment(Qt.AlignCenter)
            title_col.addWidget(self.title_lbl)

            pill_wrap = QHBoxLayout()
            pill_wrap.addStretch()
            self.status_pill = QLabel("● Ready")
            self.status_pill.setAlignment(Qt.AlignCenter)
            self.status_pill.setFixedHeight(26)
            pill_wrap.addWidget(self.status_pill)
            pill_wrap.addStretch()
            title_col.addLayout(pill_wrap)
            hdr_row.addLayout(title_col, 1)

            self.theme_icon_btn = QPushButton("☀")
            self.theme_icon_btn.setToolTip("Switch Liquid Glass Dark / Pearl Violet Light")
            self.theme_icon_btn.setFixedSize(38, 38)
            self.theme_icon_btn.setCursor(QCursor(Qt.PointingHandCursor))
            self.theme_icon_btn.clicked.connect(self.toggle_theme)
            self.theme_icon_btn.setGraphicsEffect(self._make_shadow(18, 4))
            hdr_row.addWidget(self.theme_icon_btn)

            layout.addLayout(hdr_row)

            # ---- 1. START HERO ROW (Start Pill + Image-4 4-Bar Equalizer Card) ----
            start_row = QHBoxLayout()
            start_row.setSpacing(12)

            self.start_btn = QPushButton("Start Listening")
            self.start_btn.setFixedHeight(52)
            self.start_btn.setCursor(QCursor(Qt.PointingHandCursor))
            self.start_btn.clicked.connect(self.start_listening)
            self._start_shadow = self._make_shadow(26, 8, QColor(56, 189, 248, 90))
            self.start_btn.setGraphicsEffect(self._start_shadow)
            start_row.addWidget(self.start_btn, 1)

            self.eq_widget = EqualizerPill()
            self.eq_widget.clicked.connect(self.start_listening)
            start_row.addWidget(self.eq_widget)

            layout.addLayout(start_row)

            # Slim pill natural-speech / text bar (Image 1 pill input + circular arrow button!)
            input_row = QHBoxLayout()
            input_row.setSpacing(10)

            self.cmd_input = QLineEdit()
            self.cmd_input.setFixedHeight(42)
            self.cmd_input.setPlaceholderText('Speak naturally or type... e.g. "I want to browse the web"')
            self.cmd_input.returnPressed.connect(self.submit_text_command)
            self.cmd_input.setGraphicsEffect(self._make_shadow(18, 5))
            input_row.addWidget(self.cmd_input, 1)

            self.run_btn = QPushButton("→")
            self.run_btn.setFixedSize(42, 42)
            self.run_btn.setCursor(QCursor(Qt.PointingHandCursor))
            self.run_btn.clicked.connect(self.submit_text_command)
            self.run_btn.setGraphicsEffect(self._make_shadow(20, 6))
            input_row.addWidget(self.run_btn)

            layout.addLayout(input_row)

            # ---- 2. TEXT CARD (Wireframe Block 2) ----
            self.text_card = LiquidCard(radius=20, flare_pos="top")
            tl = QVBoxLayout(self.text_card)
            tl.setContentsMargins(20, 14, 20, 16)
            tl.setSpacing(6)
            self.text_cap = QLabel("TEXT")
            tl.addWidget(self.text_cap)
            self.text_lbl = QLabel("Tap Start Listening and speak freely...")
            self.text_lbl.setWordWrap(True)
            tl.addWidget(self.text_lbl)
            layout.addWidget(self.text_card)

            # ---- 3. INTENT CARD (Wireframe Block 3) ----
            self.intent_card = LiquidCard(radius=20, flare_pos="bottom")
            il = QVBoxLayout(self.intent_card)
            il.setContentsMargins(20, 14, 20, 16)
            il.setSpacing(10)

            ihdr = QHBoxLayout()
            self.intent_cap = QLabel("INTENT")
            self.conf_lbl = QLabel("0%")
            ihdr.addWidget(self.intent_cap)
            ihdr.addStretch()
            ihdr.addWidget(self.conf_lbl)
            il.addLayout(ihdr)

            irow = QHBoxLayout()
            irow.setSpacing(8)
            self.intent_lbl = QLabel("—")
            irow.addWidget(self.intent_lbl)
            self.entities_row = QHBoxLayout()
            self.entities_row.setSpacing(6)
            irow.addLayout(self.entities_row)
            irow.addStretch()
            il.addLayout(irow)

            self.conf_bar = PillProgressBar()
            il.addWidget(self.conf_bar)
            layout.addWidget(self.intent_card)

            # ---- 4. RESULT CARD (Wireframe Block 4 — Expands) ----
            self.result_card = LiquidCard(radius=22, flare_pos="top")
            rl = QVBoxLayout(self.result_card)
            rl.setContentsMargins(20, 14, 20, 16)
            rl.setSpacing(8)

            rhdr = QHBoxLayout()
            self.result_cap = QLabel("RESULT")
            self.result_status_lbl = QLabel("READY")
            rhdr.addWidget(self.result_cap)
            rhdr.addStretch()
            rhdr.addWidget(self.result_status_lbl)
            rl.addLayout(rhdr)

            self.result_box = QPlainTextEdit()
            self.result_box.setReadOnly(True)
            self.result_box.setPlaceholderText("Linux output or security decision appears here...")
            rl.addWidget(self.result_box, 1)
            layout.addWidget(self.result_card, 1)

            # ---- Clean Tactile Bottom Bar (Image-1 Pill Toggle + Demo + History) ----
            footer = QHBoxLayout()
            footer.setSpacing(10)

            self.history_btn = QPushButton("History (0)")
            self.history_btn.setFixedHeight(32)
            self.history_btn.setCursor(QCursor(Qt.PointingHandCursor))
            self.history_btn.clicked.connect(self._open_history)
            footer.addWidget(self.history_btn)

            self.demo_btn = QPushButton("Next Demo")
            self.demo_btn.setFixedHeight(32)
            self.demo_btn.setCursor(QCursor(Qt.PointingHandCursor))
            self.demo_btn.clicked.connect(self.cycle_demo)
            footer.addWidget(self.demo_btn)

            footer.addStretch()

            self.safe_lbl = QLabel("Safe Power")
            footer.addWidget(self.safe_lbl)
            self.safe_toggle = TogglePill(checked=True)
            self.safe_toggle.toggled.connect(self._on_safe_toggled)
            footer.addWidget(self.safe_toggle)

            layout.addLayout(footer)

        def _apply_theme(self) -> None:
            dark = self.theme_name == "dark"
            self.canvas.dark_mode = dark
            self.canvas.update()

            title_col = "#f8fafc" if dark else "#1e1b4b"
            cap_col = "#7dd3fc" if dark else "#8b5cf6"
            body_col = "#f1f5f9" if dark else "#1e293b"
            muted_col = "#94a3b8" if dark else "#64748b"

            self.title_lbl.setStyleSheet(
                f"color: {title_col}; font-size: 16.5pt; font-weight: 800; letter-spacing: -0.2px; background: transparent;"
            )
            for cap in (self.text_cap, self.intent_cap, self.result_cap, self.conf_lbl):
                cap.setStyleSheet(
                    f"color: {cap_col}; font-size: 8pt; font-weight: 800; letter-spacing: 1.1px; background: transparent;"
                )
            self.text_lbl.setStyleSheet(f"color: {body_col}; font-size: 11.8pt; font-weight: 600; background: transparent;")
            self.intent_lbl.setStyleSheet(
                f"color: {body_col}; font-family: 'DejaVu Sans Mono', Consolas, monospace; font-size: 11.5pt; font-weight: 700; background: transparent;"
            )
            self.safe_lbl.setStyleSheet(f"color: {muted_col}; font-size: 8.5pt; font-weight: 700; background: transparent;")

            self.theme_icon_btn.setText("☀" if dark else "☾")
            circ_qss = (
                "QPushButton { background: rgba(30, 58, 120, 0.55); color: #bae6fd; "
                "border: 1.2px solid rgba(147, 197, 253, 0.42); border-radius: 19px; font-size: 11pt; font-weight: 700; }"
                "QPushButton:hover { background: rgba(56, 189, 248, 0.30); color: #ffffff; border-color: #7dd3fc; }"
                if dark
                else
                "QPushButton { background: #ffffff; color: #7c3aed; border: 1px solid #eceef8; "
                "border-radius: 19px; font-size: 11pt; font-weight: 700; }"
                "QPushButton:hover { background: #f5f3ff; color: #ec4899; }"
            )
            self.history_icon_btn.setStyleSheet(circ_qss)
            self.theme_icon_btn.setStyleSheet(circ_qss)

            if dark:
                self.start_btn.setStyleSheet(
                    "QPushButton { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #0ea5e9, stop:0.5 #2563eb, stop:1 #6366f1); "
                    "color: #ffffff; border: 1.2px solid rgba(186, 230, 253, 0.55); border-radius: 26px; font-size: 11pt; font-weight: 800; }"
                    "QPushButton:hover { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #38bdf8, stop:0.5 #3b82f6, stop:1 #818cf8); }"
                    "QPushButton:disabled { background: rgba(14, 165, 233, 0.45); color: #e0f2fe; }"
                )
                self._start_shadow.setColor(QColor(56, 189, 248, 105))
                self.cmd_input.setStyleSheet(
                    "QLineEdit { background: rgba(12, 26, 58, 0.72); color: #f8fafc; "
                    "border: 1.2px solid rgba(147, 197, 253, 0.30); border-radius: 21px; padding: 0 18px; font-size: 9.5pt; }"
                    "QLineEdit:focus { border: 1.4px solid #38bdf8; background: rgba(15, 34, 74, 0.88); }"
                )
                self.run_btn.setStyleSheet(
                    "QPushButton { background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #0ea5e9, stop:1 #6366f1); "
                    "color: #ffffff; border: 1px solid rgba(186,230,253,0.45); border-radius: 21px; font-size: 13pt; font-weight: 800; }"
                    "QPushButton:hover { background: #38bdf8; }"
                )
                foot_qss = (
                    "QPushButton { background: rgba(20, 40, 86, 0.52); color: #cbd5e1; "
                    "border: 1px solid rgba(147, 197, 253, 0.25); border-radius: 16px; padding: 0 14px; font-size: 8.5pt; font-weight: 700; }"
                    "QPushButton:hover { background: rgba(56, 189, 248, 0.24); color: #ffffff; border-color: #7dd3fc; }"
                )
            else:
                self.start_btn.setStyleSheet(
                    "QPushButton { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #ec4899, stop:0.55 #a855f7, stop:1 #6d28d9); "
                    "color: #ffffff; border: none; border-radius: 26px; font-size: 11pt; font-weight: 800; }"
                    "QPushButton:hover { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #f472b6, stop:0.55 #c084fc, stop:1 #7c3aed); }"
                    "QPushButton:disabled { background: #c084fc; color: #ffffff; }"
                )
                self._start_shadow.setColor(QColor(168, 85, 247, 100))
                self.cmd_input.setStyleSheet(
                    "QLineEdit { background: #ffffff; color: #1e1b4b; border: 1.2px solid #e6e4f2; "
                    "border-radius: 21px; padding: 0 18px; font-size: 9.5pt; }"
                    "QLineEdit:focus { border: 1.5px solid #a855f7; }"
                )
                self.run_btn.setStyleSheet(
                    "QPushButton { background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #ec4899, stop:1 #7c3aed); "
                    "color: #ffffff; border: none; border-radius: 21px; font-size: 13pt; font-weight: 800; }"
                    "QPushButton:hover { background: #9333ea; }"
                )
                foot_qss = (
                    "QPushButton { background: #ffffff; color: #6d28d9; border: 1px solid #e9e6f6; "
                    "border-radius: 16px; padding: 0 14px; font-size: 8.5pt; font-weight: 700; }"
                    "QPushButton:hover { background: #f5f3ff; color: #ec4899; }"
                )

            self.history_btn.setStyleSheet(foot_qss)
            self.demo_btn.setStyleSheet(foot_qss)

            for card in (self.text_card, self.intent_card, self.result_card):
                card.set_theme(dark)
            self.eq_widget.set_state(self._is_busy, dark)
            self.conf_bar.set_dark(dark)
            self.safe_toggle.set_dark(dark)

            if self._current_data is not None:
                self._update_view(self._current_data)
            else:
                self._set_status("ready")
                self.result_box.setStyleSheet(
                    f"background: transparent; border: none; color: {muted_col}; "
                    "font-family: 'DejaVu Sans Mono', Consolas, monospace; font-size: 9.5pt;"
                )

        def toggle_theme(self) -> None:
            self.theme_name = "light" if self.theme_name == "dark" else "dark"
            self._apply_theme()

        def _on_safe_toggled(self, checked: bool) -> None:
            self.safe_power_mode = checked

        def _open_history(self) -> None:
            HistoryDialog(self).exec_()

        def _set_status(self, state: str) -> None:
            dark = self.theme_name == "dark"
            key = state if state in STATUS_ACCENTS else "ready"
            acc = STATUS_ACCENTS[key][0 if dark else 1]
            label = STATUS_LABELS.get(key, key.title())
            pill_bg = "rgba(15, 35, 78, 0.72)" if dark else "#ffffff"
            self.status_pill.setText(f"● {label}")
            self.status_pill.setStyleSheet(
                f"background: {pill_bg}; color: {acc}; border: 1.2px solid {acc}; "
                "border-radius: 13px; padding: 2px 14px; font-size: 8.5pt; font-weight: 700;"
            )
            self.result_status_lbl.setText(label.upper())
            self.result_status_lbl.setStyleSheet(
                f"color: {acc}; font-size: 8pt; font-weight: 800; letter-spacing: 0.9px; background: transparent;"
            )
            self.result_card.set_theme(dark, acc)

        def _set_entities(self, pairs: list[tuple[str, str]]) -> None:
            while self.entities_row.count():
                item = self.entities_row.takeAt(0)
                w = item.widget()
                if w is not None:
                    w.setParent(None)
                    w.deleteLater()
            dark = self.theme_name == "dark"
            pill_qss = (
                "background: rgba(56, 189, 248, 0.16); color: #7dd3fc; border: 1px solid rgba(56, 189, 248, 0.42); "
                "border-radius: 10px; padding: 3px 10px; font-family: 'DejaVu Sans Mono', Consolas, monospace; font-size: 8.5pt; font-weight: 700;"
                if dark
                else
                "background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #fce7f3, stop:1 #ede9fe); color: #7c3aed; "
                "border: 1px solid #ddd6fe; border-radius: 10px; padding: 3px 10px; font-family: 'DejaVu Sans Mono', Consolas, monospace; font-size: 8.5pt; font-weight: 700;"
            )
            for k, v in pairs:
                tag = QLabel(f"{k}: {v}")
                tag.setStyleSheet(pill_qss)
                self.entities_row.addWidget(tag)

        def _set_busy(self, busy: bool, listening: bool = False) -> None:
            self._is_busy = busy
            self.start_btn.setEnabled(not busy)
            self.run_btn.setEnabled(not busy)
            self.demo_btn.setEnabled(not busy)
            self.eq_widget.set_state(busy, self.theme_name == "dark")
            if busy and listening:
                self.start_btn.setText("Listening... Speak now")
                self._set_status("listening")
            elif busy:
                self.start_btn.setText("Processing...")
                self._set_status("pending")
            else:
                self.start_btn.setText("Start Listening")

        # ---- Handlers ----

        def set_start_handler(self, fn: Callable[[], dict[str, Any]] | None, voice_available: bool | None = None) -> None:
            self.start_handler = fn
            if voice_available is not None:
                self.voice_available = voice_available

        def set_text_handler(self, fn: Callable[[str], dict[str, Any]]) -> None:
            self.text_handler = fn

        def start_listening(self) -> None:
            if self._is_busy:
                return
            if self.start_handler is None:
                self.cycle_demo()
                return
            if self.voice_available is False:
                self.render(
                    {
                        "text": "(microphone unavailable)",
                        "intent": "unknown",
                        "confidence": 0.0,
                        "entities": {},
                        "status": "failed",
                        "error_message": "Audio dependencies are not ready. Type your command in the bar above.",
                    },
                    run_executor=False,
                )
                return

            self._set_busy(True, listening=True)
            self.text_lbl.setText("Listening... speak freely now")
            self.result_box.setPlainText("Listening on microphone (stops automatically after you pause)...")

            def worker() -> None:
                try:
                    data = self.start_handler() if self.start_handler else {}
                except Exception as exc:
                    data = {
                        "text": "",
                        "intent": "unknown",
                        "confidence": 0.0,
                        "entities": {},
                        "status": "failed",
                        "error_message": str(exc),
                    }
                self._signals.result_ready.emit(data, False)

            threading.Thread(target=worker, daemon=True).start()

        def submit_text_command(self) -> None:
            if self._is_busy:
                return
            raw = self.cmd_input.text().strip()
            if not raw:
                self.cmd_input.setFocus()
                return
            self.cmd_input.clear()
            self._set_busy(True, listening=False)
            self.text_lbl.setText(raw)
            self.result_box.setPlainText("Understanding & validating command...")

            def worker() -> None:
                try:
                    data = self.text_handler(raw)
                except Exception as exc:
                    data = {
                        "text": raw,
                        "intent": "unknown",
                        "confidence": 0.0,
                        "entities": {},
                        "status": "failed",
                        "error_message": str(exc),
                    }
                self._signals.result_ready.emit(data, False)

            threading.Thread(target=worker, daemon=True).start()

        def cycle_demo(self) -> None:
            if self._is_busy:
                return
            sample = dict(DEMO_SCENARIOS[self._demo_index % len(DEMO_SCENARIOS)])
            sample["entities"] = dict(sample.get("entities") or {})
            self._demo_index += 1
            self.render(sample, run_executor=(sample.get("status") == "pending"))

        def _on_async_result(self, data: dict[str, Any], run_exec: bool) -> None:
            self._set_busy(False)
            self.render(data, run_executor=run_exec)

        # ---- Render / History / Confirmation ----

        def render(self, data: dict[str, Any], run_executor: bool = True, record_history: bool = True) -> dict[str, Any]:
            payload = dict(data or {})
            if run_executor and payload.get("status") == "pending":
                payload = execute(payload)

            self._current_data = payload
            self._update_view(payload)

            if record_history:
                self._append_history(payload)

            if payload.get("status") == "needs_confirmation":
                QTimer.singleShot(80, lambda p=dict(payload): self.ask_confirmation(p))
            return payload

        def _update_view(self, payload: dict[str, Any]) -> None:
            dark = self.theme_name == "dark"
            status = str(payload.get("status") or "ready")
            text = payload.get("text") or "—"
            intent = payload.get("intent") or "unknown"
            conf = payload.get("confidence")
            conf_val = float(conf) if isinstance(conf, (int, float)) and not isinstance(conf, bool) else 0.0
            err = payload.get("error_message")

            self.text_lbl.setText(str(text))
            self.intent_lbl.setText(str(intent))
            pct = int(round(max(0.0, min(1.0, conf_val)) * 100))
            self.conf_lbl.setText(f"{pct}%")
            self.conf_bar.set_value(conf_val)

            pairs, cmd_output = format_entities_summary(payload.get("entities"))
            self._set_entities(pairs)
            self._set_status(status)

            acc = STATUS_ACCENTS.get(status, STATUS_ACCENTS["ready"])[0 if dark else 1]
            normal_fg = "#e2e8f0" if dark else "#1e293b"

            if status == "executed":
                self.result_box.setStyleSheet(
                    f"background: transparent; border: none; color: {normal_fg}; "
                    "font-family: 'DejaVu Sans Mono', Consolas, monospace; font-size: 9.5pt;"
                )
                self.result_box.setPlainText(cmd_output or "Command executed successfully.")
            elif status == "blocked_security":
                self.result_box.setStyleSheet(
                    f"background: transparent; border: none; color: {acc}; "
                    "font-family: 'DejaVu Sans Mono', Consolas, monospace; font-size: 9.5pt; font-weight: 700;"
                )
                self.result_box.setPlainText(f"BLOCKED: {friendly_error(err)}")
            elif status == "needs_confirmation":
                self.result_box.setStyleSheet(
                    f"background: transparent; border: none; color: {acc}; "
                    "font-family: 'DejaVu Sans Mono', Consolas, monospace; font-size: 9.5pt;"
                )
                self.result_box.setPlainText("Awaiting user confirmation...")
            elif status == "cancelled":
                self.result_box.setStyleSheet(
                    f"background: transparent; border: none; color: {acc}; "
                    "font-family: 'DejaVu Sans Mono', Consolas, monospace; font-size: 9.5pt;"
                )
                self.result_box.setPlainText("Cancelled safely by user.")
            elif status == "failed":
                self.result_box.setStyleSheet(
                    f"background: transparent; border: none; color: {acc}; "
                    "font-family: 'DejaVu Sans Mono', Consolas, monospace; font-size: 9.5pt;"
                )
                self.result_box.setPlainText(friendly_error(err))
            else:
                self.result_box.setPlainText(cmd_output or "")

        def _append_history(self, payload: dict[str, Any]) -> None:
            self.history.insert(0, {"timestamp": datetime.now().strftime("%H:%M:%S"), "data": dict(payload)})
            st = payload.get("status")
            self.stats["total"] += 1
            if st == "executed":
                self.stats["executed"] += 1
            elif st == "blocked_security":
                self.stats["blocked"] += 1
            elif st == "failed":
                self.stats["failed"] += 1
            self.history_btn.setText(f"History ({len(self.history)})")

        def clear_history(self) -> None:
            self.history.clear()
            self.stats = {"total": 0, "executed": 0, "blocked": 0, "failed": 0}
            self.history_btn.setText("History (0)")

        def export_history(self) -> None:
            export_path = Path.home() / "voice_assistant_history.json"
            try:
                with open(export_path, "w", encoding="utf-8") as fh:
                    json.dump(self.history, fh, indent=2, ensure_ascii=False)
                self.result_box.setPlainText(f"Exported {len(self.history)} record(s) to:\n{export_path}")
            except OSError as exc:
                self.result_box.setPlainText(f"Export failed: {exc}")

        def ask_confirmation(self, data: dict[str, Any]) -> None:
            dlg = ConfirmDialog(self, data, self.safe_power_mode, dark=(self.theme_name == "dark"))
            if dlg.exec_() == QDialog.Accepted:
                self.on_confirm(data)
            else:
                self.on_cancel(data)

        def on_confirm(self, data: dict[str, Any]) -> dict[str, Any]:
            confirmed_cmd, simulated = build_confirmed_command(data, safe_power_mode=self.safe_power_mode)
            result = confirmed_cmd if simulated else execute(confirmed_cmd)
            return self.render(result, run_executor=False, record_history=True)

        def on_cancel(self, data: dict[str, Any]) -> dict[str, Any]:
            cancelled = {
                **dict(data),
                "status": "cancelled",
                "needs_confirmation": False,
                "error_message": "Cancelled by user",
            }
            return self.render(cancelled, run_executor=False, record_history=True)

    return QApplication, VoiceAssistantWindow, ConfirmDialog


# ---------------------------------------------------------------------------
# Module-level compatibility entry points (safe to import headlessly)
# ---------------------------------------------------------------------------

_qapp_instance: Any = None
_window_instance: Any = None
_pending_start_handler: Callable[[], dict[str, Any]] | None = None
_pending_text_handler: Callable[[str], dict[str, Any]] | None = None
_pending_voice_available: bool | None = None


def set_start_handler(fn: Callable[[], dict[str, Any]] | None, voice_available: bool | None = None) -> None:
    global _pending_start_handler, _pending_voice_available
    _pending_start_handler = fn
    _pending_voice_available = voice_available
    if _window_instance is not None:
        _window_instance.set_start_handler(fn, voice_available=voice_available)


def set_text_handler(fn: Callable[[str], dict[str, Any]]) -> None:
    global _pending_text_handler
    _pending_text_handler = fn
    if _window_instance is not None:
        _window_instance.set_text_handler(fn)


def create_app(
    start_handler: Callable[[], dict[str, Any]] | None = None,
    text_handler: Callable[[str], dict[str, Any]] | None = None,
    voice_available: bool | None = None,
):
    global _qapp_instance, _window_instance
    _configure_qt_platform()
    QApplication, VoiceAssistantWindow, _ = _build_qt_classes()
    _qapp_instance = QApplication.instance() or QApplication(sys.argv)
    _window_instance = VoiceAssistantWindow(
        start_handler=start_handler if start_handler is not None else _pending_start_handler,
        text_handler=text_handler if text_handler is not None else _pending_text_handler,
        voice_available=voice_available if voice_available is not None else _pending_voice_available,
    )
    return _window_instance


def launch(
    start_handler: Callable[[], dict[str, Any]] | None = None,
    text_handler: Callable[[str], dict[str, Any]] | None = None,
    voice_available: bool | None = None,
    demo_first: bool = False,
) -> None:
    win = create_app(
        start_handler=start_handler,
        text_handler=text_handler,
        voice_available=voice_available,
    )
    win.show()
    if demo_first:
        from PyQt5.QtCore import QTimer

        QTimer.singleShot(250, win.cycle_demo)
    _qapp_instance.exec_()


if __name__ == "__main__":
    launch(demo_first=False)
