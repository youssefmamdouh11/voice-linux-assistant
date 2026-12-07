"""
Clean Desktop GUI — Voice-Controlled Linux System (Linux Helwan).

Owners: Execution & GUI Team (Youssef Mamdouh & Zeyad Ibrahim)

Design Goals:
- Simple, intuitive single-column flow matching the team wireframe
  (docs/gui_wireframe.drawio.png):
      Voice Linux Assistant -> Start Listening -> Text -> Intent -> Result
- Real live voice-reactive equalizer visualizer: bars rise and fall directly with
  the user's actual microphone loudness (no fake animation).
- Clean, comfortable Dark Mode and Light Mode toggle.
- Built with PyQt5; headless-import safe for automated pytest runs.
"""
from __future__ import annotations

import collections
from datetime import datetime
import inspect
import json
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
        "Sorry, I did not understand that command. Try 'open firefox', 'check disk space', or 'what time is it'.",
    "Command not recognized or unsupported intent.":
        "Sorry, I did not understand that command. Please try again.",
    "No speech detected":
        "No speech detected. Click Start Listening and speak clearly, or type a command below.",
    "Blocked by OS security":
        "This command was blocked by the OS Security Validator.",
    "Application is not in the allowed app list.":
        "This application is not in the allowed 6-app whitelist (try firefox, gedit, terminal, nautilus, calculator, or vlc).",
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
    "listening": "Listening",
    "transcribing": "Transcribing",
    "pending": "Processing",
    "executed": "Executed",
    "blocked_security": "Blocked",
    "needs_confirmation": "Confirmation",
    "failed": "Failed",
    "cancelled": "Cancelled",
}

