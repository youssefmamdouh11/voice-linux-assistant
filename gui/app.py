"""
Clean Minimalist Desktop GUI — Voice-Controlled Linux System (Linux Helwan).

Owners: Execution & GUI Team (Youssef Mamdouh & Zeyad Ibrahim)

Follows the exact team-agreed wireframe layout (docs/gui_wireframe.drawio.png):
    Voice Linux Assistant
      -> Start (Push-to-Talk Listening button + optional typed command input)
      -> Text  (Recognized speech)
      -> Intent (Classified intent, confidence & extracted entities)
      -> Result (Execution output / security verdict)

Built with PyQt5 (approved in the project specification: "Tkinter or PyQt5") in a
calm, modern matte Dark / Light style with a History drawer and high-risk
Confirmation dialog. Headless-import safe for automated pytest runs.
"""
from __future__ import annotations

from datetime import datetime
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
        "Sorry, I did not understand that command. Please try again.",
    "Command not recognized or unsupported intent.":
        "Sorry, I did not understand that command. Please try again.",
    "No speech detected":
        "No speech detected. Click Start and speak clearly, or type a command below.",
    "Blocked by OS security":
        "This command was blocked by OS security.",
    "Application is not in the allowed app list.":
        "This application is not in the allowed app list.",
    "Application not found":
        "The application could not be found on this system.",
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
    "needs_confirmation": "Confirmation Required",
    "failed": "Failed",
    "cancelled": "Cancelled",
}


# ---------------------------------------------------------------------------
# Pure helper functions (independently unit-testable without a display)
# ---------------------------------------------------------------------------

def friendly_error(message: str | None) -> str:
    """Translate raw technical error messages into clean user-facing text."""
    if not message:
        return "An unknown error occurred."
    return FRIENDLY_ERRORS.get(message, str(message))


def derive_security_decision(data: dict[str, Any]) -> tuple[str, str, str]:
    """Return ``(badge_label, detail_text, status_key)`` describing the security verdict."""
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
    """Separate command ``output`` from displayable parameter entities."""
    if not isinstance(entities, dict):
        return [], None
    clean = dict(entities)
    output = clean.pop("output", None)
    pairs = [(str(k), str(v)) for k, v in clean.items() if v is not None and str(v) != ""]
    return pairs, (str(output) if output is not None else None)