THEMES: dict[str, dict[str, str]] = {
    "dark": {
        "bg": "#0f1117",
        "card": "#181b23",
        "border": "#262b36",
        "input_bg": "#12151c",
        "input_border": "#2e3442",
        "text": "#f3f4f6",
        "muted": "#9ca3af",
        "subtle": "#6b7280",
        "accent": "#3b82f6",
        "accent_hover": "#2563eb",
        "stop": "#ef4444",
        "stop_hover": "#dc2626",
        "btn_bg": "#1e222d",
        "btn_hover": "#282d3b",
        "btn_border": "#303645",
        "pill_bg": "#1e293b",
        "pill_fg": "#93c5fd",
        "pill_border": "#334155",
        "bar_track": "#262b36",
        "meter_idle": "#2d3340",
        "meter_mid": "#3b82f6",
        "meter_high": "#22c55e",
        "status_ready": "#60a5fa",
        "status_listening": "#22c55e",
        "status_transcribing": "#a78bfa",
        "status_pending": "#a78bfa",
        "status_executed": "#22c55e",
        "status_blocked_security": "#f59e0b",
        "status_needs_confirmation": "#eab308",
        "status_failed": "#f87171",
        "status_cancelled": "#9ca3af",
    },
    "light": {
        "bg": "#f5f6f8",
        "card": "#ffffff",
        "border": "#e2e5ec",
        "input_bg": "#ffffff",
        "input_border": "#d1d5db",
        "text": "#111827",
        "muted": "#6b7280",
        "subtle": "#9ca3af",
        "accent": "#2563eb",
        "accent_hover": "#1d4ed8",
        "stop": "#dc2626",
        "stop_hover": "#b91c1c",
        "btn_bg": "#ffffff",
        "btn_hover": "#f3f4f6",
        "btn_border": "#d1d5db",
        "pill_bg": "#eff6ff",
        "pill_fg": "#1d4ed8",
        "pill_border": "#bfdbfe",
        "bar_track": "#e5e7eb",
        "meter_idle": "#d1d5db",
        "meter_mid": "#2563eb",
        "meter_high": "#16a34a",
        "status_ready": "#2563eb",
        "status_listening": "#16a34a",
        "status_transcribing": "#7c3aed",
        "status_pending": "#7c3aed",
        "status_executed": "#16a34a",
        "status_blocked_security": "#d97706",
        "status_needs_confirmation": "#ca8a04",
        "status_failed": "#dc2626",
        "status_cancelled": "#6b7280",
    },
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
            "Execution simulated to protect your active session.\n"
            "Turn off 'Safe Power' below to run the real system command."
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


def _invoke_start_handler(
    handler: Callable[..., dict[str, Any]],
    level_callback: Callable[[float], None],
    stage_callback: Callable[[str], None],
    stop_event: threading.Event,
) -> dict[str, Any]:
    """Call start_handler passing live callbacks only when supported by its signature."""
    try:
        sig = inspect.signature(handler)
        params = sig.parameters
        has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
        kwargs: dict[str, Any] = {}
        if has_var_kw or "level_callback" in params:
            kwargs["level_callback"] = level_callback
        if has_var_kw or "stage_callback" in params:
            kwargs["stage_callback"] = stage_callback
        if has_var_kw or "stop_event" in params:
            kwargs["stop_event"] = stop_event
        return handler(**kwargs)
    except (ValueError, TypeError):
        return handler()


# ---------------------------------------------------------------------------
# Clean PyQt5 Desktop Application
# ---------------------------------------------------------------------------

def _configure_qt_platform() -> None:
    if os.environ.get("QT_QPA_PLATFORM"):
        return
    if os.environ.get("WSL_DISTRO_NAME") and os.environ.get("WAYLAND_DISPLAY"):
        os.environ["QT_QPA_PLATFORM"] = "wayland"


def _build_qt_classes():
    from PyQt5.QtCore import QObject, QRectF, Qt, QTimer, pyqtSignal
    from PyQt5.QtGui import QColor, QCursor, QPainter
    from PyQt5.QtWidgets import (
        QApplication,
        QDialog,
        QFrame,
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

    class VoiceLevelWidget(QWidget):
        """
        Real voice-reactive bar visualizer.

        Displays 21 symmetric vertical bars driven strictly by real microphone RMS
        samples rippling outward from the center:
        - Speak louder -> bars rise high
        - Speak softer -> bars rise gently
        - Silent / Idle -> bars settle flat at the baseline (zero fake motion)
        """

        BAR_COUNT = 21  # odd count so center bar is index 10

        def __init__(self, parent: QWidget | None = None) -> None:
            super().__init__(parent)
            self.setFixedHeight(54)
            self._half = (self.BAR_COUNT // 2) + 1  # 11 samples mirrored symmetrically
            self._history: collections.deque[float] = collections.deque([0.0] * self._half, maxlen=self._half)
            self._displayed: list[float] = [0.0] * self.BAR_COUNT
            self._listening = False
            self._theme = THEMES["dark"]

            # Gentle natural bell curve so center peaks tallest and outer edges taper cleanly
            center = self.BAR_COUNT // 2
            self._weights = [
                max(0.28, 1.0 - 0.65 * (abs(i - center) / float(center)) ** 1.4)
                for i in range(self.BAR_COUNT)
            ]

            self._timer = QTimer(self)
            self._timer.timeout.connect(self._smooth_step)
            self._timer.start(28)

        def set_theme(self, theme: dict[str, str]) -> None:
            self._theme = theme
            self.update()

        def set_listening(self, active: bool) -> None:
            self._listening = active
            if not active:
                for _ in range(self._half):
                    self._history.appendleft(0.0)
            self.update()

        def set_level(self, level: float) -> None:
            """Push a real microphone amplitude sample (0.0..1.0) into the center."""
            clamped = max(0.0, min(1.0, float(level)))
            self._history.appendleft(clamped)

        def current_peak(self) -> float:
            return max(self._displayed) if self._displayed else 0.0

        def _smooth_step(self) -> None:
            center = self.BAR_COUNT // 2
            changed = False
            for i in range(self.BAR_COUNT):
                dist = abs(i - center)
                raw = self._history[dist] if self._listening else 0.0
                target = raw * self._weights[i]
                cur = self._displayed[i]
                # Snappy attack when voice gets louder, smooth natural decay when voice softens
                alpha = 0.58 if target > cur else 0.26
                nxt = cur + (target - cur) * alpha
                if nxt < 0.004:
                    nxt = 0.0
                if abs(nxt - cur) > 0.001:
                    changed = True
                self._displayed[i] = nxt
            if changed:
                self.update()

        def paintEvent(self, _event: Any) -> None:
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing, True)
            p.setPen(Qt.NoPen)

            w = float(self.width())
            h = float(self.height())
            bar_w = 5.0
            gap = 7.0
            total_w = self.BAR_COUNT * bar_w + (self.BAR_COUNT - 1) * gap
            start_x = (w - total_w) / 2.0
            min_h = 5.0
            max_h = max(min_h, h - 8.0)
            mid_y = h / 2.0

            idle_col = QColor(self._theme["meter_idle"])
            mid_col = QColor(self._theme["meter_mid"])
            high_col = QColor(self._theme["meter_high"])

            for i, lvl in enumerate(self._displayed):
                x = start_x + i * (bar_w + gap)
                bh = min_h + (max_h - min_h) * lvl
                y = mid_y - (bh / 2.0)

                if not self._listening or lvl <= 0.02:
                    color = idle_col
                elif lvl < 0.65:
                    color = mid_col
                else:
                    # Smoothly blend from blue -> green on loud voice peaks
                    t = min(1.0, (lvl - 0.65) / 0.35)
                    color = QColor(
                        int(mid_col.red() + (high_col.red() - mid_col.red()) * t),
                        int(mid_col.green() + (high_col.green() - mid_col.green()) * t),
                        int(mid_col.blue() + (high_col.blue() - mid_col.blue()) * t),
                    )
                p.setBrush(color)
                p.drawRoundedRect(QRectF(x, y, bar_w, bh), bar_w / 2.0, bar_w / 2.0)

    class ConfidenceBar(QWidget):
        """Simple slim progress bar for AI intent confidence."""

        def __init__(self, parent: QWidget | None = None) -> None:
            super().__init__(parent)
            self.setFixedHeight(6)
            self._value = 0.0
            self._theme = THEMES["dark"]

        def set_value(self, fraction: float) -> None:
            self._value = max(0.0, min(1.0, float(fraction)))
            self.update()

        def set_theme(self, theme: dict[str, str]) -> None:
            self._theme = theme
            self.update()

        def paintEvent(self, _event: Any) -> None:
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing, True)
            p.setPen(Qt.NoPen)
            rect = QRectF(0.0, 0.0, float(self.width()), float(self.height()))
            r = rect.height() / 2.0

            p.setBrush(QColor(self._theme["bar_track"]))
            p.drawRoundedRect(rect, r, r)

            if self._value > 0.01:
                fill_w = max(rect.height(), rect.width() * self._value)
                p.setBrush(QColor(self._theme["accent"]))
                p.drawRoundedRect(QRectF(0.0, 0.0, fill_w, rect.height()), r, r)

    class SimpleSwitch(QWidget):
        """Clean minimal toggle switch for Safe Power Mode."""

        toggled = pyqtSignal(bool)

        def __init__(self, checked: bool = True, parent: QWidget | None = None) -> None:
            super().__init__(parent)
            self.setFixedSize(40, 22)
            self.setCursor(QCursor(Qt.PointingHandCursor))
            self._checked = checked
            self._theme = THEMES["dark"]

        def is_checked(self) -> bool:
            return self._checked

        def set_theme(self, theme: dict[str, str]) -> None:
            self._theme = theme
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
            p.setPen(Qt.NoPen)
            rect = QRectF(0.0, 0.0, float(self.width()), float(self.height()))
            r = rect.height() / 2.0

            p.setBrush(QColor(self._theme["accent"]) if self._checked else QColor(self._theme["bar_track"]))
            p.drawRoundedRect(rect, r, r)

            knob_d = self.height() - 6.0
            kx = (self.width() - knob_d - 3.0) if self._checked else 3.0
            p.setBrush(QColor("#ffffff"))
            p.drawEllipse(QRectF(kx, 3.0, knob_d, knob_d))

    class _Signals(QObject):
        result_ready = pyqtSignal(dict, bool)
        voice_level = pyqtSignal(float)
        voice_stage = pyqtSignal(str)

    class ConfirmDialog(QDialog):
        """Simple confirmation modal for high-risk actions."""

        def __init__(self, parent: QWidget, data: dict[str, Any], safe_power_mode: bool, theme: dict[str, str]) -> None:
            super().__init__(parent)
            self.setWindowTitle("Confirmation Required")
            self.setModal(True)
            self.setFixedWidth(420)
            self.setStyleSheet(
                f"QDialog {{ background: {theme['card']}; color: {theme['text']}; }}"
                f"QLabel {{ color: {theme['text']}; background: transparent; }}"
            )

            vl = QVBoxLayout(self)
            vl.setContentsMargins(22, 20, 22, 20)
            vl.setSpacing(10)

            badge = QLabel("CONFIRMATION REQUIRED")
            badge.setStyleSheet(
                f"color: {theme['status_needs_confirmation']}; font-size: 8.5pt; font-weight: 800; letter-spacing: 0.6px;"
            )
            vl.addWidget(badge)

            cmd = QLabel(f'"{data.get("text") or "-"}"')
            cmd.setWordWrap(True)
            cmd.setStyleSheet("font-size: 13pt; font-weight: 700;")
            vl.addWidget(cmd)

            intent = str(data.get("intent") or "unknown")
            note_txt = (
                "Safe Power Mode is ON — confirming will simulate this safely without powering off your system."
                if (safe_power_mode and intent in POWER_INTENTS)
                else f"Are you sure you want to execute '{intent}'?"
            )
            note = QLabel(note_txt)
            note.setWordWrap(True)
            note.setStyleSheet(f"color: {theme['muted']}; font-size: 9.2pt; padding-bottom: 6px;")
            vl.addWidget(note)

            row = QHBoxLayout()
            row.addStretch()

            cancel_btn = QPushButton("Cancel")
            cancel_btn.setCursor(QCursor(Qt.PointingHandCursor))
            cancel_btn.setStyleSheet(
                f"QPushButton {{ background: {theme['btn_bg']}; color: {theme['text']}; "
                f"border: 1px solid {theme['btn_border']}; border-radius: 8px; padding: 7px 16px; font-weight: 600; }}"
                f"QPushButton:hover {{ background: {theme['btn_hover']}; }}"
            )
            cancel_btn.clicked.connect(self.reject)
            row.addWidget(cancel_btn)

            ok_btn = QPushButton("Confirm")
            ok_btn.setCursor(QCursor(Qt.PointingHandCursor))
            ok_btn.setStyleSheet(
                f"QPushButton {{ background: {theme['accent']}; color: #ffffff; border: none; "
                f"border-radius: 8px; padding: 7px 18px; font-weight: 700; }}"
                f"QPushButton:hover {{ background: {theme['accent_hover']}; }}"
            )
            ok_btn.clicked.connect(self.accept)
            row.addWidget(ok_btn)
            vl.addLayout(row)

    class HistoryDialog(QDialog):
        """Simple command history list dialog."""

        def __init__(self, parent: "VoiceAssistantWindow") -> None:
            super().__init__(parent)
            t = THEMES[parent.theme_name]
            self.setWindowTitle("Command History")
            self.resize(450, 480)
            self.setStyleSheet(
                f"QDialog {{ background: {t['bg']}; color: {t['text']}; }}"
                "QLabel { background: transparent; }"
            )

            vl = QVBoxLayout(self)
            vl.setContentsMargins(18, 16, 18, 16)
            vl.setSpacing(10)

            top = QHBoxLayout()
            hdr = QLabel(f"History ({len(parent.history)})")
            hdr.setStyleSheet(f"color: {t['text']}; font-size: 11.5pt; font-weight: 700;")
            top.addWidget(hdr)
            top.addStretch()

            btn_qss = (
                f"QPushButton {{ background: {t['btn_bg']}; color: {t['text']}; "
                f"border: 1px solid {t['btn_border']}; border-radius: 8px; padding: 5px 12px; font-size: 8.5pt; font-weight: 600; }}"
                f"QPushButton:hover {{ background: {t['btn_hover']}; }}"
            )
            for label, fn in (
                ("Export JSON", lambda: (parent.export_history(), self.accept())),
                ("Clear", lambda: (parent.clear_history(), self.accept())),
            ):
                b = QPushButton(label)
                b.setCursor(QCursor(Qt.PointingHandCursor))
                b.setStyleSheet(btn_qss)
                b.clicked.connect(fn)
                top.addWidget(b)
            vl.addLayout(top)

            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")
            inner = QWidget()
            inner.setStyleSheet("background: transparent;")
            il = QVBoxLayout(inner)
            il.setContentsMargins(0, 0, 2, 0)
            il.setSpacing(8)

            if not parent.history:
                emp = QLabel("No commands yet.")
                emp.setAlignment(Qt.AlignCenter)
                emp.setStyleSheet(f"color: {t['muted']}; padding: 48px 0;")
                il.addWidget(emp)
            else:
                for item in parent.history:
                    d = item["data"]
                    st = str(d.get("status") or "ready")
                    acc = t.get(f"status_{st}", t["status_ready"])
                    row = QFrame()
                    row.setCursor(QCursor(Qt.PointingHandCursor))
                    row.setStyleSheet(
                        f"QFrame {{ background: {t['card']}; border: 1px solid {t['border']}; border-radius: 10px; }}"
                    )
                    rl = QVBoxLayout(row)
                    rl.setContentsMargins(12, 9, 12, 9)
                    rl.setSpacing(3)

                    tr = QHBoxLayout()
                    cl = QLabel(str(d.get("text") or "—"))
                    cl.setStyleSheet(f"color: {t['text']}; font-weight: 600; font-size: 9.5pt; border: none;")
                    ts = QLabel(item["timestamp"])
                    ts.setStyleSheet(f"color: {t['muted']}; font-size: 8pt; border: none;")
                    tr.addWidget(cl, 1)
                    tr.addWidget(ts)
                    rl.addLayout(tr)

                    br = QHBoxLayout()
                    ilbl = QLabel(str(d.get("intent") or "unknown"))
                    ilbl.setStyleSheet(
                        f"color: {t['muted']}; font-family: 'DejaVu Sans Mono', Consolas, monospace; font-size: 8.2pt; border: none;"
                    )
                    slbl = QLabel(STATUS_LABELS.get(st, st))
                    slbl.setStyleSheet(f"color: {acc}; font-weight: 700; font-size: 8pt; border: none;")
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
        """Simple, intuitive Dark/Light GUI with live voice-level visualizer."""

        def __init__(
            self,
            start_handler: Callable[..., dict[str, Any]] | None = None,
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
            self._is_listening = False
            self._stop_event: threading.Event | None = None
            self._current_data: dict[str, Any] | None = None

            self._signals = _Signals()
            self._signals.result_ready.connect(self._on_async_result)
            self._signals.voice_level.connect(self._on_voice_level)
            self._signals.voice_stage.connect(self._on_voice_stage)

            self.setWindowTitle("Voice Linux Assistant")
            self.resize(540, 740)
            self.setMinimumSize(460, 620)

            self._build_ui()
            self._apply_theme()

        def _build_ui(self) -> None:
            self.root = QWidget()
            self.setCentralWidget(self.root)

            layout = QVBoxLayout(self.root)
            layout.setContentsMargins(24, 20, 24, 18)
            layout.setSpacing(12)

            # ---- Header: Title + Status Pill + Clear Dark/Light Switch ----
            hdr = QHBoxLayout()
            hdr.setSpacing(10)

            title_box = QVBoxLayout()
            title_box.setSpacing(3)
            self.title_lbl = QLabel("Voice Linux Assistant")
            title_box.addWidget(self.title_lbl)

            status_row = QHBoxLayout()
            status_row.setSpacing(6)
            self.status_pill = QLabel("● Ready")
            self.status_pill.setFixedHeight(22)
            self.status_pill.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            status_row.addWidget(self.status_pill)
            status_row.addStretch()
            title_box.addLayout(status_row)
            hdr.addLayout(title_box, 1)

            self.theme_btn = QPushButton("Light Mode")
            self.theme_btn.setFixedHeight(34)
            self.theme_btn.setCursor(QCursor(Qt.PointingHandCursor))
            self.theme_btn.clicked.connect(self.toggle_theme)
            hdr.addWidget(self.theme_btn, 0, Qt.AlignVCenter)

            layout.addLayout(hdr)

            # ---- 1. Voice Control Card (Start Button + Real Voice-Reactive Visualizer) ----
            self.voice_card = QFrame()
            self.voice_card.setObjectName("card")
            vc = QVBoxLayout(self.voice_card)
            vc.setContentsMargins(16, 16, 16, 14)
            vc.setSpacing(10)

            self.start_btn = QPushButton("Start Listening")
            self.start_btn.setFixedHeight(46)
            self.start_btn.setCursor(QCursor(Qt.PointingHandCursor))
            self.start_btn.clicked.connect(self._on_start_or_stop_clicked)
            vc.addWidget(self.start_btn)

            self.voice_meter = VoiceLevelWidget()
            vc.addWidget(self.voice_meter)

            self.mic_hint_lbl = QLabel("Click Start Listening and speak a command")
            self.mic_hint_lbl.setAlignment(Qt.AlignCenter)
            vc.addWidget(self.mic_hint_lbl)

            layout.addWidget(self.voice_card)

            # ---- Simple Type-a-Command Row ----
            input_row = QHBoxLayout()
            input_row.setSpacing(8)

            self.cmd_input = QLineEdit()
            self.cmd_input.setFixedHeight(40)
            self.cmd_input.setPlaceholderText("Or type a command (e.g. open firefox, check disk space)...")
            self.cmd_input.returnPressed.connect(self.submit_text_command)
            input_row.addWidget(self.cmd_input, 1)

            self.run_btn = QPushButton("Run")
            self.run_btn.setFixedSize(72, 40)
            self.run_btn.setCursor(QCursor(Qt.PointingHandCursor))
            self.run_btn.clicked.connect(self.submit_text_command)
            input_row.addWidget(self.run_btn)

            layout.addLayout(input_row)

            # ---- 2. TEXT CARD ----
            self.text_card = QFrame()
            self.text_card.setObjectName("card")
            tl = QVBoxLayout(self.text_card)
            tl.setContentsMargins(16, 12, 16, 13)
            tl.setSpacing(4)
            self.text_cap = QLabel("TEXT")
            tl.addWidget(self.text_cap)
            self.text_lbl = QLabel("Waiting for a voice or text command...")
            self.text_lbl.setWordWrap(True)
            tl.addWidget(self.text_lbl)
            layout.addWidget(self.text_card)

            # ---- 3. INTENT CARD ----
            self.intent_card = QFrame()
            self.intent_card.setObjectName("card")
            il = QVBoxLayout(self.intent_card)
            il.setContentsMargins(16, 12, 16, 13)
            il.setSpacing(8)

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

            self.conf_bar = ConfidenceBar()
            il.addWidget(self.conf_bar)
            layout.addWidget(self.intent_card)

            # ---- 4. RESULT CARD ----
            self.result_card = QFrame()
            self.result_card.setObjectName("card")
            rl = QVBoxLayout(self.result_card)
            rl.setContentsMargins(16, 12, 16, 13)
            rl.setSpacing(6)

            rhdr = QHBoxLayout()
            self.result_cap = QLabel("RESULT")
            self.result_status_lbl = QLabel("READY")
            rhdr.addWidget(self.result_cap)
            rhdr.addStretch()
            rhdr.addWidget(self.result_status_lbl)
            rl.addLayout(rhdr)

            self.result_box = QPlainTextEdit()
            self.result_box.setReadOnly(True)
            self.result_box.setPlaceholderText("Command output will appear here...")
            rl.addWidget(self.result_box, 1)
            layout.addWidget(self.result_card, 1)

            # ---- Clean Footer Row ----
            footer = QHBoxLayout()
            footer.setSpacing(8)

            self.history_btn = QPushButton("History (0)")
            self.history_btn.setFixedHeight(32)
            self.history_btn.setCursor(QCursor(Qt.PointingHandCursor))
            self.history_btn.clicked.connect(self._open_history)
            footer.addWidget(self.history_btn)

            self.demo_btn = QPushButton("Demo")
            self.demo_btn.setFixedHeight(32)
            self.demo_btn.setCursor(QCursor(Qt.PointingHandCursor))
            self.demo_btn.clicked.connect(self.cycle_demo)
            footer.addWidget(self.demo_btn)

            footer.addStretch()

            self.safe_lbl = QLabel("Safe Power")
            footer.addWidget(self.safe_lbl)
            self.safe_toggle = SimpleSwitch(checked=True)
            self.safe_toggle.toggled.connect(self._on_safe_toggled)
            footer.addWidget(self.safe_toggle)

            layout.addLayout(footer)

        def _theme(self) -> dict[str, str]:
            return THEMES[self.theme_name]

        def _apply_theme(self) -> None:
            t = self._theme()
            dark = self.theme_name == "dark"

            self.root.setStyleSheet(
                f"QWidget {{ background: {t['bg']}; color: {t['text']}; font-family: 'Ubuntu', 'Segoe UI', sans-serif; }}"
                "QLabel { background: transparent; border: none; }"
                f"QFrame#card {{ background: {t['card']}; border: 1px solid {t['border']}; border-radius: 14px; }}"
            )

            self.title_lbl.setStyleSheet(
                f"color: {t['text']}; font-size: 15pt; font-weight: 700; letter-spacing: -0.2px;"
            )
            for cap in (self.text_cap, self.intent_cap, self.result_cap):
                cap.setStyleSheet(
                    f"color: {t['muted']}; font-size: 8pt; font-weight: 700; letter-spacing: 0.9px;"
                )
            self.conf_lbl.setStyleSheet(f"color: {t['muted']}; font-size: 8.5pt; font-weight: 700;")
            self.text_lbl.setStyleSheet(f"color: {t['text']}; font-size: 11.5pt; font-weight: 600;")
            self.intent_lbl.setStyleSheet(
                f"color: {t['text']}; font-family: 'DejaVu Sans Mono', Consolas, monospace; font-size: 11pt; font-weight: 700;"
            )
            self.mic_hint_lbl.setStyleSheet(f"color: {t['muted']}; font-size: 8.5pt;")
            self.safe_lbl.setStyleSheet(f"color: {t['muted']}; font-size: 8.5pt; font-weight: 600;")

            self.theme_btn.setText("☀  Light" if dark else "☾  Dark")
            btn_qss = (
                f"QPushButton {{ background: {t['btn_bg']}; color: {t['text']}; "
                f"border: 1px solid {t['btn_border']}; border-radius: 9px; padding: 0 13px; font-size: 8.8pt; font-weight: 600; }}"
                f"QPushButton:hover {{ background: {t['btn_hover']}; }}"
                f"QPushButton:disabled {{ color: {t['subtle']}; }}"
            )
            self.theme_btn.setStyleSheet(btn_qss)
            self.history_btn.setStyleSheet(btn_qss)
            self.demo_btn.setStyleSheet(btn_qss)

            self.cmd_input.setStyleSheet(
                f"QLineEdit {{ background: {t['input_bg']}; color: {t['text']}; "
                f"border: 1px solid {t['input_border']}; border-radius: 10px; padding: 0 13px; font-size: 9.5pt; }}"
                f"QLineEdit:focus {{ border: 1.5px solid {t['accent']}; }}"
            )
            self.run_btn.setStyleSheet(
                f"QPushButton {{ background: {t['accent']}; color: #ffffff; border: none; "
                f"border-radius: 10px; font-size: 9.5pt; font-weight: 700; }}"
                f"QPushButton:hover {{ background: {t['accent_hover']}; }}"
                f"QPushButton:disabled {{ background: {t['bar_track']}; color: {t['muted']}; }}"
            )

            self._style_start_button()
            self.voice_meter.set_theme(t)
            self.conf_bar.set_theme(t)
            self.safe_toggle.set_theme(t)

            if self._current_data is not None:
                self._update_view(self._current_data)
            else:
                self._set_status("listening" if self._is_listening else "ready")
                self.result_box.setStyleSheet(
                    f"background: transparent; border: none; color: {t['muted']}; "
                    "font-family: 'DejaVu Sans Mono', Consolas, monospace; font-size: 9.5pt;"
                )

        def _style_start_button(self) -> None:
            t = self._theme()
            if self._is_listening:
                bg, hov = t["stop"], t["stop_hover"]
            else:
                bg, hov = t["accent"], t["accent_hover"]
            self.start_btn.setStyleSheet(
                f"QPushButton {{ background: {bg}; color: #ffffff; border: none; "
                f"border-radius: 11px; font-size: 10.8pt; font-weight: 700; }}"
                f"QPushButton:hover {{ background: {hov}; }}"
                f"QPushButton:disabled {{ background: {t['bar_track']}; color: {t['muted']}; }}"
            )

        def toggle_theme(self) -> None:
            self.theme_name = "light" if self.theme_name == "dark" else "dark"
            self._apply_theme()

        def _on_safe_toggled(self, checked: bool) -> None:
            self.safe_power_mode = checked

        def _open_history(self) -> None:
            HistoryDialog(self).exec_()

        def _set_status(self, state: str) -> None:
            t = self._theme()
            key = state if state in STATUS_LABELS else "ready"
            acc = t.get(f"status_{key}", t["status_ready"])
            label = STATUS_LABELS.get(key, key.title())

            self.status_pill.setText(f"●  {label}")
            self.status_pill.setStyleSheet(
                f"background: transparent; color: {acc}; border: none; font-size: 8.8pt; font-weight: 700;"
            )
            self.result_status_lbl.setText(label.upper())
            self.result_status_lbl.setStyleSheet(
                f"color: {acc}; font-size: 8pt; font-weight: 800; letter-spacing: 0.7px;"
            )

        def _set_entities(self, pairs: list[tuple[str, str]]) -> None:
            while self.entities_row.count():
                item = self.entities_row.takeAt(0)
                w = item.widget()
                if w is not None:
                    w.setParent(None)
                    w.deleteLater()
            t = self._theme()
            pill_qss = (
                f"background: {t['pill_bg']}; color: {t['pill_fg']}; border: 1px solid {t['pill_border']}; "
                "border-radius: 8px; padding: 2px 9px; font-family: 'DejaVu Sans Mono', Consolas, monospace; "
                "font-size: 8.3pt; font-weight: 600;"
            )
            for k, v in pairs:
                tag = QLabel(f"{k}: {v}")
                tag.setStyleSheet(pill_qss)
                self.entities_row.addWidget(tag)

        def _set_busy(self, busy: bool, listening: bool = False) -> None:
            self._is_busy = busy
            self._is_listening = busy and listening
            self.run_btn.setEnabled(not busy)
            self.demo_btn.setEnabled(not busy)
            self.cmd_input.setEnabled(not busy)

            if self._is_listening:
                # Keep Start/Stop button enabled while listening so user can stop anytime
                self.start_btn.setEnabled(True)
                self.start_btn.setText("Stop Listening")
                self.voice_meter.set_listening(True)
                self.mic_hint_lbl.setText("Listening — speak now (stops automatically when you pause)")
                self._set_status("listening")
            elif busy:
                self.start_btn.setEnabled(False)
                self.start_btn.setText("Processing...")
                self.voice_meter.set_listening(False)
                self.mic_hint_lbl.setText("Processing command...")
                self._set_status("pending")
            else:
                self.start_btn.setEnabled(True)
                self.start_btn.setText("Start Listening")
                self.voice_meter.set_listening(False)
                self.mic_hint_lbl.setText("Click Start Listening and speak a command")
            self._style_start_button()

        def _on_voice_level(self, level: float) -> None:
            if self._is_listening:
                self.voice_meter.set_level(level)

        def _on_voice_stage(self, stage: str) -> None:
            if not self._is_busy:
                return
            if stage == "listening":
                self._is_listening = True
                self.voice_meter.set_listening(True)
                self.start_btn.setEnabled(True)
                self.start_btn.setText("Stop Listening")
                self.mic_hint_lbl.setText("Listening — speak now (stops automatically when you pause)")
                self._set_status("listening")
                self._style_start_button()
            elif stage == "transcribing":
                self._is_listening = False
                self.voice_meter.set_listening(False)
                self.start_btn.setEnabled(False)
                self.start_btn.setText("Transcribing...")
                self.mic_hint_lbl.setText("Transcribing your speech locally with Whisper...")
                self.result_box.setPlainText("Transcribing audio offline...")
                self._set_status("transcribing")
                self._style_start_button()
            elif stage == "processing":
                self._is_listening = False
                self.voice_meter.set_listening(False)
                self.start_btn.setEnabled(False)
                self.start_btn.setText("Running...")
                self.mic_hint_lbl.setText("Validating and executing command...")
                self._set_status("pending")
                self._style_start_button()

        # ---- Handlers ----

        def set_start_handler(self, fn: Callable[..., dict[str, Any]] | None, voice_available: bool | None = None) -> None:
            self.start_handler = fn
            if voice_available is not None:
                self.voice_available = voice_available

        def set_text_handler(self, fn: Callable[[str], dict[str, Any]]) -> None:
            self.text_handler = fn

        def _on_start_or_stop_clicked(self) -> None:
            if self._is_listening and self._stop_event is not None:
                self._stop_event.set()
                self.start_btn.setEnabled(False)
                self.start_btn.setText("Finishing...")
                return
            self.start_listening()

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
                        "error_message": "Audio dependencies are not ready. Type your command below.",
                    },
                    run_executor=False,
                )
                return

            stop_ev = threading.Event()
            self._stop_event = stop_ev
            self._set_busy(True, listening=True)
            self.text_lbl.setText("Listening...")
            self.result_box.setPlainText("Speak your command clearly into the microphone...")

            handler = self.start_handler

            def worker() -> None:
                try:
                    data = _invoke_start_handler(
                        handler,
                        level_callback=lambda lvl: self._signals.voice_level.emit(float(lvl)),
                        stage_callback=lambda st: self._signals.voice_stage.emit(str(st)),
                        stop_event=stop_ev,
                    )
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
            self.result_box.setPlainText("Running command...")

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
            self._stop_event = None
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
            t = self._theme()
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

            acc = t.get(f"status_{status}", t["status_ready"])
            mono = "font-family: 'DejaVu Sans Mono', Consolas, monospace; font-size: 9.5pt;"

            if status == "executed":
                self.result_box.setStyleSheet(f"background: transparent; border: none; color: {t['text']}; {mono}")
                self.result_box.setPlainText(cmd_output or "Command executed successfully.")
            elif status == "blocked_security":
                self.result_box.setStyleSheet(
                    f"background: transparent; border: none; color: {acc}; {mono} font-weight: 700;"
                )
                self.result_box.setPlainText(f"BLOCKED: {friendly_error(err)}")
            elif status == "needs_confirmation":
                self.result_box.setStyleSheet(f"background: transparent; border: none; color: {acc}; {mono}")
                self.result_box.setPlainText("Awaiting user confirmation...")
            elif status == "cancelled":
                self.result_box.setStyleSheet(f"background: transparent; border: none; color: {acc}; {mono}")
                self.result_box.setPlainText("Cancelled safely by user.")
            elif status == "failed":
                self.result_box.setStyleSheet(f"background: transparent; border: none; color: {acc}; {mono}")
                self.result_box.setPlainText(friendly_error(err))
            else:
                self.result_box.setStyleSheet(f"background: transparent; border: none; color: {t['muted']}; {mono}")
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
            dlg = ConfirmDialog(self, data, self.safe_power_mode, theme=self._theme())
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
_pending_start_handler: Callable[..., dict[str, Any]] | None = None
_pending_text_handler: Callable[[str], dict[str, Any]] | None = None
_pending_voice_available: bool | None = None


def set_start_handler(fn: Callable[..., dict[str, Any]] | None, voice_available: bool | None = None) -> None:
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
    start_handler: Callable[..., dict[str, Any]] | None = None,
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
    start_handler: Callable[..., dict[str, Any]] | None = None,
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