def build_confirmed_command(data: dict[str, Any], safe_power_mode: bool = True) -> tuple[dict[str, Any], bool]:
    """Prepare a confirmed command dictionary for execution."""
    confirmed_cmd = dict(data)
    confirmed_cmd["confirmed"] = True
    confirmed_cmd["status"] = "pending"
    intent = str(confirmed_cmd.get("intent") or "").strip().lower()

    if safe_power_mode and intent in POWER_INTENTS:
        entities = dict(confirmed_cmd.get("entities") or {})
        entities["output"] = (
            f"[Safe Power Mode] Confirmed '{intent}' safely.\n"
            "Simulated to protect your active session (toggle Safe Power off to run real power command)."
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
    """Optionally speak short feedback offline via spd-say / espeak-ng / espeak."""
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
    """Use the full AI -> Security -> Executor pipeline when available."""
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
# Minimal Wireframe-Faithful PyQt5 UI
# ---------------------------------------------------------------------------

def _configure_qt_platform() -> None:
    """Auto-select Wayland on WSLg when QT_QPA_PLATFORM is not explicitly set."""
    if os.environ.get("QT_QPA_PLATFORM"):
        return
    if os.environ.get("WSL_DISTRO_NAME") and os.environ.get("WAYLAND_DISPLAY"):
        os.environ["QT_QPA_PLATFORM"] = "wayland"


def _build_qt_classes():
    from PyQt5.QtCore import QObject, Qt, QTimer, pyqtSignal
    from PyQt5.QtGui import QCursor
    from PyQt5.QtWidgets import (
        QApplication,
        QDialog,
        QFrame,
        QHBoxLayout,
        QLabel,
        QLineEdit,
        QMainWindow,
        QPlainTextEdit,
        QProgressBar,
        QPushButton,
        QScrollArea,
        QSizePolicy,
        QVBoxLayout,
        QWidget,
    )

    STATUS_COLORS: dict[str, tuple[str, str]] = {
        # status_key -> (accent_hex, soft_bg_rgba)
        "ready": ("#8b949e", "rgba(139, 148, 158, 0.14)"),
        "listening": ("#38bdf8", "rgba(56, 189, 248, 0.16)"),
        "pending": ("#60a5fa", "rgba(96, 165, 250, 0.16)"),
        "executed": ("#3fb950", "rgba(63, 185, 80, 0.16)"),
        "blocked_security": ("#f0883e", "rgba(240, 136, 62, 0.16)"),
        "needs_confirmation": ("#e3b341", "rgba(227, 179, 65, 0.16)"),
        "failed": ("#f85149", "rgba(248, 81, 73, 0.16)"),
        "cancelled": ("#8b949e", "rgba(139, 148, 158, 0.14)"),
    }

    DARK_QSS = """
    QMainWindow, QWidget#Root {
        background-color: #0d1117;
        color: #f0f6fc;
        font-family: "DejaVu Sans", "Segoe UI", sans-serif;
    }
    QLabel {
        background: transparent;
    }
    QLabel#Title {
        color: #f0f6fc;
        font-size: 16pt;
        font-weight: 700;
        letter-spacing: -0.2px;
    }
    QLabel#Sub {
        color: #8b949e;
        font-size: 8.5pt;
    }
    QFrame#Card {
        background-color: #161b22;
        border: 1px solid #30363d;
        border-radius: 14px;
    }
    QLabel#CardTitle {
        color: #8b949e;
        font-size: 8pt;
        font-weight: 700;
        letter-spacing: 0.9px;
    }
    QLabel#TextValue {
        color: #f0f6fc;
        font-size: 11.5pt;
        font-weight: 600;
    }
    QLabel#IntentValue {
        color: #f0f6fc;
        font-family: "DejaVu Sans Mono", "Consolas", monospace;
        font-size: 11pt;
        font-weight: 700;
    }
    QLabel#EntityTag {
        background-color: #21262d;
        color: #79c0ff;
        border: 1px solid #30363d;
        border-radius: 8px;
        padding: 2px 8px;
        font-family: "DejaVu Sans Mono", "Consolas", monospace;
        font-size: 8.5pt;
    }
    QPushButton#StartBtn {
        background-color: #2563eb;
        color: #ffffff;
        border: none;
        border-radius: 22px;
        min-height: 44px;
        max-height: 44px;
        font-size: 10.5pt;
        font-weight: 700;
    }
    QPushButton#StartBtn:hover {
        background-color: #3b82f6;
    }
    QPushButton#StartBtn:disabled {
        background-color: #1f6feb;
        color: #dbeafe;
    }
    QLineEdit#CmdInput {
        background-color: #161b22;
        color: #f0f6fc;
        border: 1px solid #30363d;
        border-radius: 17px;
        padding: 0 14px;
        min-height: 34px;
        max-height: 34px;
        font-size: 9.5pt;
    }
    QLineEdit#CmdInput:focus {
        border: 1px solid #58a6ff;
    }
    QPushButton#RunBtn {
        background-color: #21262d;
        color: #f0f6fc;
        border: 1px solid #30363d;
        border-radius: 17px;
        padding: 0 16px;
        min-height: 34px;
        max-height: 34px;
        font-size: 9pt;
        font-weight: 600;
    }
    QPushButton#RunBtn:hover {
        background-color: #30363d;
        border-color: #58a6ff;
    }
    QPushButton#FooterBtn {
        background: transparent;
        color: #8b949e;
        border: 1px solid #21262d;
        border-radius: 12px;
        padding: 4px 10px;
        font-size: 8.2pt;
        font-weight: 600;
    }
    QPushButton#FooterBtn:hover {
        color: #f0f6fc;
        border-color: #30363d;
        background-color: #161b22;
    }
    QProgressBar#ConfBar {
        background-color: #21262d;
        border: none;
        border-radius: 2px;
        min-height: 4px;
        max-height: 4px;
    }
    QProgressBar#ConfBar::chunk {
        background-color: #3b82f6;
        border-radius: 2px;
    }
    QPlainTextEdit#ResultBox {
        background: transparent;
        color: #e6edf3;
        border: none;
        font-family: "DejaVu Sans Mono", "Consolas", monospace;
        font-size: 9.5pt;
    }
    """

    LIGHT_QSS = """
    QMainWindow, QWidget#Root {
        background-color: #f6f8fa;
        color: #1f2328;
        font-family: "DejaVu Sans", "Segoe UI", sans-serif;
    }
    QLabel {
        background: transparent;
    }
    QLabel#Title {
        color: #1f2328;
        font-size: 16pt;
        font-weight: 700;
    }
    QLabel#Sub {
        color: #656d76;
        font-size: 8.5pt;
    }
    QFrame#Card {
        background-color: #ffffff;
        border: 1px solid #d0d7de;
        border-radius: 14px;
    }
    QLabel#CardTitle {
        color: #656d76;
        font-size: 8pt;
        font-weight: 700;
        letter-spacing: 0.9px;
    }
    QLabel#TextValue {
        color: #1f2328;
        font-size: 11.5pt;
        font-weight: 600;
    }
    QLabel#IntentValue {
        color: #1f2328;
        font-family: "DejaVu Sans Mono", "Consolas", monospace;
        font-size: 11pt;
        font-weight: 700;
    }
    QLabel#EntityTag {
        background-color: #ddf4ff;
        color: #0969da;
        border: 1px solid #b6e3ff;
        border-radius: 8px;
        padding: 2px 8px;
        font-family: "DejaVu Sans Mono", "Consolas", monospace;
        font-size: 8.5pt;
    }
    QPushButton#StartBtn {
        background-color: #2563eb;
        color: #ffffff;
        border: none;
        border-radius: 22px;
        min-height: 44px;
        max-height: 44px;
        font-size: 10.5pt;
        font-weight: 700;
    }
    QPushButton#StartBtn:hover {
        background-color: #1d4ed8;
    }
    QLineEdit#CmdInput {
        background-color: #ffffff;
        color: #1f2328;
        border: 1px solid #d0d7de;
        border-radius: 17px;
        padding: 0 14px;
        min-height: 34px;
        max-height: 34px;
        font-size: 9.5pt;
    }
    QLineEdit#CmdInput:focus {
        border: 1px solid #2563eb;
    }
    QPushButton#RunBtn {
        background-color: #ffffff;
        color: #1f2328;
        border: 1px solid #d0d7de;
        border-radius: 17px;
        padding: 0 16px;
        min-height: 34px;
        max-height: 34px;
        font-size: 9pt;
        font-weight: 600;
    }
    QPushButton#RunBtn:hover {
        background-color: #eaeef2;
        border-color: #2563eb;
    }
    QPushButton#FooterBtn {
        background: transparent;
        color: #656d76;
        border: 1px solid #d8dee4;
        border-radius: 12px;
        padding: 4px 10px;
        font-size: 8.2pt;
        font-weight: 600;
    }
    QPushButton#FooterBtn:hover {
        color: #1f2328;
        background-color: #eaeef2;
    }
    QProgressBar#ConfBar {
        background-color: #eaeef2;
        border: none;
        border-radius: 2px;
        min-height: 4px;
        max-height: 4px;
    }
    QProgressBar#ConfBar::chunk {
        background-color: #2563eb;
        border-radius: 2px;
    }
    QPlainTextEdit#ResultBox {
        background: transparent;
        color: #1f2328;
        border: none;
        font-family: "DejaVu Sans Mono", "Consolas", monospace;
        font-size: 9.5pt;
    }
    """

    class _Signals(QObject):
        result_ready = pyqtSignal(dict, bool)

    class ConfirmDialog(QDialog):
        """Minimal, clear confirmation modal for high-risk commands."""

        def __init__(self, parent: QWidget, data: dict[str, Any], safe_power_mode: bool, dark: bool = True) -> None:
            super().__init__(parent)
            self.setWindowTitle("Confirmation Required")
            self.setModal(True)
            self.setFixedWidth(420)

            bg = "#161b22" if dark else "#ffffff"
            fg = "#f0f6fc" if dark else "#1f2328"
            sub = "#8b949e" if dark else "#656d76"
            border = "#e3b341"
            self.setStyleSheet(
                f"QDialog {{ background-color: {bg}; border: 1.5px solid {border}; border-radius: 14px; }}"
                f"QLabel {{ color: {fg}; background: transparent; }}"
            )

            layout = QVBoxLayout(self)
            layout.setContentsMargins(22, 18, 22, 20)
            layout.setSpacing(10)

            title = QLabel("Confirmation Required")
            title.setStyleSheet("color: #e3b341; font-size: 10pt; font-weight: 700;")
            layout.addWidget(title)

            cmd = QLabel(f'"{data.get("text") or "-"}"')
            cmd.setWordWrap(True)
            cmd.setStyleSheet("font-size: 13pt; font-weight: 700;")
            layout.addWidget(cmd)

            intent = str(data.get("intent") or "unknown")
            note_txt = (
                "Safe Power Mode is ON — confirming verifies this command safely without powering off."
                if (safe_power_mode and intent in POWER_INTENTS)
                else f"Are you sure you want to execute '{intent}'?"
            )
            note = QLabel(note_txt)
            note.setWordWrap(True)
            note.setStyleSheet(f"color: {sub}; font-size: 9pt; padding-bottom: 6px;")
            layout.addWidget(note)

            row = QHBoxLayout()
            row.addStretch()

            cancel_btn = QPushButton("Cancel")
            cancel_btn.setCursor(QCursor(Qt.PointingHandCursor))
            cancel_btn.setStyleSheet(
                "QPushButton { background: transparent; color: #f85149; border: 1px solid #f85149; "
                "border-radius: 16px; padding: 7px 18px; font-weight: 600; }"
                "QPushButton:hover { background: #f85149; color: #ffffff; }"
            )
            cancel_btn.clicked.connect(self.reject)
            row.addWidget(cancel_btn)

            ok_btn = QPushButton("Confirm")
            ok_btn.setCursor(QCursor(Qt.PointingHandCursor))
            ok_btn.setStyleSheet(
                "QPushButton { background: #238636; color: #ffffff; border: none; "
                "border-radius: 16px; padding: 7px 20px; font-weight: 700; }"
                "QPushButton:hover { background: #2ea043; }"
            )
            ok_btn.clicked.connect(self.accept)
            row.addWidget(ok_btn)

            layout.addLayout(row)

    class HistoryDialog(QDialog):
        """Clean pop-up command history viewer (keeps main screen uncluttered)."""

        def __init__(self, parent: "VoiceAssistantWindow") -> None:
            super().__init__(parent)
            self._parent = parent
            self.setWindowTitle("Command History")
            self.resize(460, 480)
            dark = parent.theme_name == "dark"
            bg = "#0d1117" if dark else "#f6f8fa"
            card = "#161b22" if dark else "#ffffff"
            fg = "#f0f6fc" if dark else "#1f2328"
            sub = "#8b949e" if dark else "#656d76"
            bdr = "#30363d" if dark else "#d0d7de"
            self.setStyleSheet(f"QDialog {{ background-color: {bg}; color: {fg}; }} QLabel {{ background: transparent; }}")

            vl = QVBoxLayout(self)
            vl.setContentsMargins(18, 16, 18, 16)
            vl.setSpacing(10)

            top = QHBoxLayout()
            hdr = QLabel(f"Command History ({len(parent.history)})")
            hdr.setStyleSheet(f"color: {fg}; font-size: 11.5pt; font-weight: 700;")
            top.addWidget(hdr)
            top.addStretch()

            exp = QPushButton("Export JSON")
            exp.setCursor(QCursor(Qt.PointingHandCursor))
            exp.setStyleSheet(f"background:{card}; color:{fg}; border:1px solid {bdr}; border-radius:12px; padding:5px 12px; font-size:8.5pt;")
            exp.clicked.connect(lambda: (parent.export_history(), self.accept()))
            top.addWidget(exp)

            clr = QPushButton("Clear")
            clr.setCursor(QCursor(Qt.PointingHandCursor))
            clr.setStyleSheet(f"background:{card}; color:{fg}; border:1px solid {bdr}; border-radius:12px; padding:5px 12px; font-size:8.5pt;")
            clr.clicked.connect(lambda: (parent.clear_history(), self.accept()))
            top.addWidget(clr)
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
                emp = QLabel("No commands yet.")
                emp.setAlignment(Qt.AlignCenter)
                emp.setStyleSheet(f"color: {sub}; padding: 40px 0;")
                il.addWidget(emp)
            else:
                for item in parent.history:
                    d = item["data"]
                    st = str(d.get("status") or "ready")
                    col, _ = STATUS_COLORS.get(st, STATUS_COLORS["ready"])
                    row = QFrame()
                    row.setCursor(QCursor(Qt.PointingHandCursor))
                    row.setStyleSheet(f"QFrame {{ background: {card}; border: 1px solid {bdr}; border-radius: 10px; }}")
                    rl = QVBoxLayout(row)
                    rl.setContentsMargins(12, 8, 12, 8)
                    rl.setSpacing(2)

                    trow = QHBoxLayout()
                    cl = QLabel(str(d.get("text") or "—"))
                    cl.setStyleSheet(f"color: {fg}; font-weight: 700; font-size: 9.5pt;")
                    ts = QLabel(item["timestamp"])
                    ts.setStyleSheet(f"color: {sub}; font-size: 8pt;")
                    trow.addWidget(cl, 1)
                    trow.addWidget(ts)
                    rl.addLayout(trow)

                    brow = QHBoxLayout()
                    ilbl = QLabel(str(d.get("intent") or "unknown"))
                    ilbl.setStyleSheet(f"color: {sub}; font-family: 'DejaVu Sans Mono', Consolas, monospace; font-size: 8.2pt;")
                    slbl = QLabel(STATUS_LABELS.get(st, st))
                    slbl.setStyleSheet(f"color: {col}; font-weight: 700; font-size: 8pt;")
                    brow.addWidget(ilbl)
                    brow.addStretch()
                    brow.addWidget(slbl)
                    rl.addLayout(brow)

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
        """Clean single-column GUI faithful to docs/gui_wireframe.drawio.png."""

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

            self.setWindowTitle("Voice Linux Assistant")
            self.resize(520, 690)
            self.setMinimumSize(440, 580)

            self._build_ui()
            self._apply_theme()

        def _build_ui(self) -> None:
            root = QWidget()
            root.setObjectName("Root")
            self.setCentralWidget(root)

            layout = QVBoxLayout(root)
            layout.setContentsMargins(28, 24, 28, 18)
            layout.setSpacing(14)

            # ---- Centered Title (matches wireframe header) ----
            title_lbl = QLabel("Voice Linux Assistant")
            title_lbl.setObjectName("Title")
            title_lbl.setAlignment(Qt.AlignCenter)
            layout.addWidget(title_lbl)

            status_row = QHBoxLayout()
            status_row.addStretch()
            self.status_badge = QLabel("● Ready")
            self.status_badge.setAlignment(Qt.AlignCenter)
            self.status_badge.setFixedHeight(26)
            status_row.addWidget(self.status_badge)
            status_row.addStretch()
            layout.addLayout(status_row)

            # ---- 1. START (matches wireframe "start" box) ----
            self.start_btn = QPushButton("Start Listening")
            self.start_btn.setObjectName("StartBtn")
            self.start_btn.setCursor(QCursor(Qt.PointingHandCursor))
            self.start_btn.clicked.connect(self.start_listening)
            layout.addWidget(self.start_btn)

            # Slim optional typed command input row
            type_row = QHBoxLayout()
            type_row.setSpacing(8)
            self.cmd_input = QLineEdit()
            self.cmd_input.setObjectName("CmdInput")
            self.cmd_input.setPlaceholderText('Or type a command... (e.g. "open firefox", "what time is it")')
            self.cmd_input.returnPressed.connect(self.submit_text_command)
            type_row.addWidget(self.cmd_input, 1)

            self.run_btn = QPushButton("Run")
            self.run_btn.setObjectName("RunBtn")
            self.run_btn.setCursor(QCursor(Qt.PointingHandCursor))
            self.run_btn.clicked.connect(self.submit_text_command)
            type_row.addWidget(self.run_btn)
            layout.addLayout(type_row)

            # ---- 2. TEXT (matches wireframe "Text" box) ----
            text_card = QFrame()
            text_card.setObjectName("Card")
            tl = QVBoxLayout(text_card)
            tl.setContentsMargins(16, 12, 16, 14)
            tl.setSpacing(6)
            t_cap = QLabel("TEXT")
            t_cap.setObjectName("CardTitle")
            tl.addWidget(t_cap)
            self.text_lbl = QLabel("—")
            self.text_lbl.setObjectName("TextValue")
            self.text_lbl.setWordWrap(True)
            tl.addWidget(self.text_lbl)
            layout.addWidget(text_card)

            # ---- 3. INTENT (matches wireframe "Intent" box) ----
            intent_card = QFrame()
            intent_card.setObjectName("Card")
            il = QVBoxLayout(intent_card)
            il.setContentsMargins(16, 12, 16, 14)
            il.setSpacing(8)

            ihdr = QHBoxLayout()
            i_cap = QLabel("INTENT")
            i_cap.setObjectName("CardTitle")
            self.conf_lbl = QLabel("")
            self.conf_lbl.setObjectName("CardTitle")
            ihdr.addWidget(i_cap)
            ihdr.addStretch()
            ihdr.addWidget(self.conf_lbl)
            il.addLayout(ihdr)

            irow = QHBoxLayout()
            irow.setSpacing(8)
            self.intent_lbl = QLabel("—")
            self.intent_lbl.setObjectName("IntentValue")
            irow.addWidget(self.intent_lbl)
            self.entities_row = QHBoxLayout()
            self.entities_row.setSpacing(6)
            irow.addLayout(self.entities_row)
            irow.addStretch()
            il.addLayout(irow)

            self.conf_bar = QProgressBar()
            self.conf_bar.setObjectName("ConfBar")
            self.conf_bar.setTextVisible(False)
            self.conf_bar.setRange(0, 100)
            self.conf_bar.setValue(0)
            il.addWidget(self.conf_bar)
            layout.addWidget(intent_card)

            # ---- 4. RESULT (matches wireframe "Result" box) ----
            self.result_card = QFrame()
            self.result_card.setObjectName("Card")
            rl = QVBoxLayout(self.result_card)
            rl.setContentsMargins(16, 12, 16, 14)
            rl.setSpacing(8)

            rhdr = QHBoxLayout()
            r_cap = QLabel("RESULT")
            r_cap.setObjectName("CardTitle")
            self.result_status_lbl = QLabel("READY")
            self.result_status_lbl.setObjectName("CardTitle")
            rhdr.addWidget(r_cap)
            rhdr.addStretch()
            rhdr.addWidget(self.result_status_lbl)
            rl.addLayout(rhdr)

            self.result_box = QPlainTextEdit()
            self.result_box.setObjectName("ResultBox")
            self.result_box.setReadOnly(True)
            self.result_box.setPlaceholderText("Command output or security decision will appear here...")
            rl.addWidget(self.result_box, 1)
            layout.addWidget(self.result_card, 1)

            # ---- Minimal Footer ----
            footer = QHBoxLayout()
            footer.setSpacing(8)

            self.history_btn = QPushButton("History (0)")
            self.history_btn.setObjectName("FooterBtn")
            self.history_btn.setCursor(QCursor(Qt.PointingHandCursor))
            self.history_btn.clicked.connect(self._open_history)
            footer.addWidget(self.history_btn)

            self.demo_btn = QPushButton("Demo")
            self.demo_btn.setObjectName("FooterBtn")
            self.demo_btn.setCursor(QCursor(Qt.PointingHandCursor))
            self.demo_btn.clicked.connect(self.cycle_demo)
            footer.addWidget(self.demo_btn)

            footer.addStretch()

            self.safe_btn = QPushButton("Safe Power: On")
            self.safe_btn.setObjectName("FooterBtn")
            self.safe_btn.setCursor(QCursor(Qt.PointingHandCursor))
            self.safe_btn.clicked.connect(self._toggle_safe_power)
            footer.addWidget(self.safe_btn)

            self.theme_btn = QPushButton("Light")
            self.theme_btn.setObjectName("FooterBtn")
            self.theme_btn.setCursor(QCursor(Qt.PointingHandCursor))
            self.theme_btn.clicked.connect(self.toggle_theme)
            footer.addWidget(self.theme_btn)

            layout.addLayout(footer)

        def _apply_theme(self) -> None:
            self.setStyleSheet(DARK_QSS if self.theme_name == "dark" else LIGHT_QSS)
            self.theme_btn.setText("Light" if self.theme_name == "dark" else "Dark")
            self.safe_btn.setText("Safe Power: On" if self.safe_power_mode else "Safe Power: Off")
            if self._current_data is not None:
                self._update_view(self._current_data)
            else:
                self._set_status("ready")

        def toggle_theme(self) -> None:
            self.theme_name = "light" if self.theme_name == "dark" else "dark"
            self._apply_theme()

        def _toggle_safe_power(self) -> None:
            self.safe_power_mode = not self.safe_power_mode
            self.safe_btn.setText("Safe Power: On" if self.safe_power_mode else "Safe Power: Off")

        def _open_history(self) -> None:
            HistoryDialog(self).exec_()

        def _set_status(self, state: str, text_override: str | None = None) -> None:
            key = state if state in STATUS_COLORS else "ready"
            col, soft = STATUS_COLORS[key]
            label = text_override or STATUS_LABELS.get(key, key.title())
            self.status_badge.setText(f"● {label}")
            self.status_badge.setStyleSheet(
                f"background: {soft}; color: {col}; border-radius: 13px; "
                "padding: 3px 12px; font-size: 8.5pt; font-weight: 700;"
            )
            self.result_status_lbl.setText(label.upper())
            self.result_status_lbl.setStyleSheet(f"color: {col}; font-size: 8pt; font-weight: 700; letter-spacing: 0.8px;")

        def _set_entities(self, pairs: list[tuple[str, str]]) -> None:
            while self.entities_row.count():
                item = self.entities_row.takeAt(0)
                w = item.widget()
                if w is not None:
                    w.setParent(None)
                    w.deleteLater()
            for k, v in pairs:
                tag = QLabel(f"{k}: {v}")
                tag.setObjectName("EntityTag")
                self.entities_row.addWidget(tag)

        def _set_busy(self, busy: bool, listening: bool = False) -> None:
            self._is_busy = busy
            self.start_btn.setEnabled(not busy)
            self.run_btn.setEnabled(not busy)
            self.demo_btn.setEnabled(not busy)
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
                        "error_message": "Audio dependencies are not installed. Type a command in the bar above.",
                    },
                    run_executor=False,
                )
                return

            self._set_busy(True, listening=True)
            self.text_lbl.setText("Listening... speak clearly now")
            self.result_box.setPlainText("Recording from microphone (stops automatically after silence)...")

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
            self.result_box.setPlainText("Processing command...")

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
            status = str(payload.get("status") or "ready")
            text = payload.get("text") or "—"
            intent = payload.get("intent") or "unknown"
            conf = payload.get("confidence")
            conf_val = float(conf) if isinstance(conf, (int, float)) and not isinstance(conf, bool) else 0.0
            err = payload.get("error_message")

            self.text_lbl.setText(str(text))
            self.intent_lbl.setText(str(intent))
            pct = int(round(max(0.0, min(1.0, conf_val)) * 100))
            self.conf_lbl.setText(f"{pct}%" if intent != "unknown" or pct > 0 else "")
            self.conf_bar.setValue(pct)

            pairs, cmd_output = format_entities_summary(payload.get("entities"))
            self._set_entities(pairs)
            self._set_status(status)

            col, _ = STATUS_COLORS.get(status, STATUS_COLORS["ready"])
            default_fg = "#e6edf3" if self.theme_name == "dark" else "#1f2328"

            if status == "executed":
                self.result_box.setStyleSheet(
                    f"background: transparent; border: none; color: {default_fg}; "
                    "font-family: 'DejaVu Sans Mono', Consolas, monospace; font-size: 9.5pt;"
                )
                self.result_box.setPlainText(cmd_output or "Command executed successfully.")
            elif status == "blocked_security":
                self.result_box.setStyleSheet(
                    f"background: transparent; border: none; color: {col}; "
                    "font-family: 'DejaVu Sans Mono', Consolas, monospace; font-size: 9.5pt; font-weight: 600;"
                )
                self.result_box.setPlainText(f"BLOCKED: {friendly_error(err)}")
            elif status == "needs_confirmation":
                self.result_box.setStyleSheet(
                    f"background: transparent; border: none; color: {col}; "
                    "font-family: 'DejaVu Sans Mono', Consolas, monospace; font-size: 9.5pt;"
                )
                self.result_box.setPlainText("Awaiting user confirmation...")
            elif status == "cancelled":
                self.result_box.setStyleSheet(
                    f"background: transparent; border: none; color: {col}; "
                    "font-family: 'DejaVu Sans Mono', Consolas, monospace; font-size: 9.5pt;"
                )
                self.result_box.setPlainText("Cancelled by user.")
            elif status == "failed":
                self.result_box.setStyleSheet(
                    f"background: transparent; border: none; color: {col}; "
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
    """Connect the Start Listening button to the live voice pipeline."""
    global _pending_start_handler, _pending_voice_available
    _pending_start_handler = fn
    _pending_voice_available = voice_available
    if _window_instance is not None:
        _window_instance.set_start_handler(fn, voice_available=voice_available)


def set_text_handler(fn: Callable[[str], dict[str, Any]]) -> None:
    """Connect the command bar to the live text pipeline."""
    global _pending_text_handler
    _pending_text_handler = fn
    if _window_instance is not None:
        _window_instance.set_text_handler(fn)


def create_app(
    start_handler: Callable[[], dict[str, Any]] | None = None,
    text_handler: Callable[[str], dict[str, Any]] | None = None,
    voice_available: bool | None = None,
):
    """Instantiate the PyQt5 application and main window."""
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
    """Create and run the desktop GUI event loop."""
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
