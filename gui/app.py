"""
Modern PyQt5 Desktop GUI — Voice-Controlled Linux System (Linux Helwan).

Owners: Execution & GUI Team (Youssef Mamdouh & Zeyad Ibrahim)

Design Direction (inspired by modern Dribbble / Siri / ChatGPT Voice / Linux AI studios):
- Obsidian Aurora dark glassmorphic interface (with 1-click Pearl Light mode toggle).
- Custom 60-FPS QPainter animated 3D Glowing Voice Orb + 28-bar reactive Audio Waveform.
- Floating Spotlight-style command bar + curated glass Quick-Action pills.
- 4-stage live Pipeline Inspector (Recognized Text, AI Intent + Gradient Confidence Bar,
  Extracted Entities, Security Validator Shield) + macOS/Linux glass Terminal Output.
- Interactive Command History Log (click to inspect, export JSON, live session counters).
- Custom styled high-risk Confirmation Modal with Safe Power Mode demo safeguard.
- Optional 100% offline Voice Feedback (TTS via spd-say / espeak-ng / espeak).
- Approved in Project Specification ("Tkinter or PyQt5"); headless-import safe for pytest.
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
        "Sorry, I did not understand that command. Please try rephrasing it.",
    "Command not recognized or unsupported intent.":
        "Sorry, I did not understand that command. Please try rephrasing it.",
    "No speech detected":
        "No speech was detected. Click the glowing orb and speak clearly, or type a command below.",
    "Blocked by OS security":
        "This command was blocked by the OS Security Validator.",
    "Application is not in the allowed app list.":
        "This application is not on the 6-app security whitelist.",
    "Application not found":
        "The requested application is not installed on this system.",
}

QUICK_CHIPS: tuple[tuple[str, str], ...] = (
    ("Time", "what time is it"),
    ("Disk", "check disk space"),
    ("RAM", "check memory usage"),
    ("List Files", "list files"),
    ("Create Demo", "create a folder named demo"),
    ("Open Firefox", "open firefox"),
    ("Close Firefox", "close firefox"),
    ("Delete (Confirm)", "delete file demo_note.txt"),
    ("Attack (Blocked)", "delete everything in my home folder"),
    ("Shutdown (Confirm)", "shut down the computer"),
)

DEMO_SCENARIOS: list[dict[str, Any]] = [
    {
        "text": "what time is it",
        "intent": "show_time",
        "confidence": 0.99,
        "entities": {},
        "status": "pending",
        "error_message": None,
    },
    {
        "text": "check disk space",
        "intent": "disk_usage",
        "confidence": 0.97,
        "entities": {},
        "status": "pending",
        "error_message": None,
    },
    {
        "text": "check memory usage",
        "intent": "memory_usage",
        "confidence": 0.96,
        "entities": {},
        "status": "pending",
        "error_message": None,
    },
    {
        "text": "where am i",
        "intent": "current_dir",
        "confidence": 0.98,
        "entities": {},
        "status": "pending",
        "error_message": None,
    },
    {
        "text": "open firefox",
        "intent": "open_app",
        "confidence": 0.98,
        "entities": {"app_name": "firefox"},
        "status": "pending",
        "error_message": None,
    },
    {
        "text": "open chrome",
        "intent": "open_app",
        "confidence": 0.91,
        "entities": {"app_name": "chrome"},
        "status": "pending",
        "error_message": None,
    },
    {
        "text": "delete everything in my home folder",
        "intent": "unknown",
        "confidence": 0.0,
        "entities": {},
        "status": "blocked_security",
        "error_message": "Security Alert: this request is dangerous and was blocked.",
    },
    {
        "text": "shut down the computer",
        "intent": "shutdown",
        "confidence": 0.99,
        "entities": {},
        "status": "pending",
        "needs_confirmation": True,
        "error_message": None,
    },
]

STATUS_LABELS: dict[str, str] = {
    "ready": "READY",
    "listening": "LISTENING",
    "pending": "PROCESSING",
    "executed": "EXECUTED",
    "blocked_security": "BLOCKED",
    "needs_confirmation": "CONFIRMATION",
    "failed": "FAILED",
    "cancelled": "CANCELLED",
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
            f"High-risk intent '{intent}' paused pending explicit user approval.",
            "needs_confirmation",
        )
    if status == "executed":
        if intent in CONFIRMATION_REQUIRED_INTENTS or data.get("confirmed") is True:
            return "APPROVED (CONFIRMED)", "Verified by security validator and confirmed by user.", "executed"
        return "APPROVED", "Validated against whitelist, blacklist, and home-path rules.", "executed"
    if status == "cancelled":
        return "CANCELLED BY USER", "High-risk operation aborted safely before execution.", "cancelled"
    if status == "failed":
        if intent == "unknown":
            return "NOT EXECUTED", friendly_error(err or "Command not recognized"), "failed"
        return "APPROVED (EXEC FAILED)", friendly_error(err or "Execution failed"), "failed"
    return "WAITING", "Every command is verified before touching Linux.", "ready"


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
            f"[Safe Power Mode] Confirmed '{intent}' command successfully.\n"
            "Execution was simulated to protect your active demo session.\n"
            "Toggle 'Safe Power' off in the header to execute the real system power command."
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
# PyQt5 Dribbble-Inspired Glassmorphic Voice OS Studio
# ---------------------------------------------------------------------------

def _configure_qt_platform() -> None:
    """Auto-select Wayland on WSLg when QT_QPA_PLATFORM is not explicitly overridden."""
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
        QFont,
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
        QGridLayout,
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

    STATE_PALETTES: dict[str, tuple[str, str, str]] = {
        # status_key -> (primary_hex, secondary_hex, soft_bg_rgba)
        "ready": ("#6366f1", "#06b6d4", "rgba(99, 102, 241, 0.16)"),
        "listening": ("#22d3ee", "#a855f7", "rgba(34, 211, 238, 0.18)"),
        "pending": ("#38bdf8", "#818cf8", "rgba(56, 189, 248, 0.18)"),
        "executed": ("#10b981", "#34d399", "rgba(16, 185, 129, 0.18)"),
        "blocked_security": ("#f59e0b", "#ef4444", "rgba(245, 158, 11, 0.18)"),
        "needs_confirmation": ("#facc15", "#f97316", "rgba(250, 204, 21, 0.18)"),
        "failed": ("#fb7185", "#ef4444", "rgba(239, 68, 68, 0.18)"),
        "cancelled": ("#94a3b8", "#64748b", "rgba(148, 163, 184, 0.16)"),
    }

    DARK_QSS = """
    QMainWindow, QWidget#CentralRoot {
        background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
            stop:0 #060812, stop:0.52 #0b1021, stop:1 #070b16);
        color: #f8fafc;
        font-family: "DejaVu Sans", "Segoe UI", sans-serif;
    }
    QLabel {
        background: transparent;
    }
    QFrame#HeaderBar {
        background: rgba(15, 22, 41, 0.85);
        border-bottom: 1px solid rgba(148, 163, 184, 0.13);
    }
    QLabel#BrandBadge {
        background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #6366f1, stop:1 #06b6d4);
        color: #ffffff;
        font-weight: 800;
        font-size: 13pt;
        border-radius: 12px;
    }
    QLabel#AppTitle {
        color: #f8fafc;
        font-size: 13pt;
        font-weight: 700;
    }
    QLabel#AppSubtitle {
        color: #94a3b8;
        font-size: 8.5pt;
    }
    QFrame#HeroCard {
        background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
            stop:0 rgba(22, 31, 56, 0.92), stop:1 rgba(13, 18, 34, 0.94));
        border: 1px solid rgba(129, 140, 248, 0.22);
        border-radius: 22px;
    }
    QFrame#GlassCard {
        background: rgba(17, 24, 43, 0.86);
        border: 1px solid rgba(148, 163, 184, 0.14);
        border-radius: 16px;
    }
    QFrame#TerminalCard {
        background: #050811;
        border: 1px solid rgba(148, 163, 184, 0.16);
        border-radius: 16px;
    }
    QFrame#StatCard {
        background: rgba(17, 24, 43, 0.86);
        border: 1px solid rgba(148, 163, 184, 0.13);
        border-radius: 14px;
    }
    QFrame#HistoryRow {
        background: rgba(26, 35, 59, 0.78);
        border: 1px solid rgba(148, 163, 184, 0.12);
        border-radius: 12px;
    }
    QFrame#HistoryRow:hover {
        background: rgba(38, 50, 84, 0.92);
        border: 1px solid rgba(99, 102, 241, 0.45);
    }
    QLabel#CardCaption {
        color: #7c8ea8;
        font-size: 8pt;
        font-weight: 700;
        letter-spacing: 0.9px;
    }
    QLabel#HeroTranscript {
        color: #f8fafc;
        font-size: 14pt;
        font-weight: 700;
    }
    QLabel#HeroHint {
        color: #94a3b8;
        font-size: 9pt;
    }
    QLabel#IntentValue {
        color: #e2e8f0;
        font-family: "DejaVu Sans Mono", "Consolas", monospace;
        font-size: 11pt;
        font-weight: 700;
    }
    QLabel#MutedText {
        color: #94a3b8;
        font-size: 8.5pt;
    }
    QLabel#SecondaryText {
        color: #cbd5e1;
        font-size: 8.8pt;
    }
    QLineEdit#SpotlightInput {
        background: rgba(7, 11, 22, 0.90);
        color: #f8fafc;
        border: 1.5px solid rgba(148, 163, 184, 0.24);
        border-radius: 19px;
        padding: 0 18px;
        min-height: 38px;
        max-height: 38px;
        font-size: 9.8pt;
        selection-background-color: #6366f1;
    }
    QLineEdit#SpotlightInput:focus {
        border: 1.5px solid #38bdf8;
        background: rgba(9, 14, 28, 0.98);
    }
    QPushButton#PrimaryBtn {
        background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #6366f1, stop:1 #06b6d4);
        color: #ffffff;
        border: none;
        border-radius: 19px;
        padding: 0 22px;
        min-height: 38px;
        max-height: 38px;
        font-size: 9.5pt;
        font-weight: 700;
    }
    QPushButton#PrimaryBtn:hover {
        background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #818cf8, stop:1 #22d3ee);
    }
    QPushButton#PrimaryBtn:disabled {
        background: rgba(71, 85, 105, 0.55);
        color: #94a3b8;
    }
    QPushButton#GlassBtn {
        background: rgba(30, 41, 59, 0.85);
        color: #e2e8f0;
        border: 1px solid rgba(148, 163, 184, 0.20);
        border-radius: 15px;
        padding: 0 14px;
        min-height: 32px;
        max-height: 32px;
        font-size: 8.5pt;
        font-weight: 600;
    }
    QPushButton#GlassBtn:hover {
        background: rgba(51, 65, 85, 0.96);
        border: 1px solid rgba(99, 102, 241, 0.60);
        color: #ffffff;
    }
    QPushButton#QuickChip {
        background: rgba(30, 41, 59, 0.72);
        color: #cbd5e1;
        border: 1px solid rgba(148, 163, 184, 0.16);
        border-radius: 13px;
        padding: 0 10px;
        min-height: 28px;
        max-height: 28px;
        font-size: 8.2pt;
        font-weight: 600;
    }
    QPushButton#QuickChip:hover {
        background: rgba(99, 102, 241, 0.28);
        border: 1px solid rgba(56, 189, 248, 0.55);
        color: #ffffff;
    }
    QLabel#EntityPill {
        background: rgba(99, 102, 241, 0.20);
        color: #a5b4fc;
        border: 1px solid rgba(129, 140, 248, 0.35);
        border-radius: 10px;
        padding: 3px 9px;
        font-family: "DejaVu Sans Mono", "Consolas", monospace;
        font-size: 8.2pt;
        font-weight: 700;
    }
    QLabel#AppBadge {
        background: rgba(56, 189, 248, 0.12);
        color: #7dd3fc;
        border: 1px solid rgba(56, 189, 248, 0.25);
        border-radius: 9px;
        padding: 4px 6px;
        font-family: "DejaVu Sans Mono", "Consolas", monospace;
        font-size: 8pt;
        font-weight: 700;
    }
    QProgressBar#ConfBar {
        background: rgba(51, 65, 85, 0.65);
        border: none;
        border-radius: 4px;
        max-height: 8px;
        min-height: 8px;
    }
    QProgressBar#ConfBar::chunk {
        border-radius: 4px;
        background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #6366f1, stop:1 #22d3ee);
    }
    QPlainTextEdit#TerminalView {
        background: transparent;
        color: #e2e8f0;
        border: none;
        font-family: "DejaVu Sans Mono", "Consolas", monospace;
        font-size: 9.5pt;
        selection-background-color: #3b82f6;
    }
    QScrollArea#HistoryScroll {
        background: transparent;
        border: none;
    }
    QScrollArea#HistoryScroll > QWidget > QWidget {
        background: transparent;
    }
    QScrollBar:vertical {
        background: transparent;
        width: 7px;
        margin: 2px 0;
    }
    QScrollBar::handle:vertical {
        background: rgba(148, 163, 184, 0.28);
        border-radius: 3px;
        min-height: 24px;
    }
    QScrollBar::handle:vertical:hover {
        background: rgba(148, 163, 184, 0.50);
    }
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
        height: 0;
    }
    """

    LIGHT_QSS = """
    QMainWindow, QWidget#CentralRoot {
        background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
            stop:0 #eef2ff, stop:0.5 #f8fafc, stop:1 #ecfeff);
        color: #0f172a;
        font-family: "DejaVu Sans", "Segoe UI", sans-serif;
    }
    QLabel {
        background: transparent;
    }
    QFrame#HeaderBar {
        background: rgba(255, 255, 255, 0.92);
        border-bottom: 1px solid #e2e8f0;
    }
    QLabel#BrandBadge {
        background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #4f46e5, stop:1 #0891b2);
        color: #ffffff;
        font-weight: 800;
        font-size: 13pt;
        border-radius: 12px;
    }
    QLabel#AppTitle {
        color: #0f172a;
        font-size: 13pt;
        font-weight: 700;
    }
    QLabel#AppSubtitle {
        color: #64748b;
        font-size: 8.5pt;
    }
    QFrame#HeroCard {
        background: #ffffff;
        border: 1px solid #dbe4f3;
        border-radius: 22px;
    }
    QFrame#GlassCard, QFrame#StatCard {
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 16px;
    }
    QFrame#TerminalCard {
        background: #0b1120;
        border: 1px solid #1e293b;
        border-radius: 16px;
    }
    QFrame#HistoryRow {
        background: #f8fafc;
        border: 1px solid #e2e8f0;
        border-radius: 12px;
    }
    QFrame#HistoryRow:hover {
        background: #eef2ff;
        border: 1px solid #818cf8;
    }
    QLabel#CardCaption {
        color: #64748b;
        font-size: 8pt;
        font-weight: 700;
        letter-spacing: 0.9px;
    }
    QLabel#HeroTranscript {
        color: #0f172a;
        font-size: 14pt;
        font-weight: 700;
    }
    QLabel#HeroHint, QLabel#MutedText {
        color: #64748b;
        font-size: 8.5pt;
    }
    QLabel#IntentValue {
        color: #1e293b;
        font-family: "DejaVu Sans Mono", "Consolas", monospace;
        font-size: 11pt;
        font-weight: 700;
    }
    QLabel#SecondaryText {
        color: #334155;
        font-size: 8.8pt;
    }
    QLineEdit#SpotlightInput {
        background: #f1f5f9;
        color: #0f172a;
        border: 1.5px solid #cbd5e1;
        border-radius: 19px;
        padding: 0 18px;
        min-height: 38px;
        max-height: 38px;
        font-size: 9.8pt;
    }
    QLineEdit#SpotlightInput:focus {
        border: 1.5px solid #4f46e5;
        background: #ffffff;
    }
    QPushButton#PrimaryBtn {
        background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #4f46e5, stop:1 #0891b2);
        color: #ffffff;
        border: none;
        border-radius: 19px;
        padding: 0 22px;
        min-height: 38px;
        max-height: 38px;
        font-size: 9.5pt;
        font-weight: 700;
    }
    QPushButton#PrimaryBtn:hover {
        background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #6366f1, stop:1 #06b6d4);
    }
    QPushButton#GlassBtn {
        background: #f1f5f9;
        color: #334155;
        border: 1px solid #cbd5e1;
        border-radius: 15px;
        padding: 0 14px;
        min-height: 32px;
        max-height: 32px;
        font-size: 8.5pt;
        font-weight: 600;
    }
    QPushButton#GlassBtn:hover {
        background: #e2e8f0;
        border: 1px solid #6366f1;
    }
    QPushButton#QuickChip {
        background: #f1f5f9;
        color: #334155;
        border: 1px solid #dbe4f3;
        border-radius: 13px;
        padding: 0 10px;
        min-height: 28px;
        max-height: 28px;
        font-size: 8.2pt;
        font-weight: 600;
    }
    QPushButton#QuickChip:hover {
        background: #e0e7ff;
        border: 1px solid #6366f1;
        color: #312e81;
    }
    QLabel#EntityPill {
        background: #eef2ff;
        color: #4338ca;
        border: 1px solid #c7d2fe;
        border-radius: 10px;
        padding: 3px 9px;
        font-family: "DejaVu Sans Mono", "Consolas", monospace;
        font-size: 8.2pt;
        font-weight: 700;
    }
    QLabel#AppBadge {
        background: #ecfeff;
        color: #0e7490;
        border: 1px solid #a5f3fc;
        border-radius: 9px;
        padding: 4px 6px;
        font-family: "DejaVu Sans Mono", "Consolas", monospace;
        font-size: 8pt;
        font-weight: 700;
    }
    QProgressBar#ConfBar {
        background: #e2e8f0;
        border: none;
        border-radius: 4px;
        max-height: 8px;
        min-height: 8px;
    }
    QProgressBar#ConfBar::chunk {
        border-radius: 4px;
        background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #4f46e5, stop:1 #06b6d4);
    }
    QPlainTextEdit#TerminalView {
        background: transparent;
        color: #e2e8f0;
        border: none;
        font-family: "DejaVu Sans Mono", "Consolas", monospace;
        font-size: 9.5pt;
    }
    QScrollArea#HistoryScroll {
        background: transparent;
        border: none;
    }
    QScrollArea#HistoryScroll > QWidget > QWidget {
        background: transparent;
    }
    """

    class _Signals(QObject):
        result_ready = pyqtSignal(dict, bool)

    class VoiceOrbWidget(QWidget):
        """Animated 60-FPS 3D glowing AI Voice Orb (Siri / ChatGPT Voice inspired)."""

        clicked = pyqtSignal()

        def __init__(self, parent: QWidget | None = None) -> None:
            super().__init__(parent)
            self.setFixedSize(166, 166)
            self.setCursor(QCursor(Qt.PointingHandCursor))
            self._state = "ready"
            self._phase = 0.0
            self._hovered = False

            self._timer = QTimer(self)
            self._timer.timeout.connect(self._tick)
            self._timer.start(30)

        def set_state(self, state: str) -> None:
            self._state = state if state in STATE_PALETTES else "ready"
            self.update()

        def _tick(self) -> None:
            speed = 0.14 if self._state in ("listening", "pending") else 0.045
            self._phase = (self._phase + speed) % (math.tau * 4)
            self.update()

        def enterEvent(self, event: Any) -> None:
            self._hovered = True
            self.update()
            super().enterEvent(event)

        def leaveEvent(self, event: Any) -> None:
            self._hovered = False
            self.update()
            super().leaveEvent(event)

        def mousePressEvent(self, event: Any) -> None:
            if event.button() == Qt.LeftButton:
                self.clicked.emit()
            super().mousePressEvent(event)

        def paintEvent(self, _event: Any) -> None:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.Antialiasing, True)

            w, h = self.width(), self.height()
            cx, cy = w / 2.0, h / 2.0
            c1_hex, c2_hex, _ = STATE_PALETTES.get(self._state, STATE_PALETTES["ready"])
            c1, c2 = QColor(c1_hex), QColor(c2_hex)

            pulse = 0.5 + 0.5 * math.sin(self._phase)
            active = self._state in ("listening", "pending")
            base_r = 47.0 + (4.0 * pulse if active else 2.0 * pulse) + (2.5 if self._hovered else 0.0)

            # 1. Soft outer ambient nebula glow
            glow_r = base_r + (28.0 if active else 22.0)
            aura = QRadialGradient(cx, cy, glow_r)
            g1 = QColor(c1)
            g1.setAlpha(110 if active else 70)
            g2 = QColor(c2)
            g2.setAlpha(45 if active else 25)
            g3 = QColor(c1)
            g3.setAlpha(0)
            aura.setColorAt(0.2, g1)
            aura.setColorAt(0.65, g2)
            aura.setColorAt(1.0, g3)
            painter.setBrush(QBrush(aura))
            painter.setPen(Qt.NoPen)
            painter.drawEllipse(QPointF(cx, cy), glow_r, glow_r)

            # 2. Concentric sonar ripples when active
            if active:
                for k in range(2):
                    prog = ((self._phase * 0.35 + k * 0.5) % 1.0)
                    rr = base_r + 6.0 + prog * 28.0
                    ring_color = QColor(c1 if k == 0 else c2)
                    ring_color.setAlpha(int((1.0 - prog) * 150))
                    painter.setPen(QPen(ring_color, 1.8))
                    painter.setBrush(Qt.NoBrush)
                    painter.drawEllipse(QPointF(cx, cy), rr, rr)

            # 3. Orbiting dual aurora arcs
            arc_r = base_r + 10.0
            arc_rect = QRectF(cx - arc_r, cy - arc_r, arc_r * 2, arc_r * 2)
            angle_deg = int(math.degrees(self._phase * 1.3)) % 360
            pen1 = QPen(QColor(c1.red(), c1.green(), c1.blue(), 190), 2.2)
            pen1.setCapStyle(Qt.RoundCap)
            painter.setPen(pen1)
            painter.drawArc(arc_rect, angle_deg * 16, 110 * 16)

            pen2 = QPen(QColor(c2.red(), c2.green(), c2.blue(), 165), 2.0)
            pen2.setCapStyle(Qt.RoundCap)
            painter.setPen(pen2)
            painter.drawArc(arc_rect, ((angle_deg + 185) % 360) * 16, 95 * 16)

            # 4. Luminous 3D-shaded core sphere
            focal = QPointF(cx - base_r * 0.32, cy - base_r * 0.32)
            sphere = QRadialGradient(QPointF(cx, cy), base_r, focal)
            bright = QColor(c2).lighter(145)
            mid = QColor(c1)
            deep = QColor(c1).darker(210)
            sphere.setColorAt(0.0, bright)
            sphere.setColorAt(0.45, mid)
            sphere.setColorAt(1.0, deep)
            painter.setBrush(QBrush(sphere))
            painter.setPen(QPen(QColor(255, 255, 255, 70), 1.2))
            painter.drawEllipse(QPointF(cx, cy), base_r, base_r)

            # 5. Subtle glass specular highlight
            spec = QRadialGradient(QPointF(cx - base_r * 0.28, cy - base_r * 0.36), base_r * 0.55)
            spec.setColorAt(0.0, QColor(255, 255, 255, 115))
            spec.setColorAt(1.0, QColor(255, 255, 255, 0))
            painter.setBrush(QBrush(spec))
            painter.setPen(Qt.NoPen)
            painter.drawEllipse(QPointF(cx - base_r * 0.14, cy - base_r * 0.22), base_r * 0.52, base_r * 0.36)

            # 6. Center crisp vector Microphone or active Voice Bars
            painter.setPen(QPen(QColor("#ffffff"), 2.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            painter.setBrush(Qt.NoBrush)
            if active:
                bar_xs = (-14, -7, 0, 7, 14)
                for idx, dx in enumerate(bar_xs):
                    amp = 8.0 + 11.0 * abs(math.sin(self._phase * 2.2 + idx * 0.9))
                    painter.drawLine(QPointF(cx + dx, cy - amp), QPointF(cx + dx, cy + amp))
            else:
                # Minimalist capsule microphone glyph
                mic_rect = QRectF(cx - 7.5, cy - 15.0, 15.0, 22.0)
                painter.setBrush(QColor(255, 255, 255, 230))
                painter.setPen(Qt.NoPen)
                painter.drawRoundedRect(mic_rect, 7.5, 7.5)
                painter.setBrush(Qt.NoBrush)
                painter.setPen(QPen(QColor("#ffffff"), 2.3, Qt.SolidLine, Qt.RoundCap))
                arc_box = QRectF(cx - 13.0, cy - 10.0, 26.0, 22.0)
                painter.drawArc(arc_box, 200 * 16, 140 * 16)
                painter.drawLine(QPointF(cx, cy + 12.0), QPointF(cx, cy + 19.0))
                painter.drawLine(QPointF(cx - 7.5, cy + 19.0), QPointF(cx + 7.5, cy + 19.0))

    class WaveformWidget(QWidget):
        """Sleek 28-bar symmetrical neon audio visualizer."""

        def __init__(self, parent: QWidget | None = None) -> None:
            super().__init__(parent)
            self.setFixedHeight(34)
            self._state = "ready"
            self._phase = 0.0
            self._timer = QTimer(self)
            self._timer.timeout.connect(self._tick)
            self._timer.start(35)

        def set_state(self, state: str) -> None:
            self._state = state if state in STATE_PALETTES else "ready"
            self.update()

        def _tick(self) -> None:
            self._phase = (self._phase + (0.24 if self._state == "listening" else 0.06)) % (math.tau * 8)
            self.update()

        def paintEvent(self, _event: Any) -> None:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.Antialiasing, True)
            w, h = self.width(), self.height()
            bars = 28
            gap = 4.0
            bar_w = max(3.0, min(6.0, (w - gap * (bars - 1)) / bars))
            total_w = bars * bar_w + (bars - 1) * gap
            start_x = (w - total_w) / 2.0

            c1_hex, c2_hex, _ = STATE_PALETTES.get(self._state, STATE_PALETTES["ready"])
            grad = QLinearGradient(start_x, 0, start_x + total_w, 0)
            grad.setColorAt(0.0, QColor(c1_hex))
            grad.setColorAt(0.5, QColor(c2_hex))
            grad.setColorAt(1.0, QColor(c1_hex))
            painter.setBrush(QBrush(grad))
            painter.setPen(Qt.NoPen)

            active = self._state in ("listening", "pending")
            for i in range(bars):
                dist = abs(i - (bars - 1) / 2.0) / ((bars - 1) / 2.0)
                envelope = max(0.18, 1.0 - dist * 0.78)
                wave = 0.5 + 0.5 * math.sin(self._phase + i * 0.55)
                wave2 = 0.5 + 0.5 * math.cos(self._phase * 1.3 - i * 0.35)
                amp = (0.28 + 0.72 * (wave * 0.6 + wave2 * 0.4)) if active else (0.14 + 0.24 * wave)
                bh = max(4.0, (h - 4.0) * envelope * amp)
                x = start_x + i * (bar_w + gap)
                y = (h - bh) / 2.0
                painter.drawRoundedRect(QRectF(x, y, bar_w, bh), bar_w / 2.0, bar_w / 2.0)

    class ConfirmDialog(QDialog):
        """Modern glass high-risk command confirmation dialog."""

        def __init__(self, parent: QWidget, data: dict[str, Any], safe_power_mode: bool, dark: bool = True) -> None:
            super().__init__(parent)
            self.setWindowTitle("Security Gate — Confirmation Required")
            self.setModal(True)
            self.setFixedWidth(470)

            bg = "#0f172a" if dark else "#ffffff"
            fg = "#f8fafc" if dark else "#0f172a"
            sub = "#94a3b8" if dark else "#475569"
            border = "rgba(250, 204, 21, 0.45)" if dark else "#f59e0b"
            self.setStyleSheet(
                f"QDialog {{ background: {bg}; border: 1.5px solid {border}; border-radius: 18px; }}"
                f"QLabel {{ color: {fg}; background: transparent; }}"
            )

            layout = QVBoxLayout(self)
            layout.setContentsMargins(24, 20, 24, 22)
            layout.setSpacing(12)

            badge = QLabel("HIGH-RISK COMMAND CONFIRMATION")
            badge.setStyleSheet(
                "background: rgba(250, 204, 21, 0.16); color: #facc15; "
                "border: 1px solid rgba(250, 204, 21, 0.35); border-radius: 10px; "
                "padding: 5px 12px; font-size: 8.5pt; font-weight: 800; letter-spacing: 0.7px;"
            )
            badge.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            layout.addWidget(badge)

            cmd_lbl = QLabel(f'"{data.get("text") or "-"}"')
            cmd_lbl.setWordWrap(True)
            cmd_lbl.setStyleSheet("font-size: 14pt; font-weight: 700; margin-top: 4px;")
            layout.addWidget(cmd_lbl)

            intent = str(data.get("intent") or "unknown")
            pairs, _ = format_entities_summary(data.get("entities"))
            ent_str = ", ".join(f"{k}={v}" for k, v in pairs) if pairs else "none"
            meta = QLabel(f"Intent: {intent}    |    Parameters: {ent_str}")
            meta.setStyleSheet(
                f"color: {sub}; font-family: 'DejaVu Sans Mono', Consolas, monospace; font-size: 8.8pt;"
            )
            layout.addWidget(meta)

            note_text = (
                "Safe Power Mode is ON — confirming verifies this power action safely without shutting down your PC."
                if (safe_power_mode and intent in POWER_INTENTS)
                else "This operation modifies files or system state. Confirm only if you intended this command."
            )
            note = QLabel(note_text)
            note.setWordWrap(True)
            note.setStyleSheet(f"color: {sub}; font-size: 9pt; padding: 4px 0 8px 0;")
            layout.addWidget(note)

            btn_row = QHBoxLayout()
            btn_row.addStretch()

            cancel_btn = QPushButton("Cancel Safely")
            cancel_btn.setCursor(QCursor(Qt.PointingHandCursor))
            cancel_btn.setStyleSheet(
                "QPushButton { background: rgba(239, 68, 68, 0.16); color: #f87171; "
                "border: 1px solid rgba(239, 68, 68, 0.4); border-radius: 17px; padding: 9px 18px; font-weight: 700; }"
                "QPushButton:hover { background: #ef4444; color: #ffffff; }"
            )
            cancel_btn.clicked.connect(self.reject)
            btn_row.addWidget(cancel_btn)

            confirm_btn = QPushButton("Confirm & Execute")
            confirm_btn.setCursor(QCursor(Qt.PointingHandCursor))
            confirm_btn.setStyleSheet(
                "QPushButton { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #10b981, stop:1 #059669); "
                "color: #ffffff; border: none; border-radius: 17px; padding: 9px 20px; font-weight: 700; }"
                "QPushButton:hover { background: #34d399; }"
            )
            confirm_btn.clicked.connect(self.accept)
            btn_row.addWidget(confirm_btn)

            layout.addLayout(btn_row)

    class VoiceAssistantWindow(QMainWindow):
        """Main Obsidian Aurora PyQt5 Desktop Window."""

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

            self.setWindowTitle("Linux Helwan — Voice OS Assistant")
            self.resize(1220, 780)
            self.setMinimumSize(980, 660)

            self._build_ui()
            self._apply_theme()
            self._render_welcome()

        def _build_ui(self) -> None:
            central = QWidget()
            central.setObjectName("CentralRoot")
            self.setCentralWidget(central)
            root_layout = QVBoxLayout(central)
            root_layout.setContentsMargins(0, 0, 0, 0)
            root_layout.setSpacing(0)

            # ---- Top Glass Header ----
            header = QFrame()
            header.setObjectName("HeaderBar")
            header.setFixedHeight(64)
            hl = QHBoxLayout(header)
            hl.setContentsMargins(22, 0, 22, 0)
            hl.setSpacing(12)

            badge = QLabel("VL")
            badge.setObjectName("BrandBadge")
            badge.setAlignment(Qt.AlignCenter)
            badge.setFixedSize(38, 38)
            hl.addWidget(badge)

            title_box = QVBoxLayout()
            title_box.setSpacing(1)
            t1 = QLabel("Voice-Controlled Linux System")
            t1.setObjectName("AppTitle")
            t2 = QLabel("Team Linux Helwan  •  Ubuntu 22.04 LTS  •  100% Offline Safe Layer")
            t2.setObjectName("AppSubtitle")
            title_box.addWidget(t1)
            title_box.addWidget(t2)
            hl.addLayout(title_box)

            hl.addStretch()

            self.status_pill = QLabel("● READY")
            self.status_pill.setAlignment(Qt.AlignCenter)
            self.status_pill.setFixedHeight(32)
            hl.addWidget(self.status_pill)

            self.tts_btn = QPushButton("TTS: Off")
            self.tts_btn.setObjectName("GlassBtn")
            self.tts_btn.setCursor(QCursor(Qt.PointingHandCursor))
            self.tts_btn.clicked.connect(self._toggle_tts)
            hl.addWidget(self.tts_btn)

            self.safe_btn = QPushButton("Safe Power: On")
            self.safe_btn.setObjectName("GlassBtn")
            self.safe_btn.setCursor(QCursor(Qt.PointingHandCursor))
            self.safe_btn.clicked.connect(self._toggle_safe_power)
            hl.addWidget(self.safe_btn)

            self.theme_btn = QPushButton("Light Mode")
            self.theme_btn.setObjectName("GlassBtn")
            self.theme_btn.setCursor(QCursor(Qt.PointingHandCursor))
            self.theme_btn.clicked.connect(self.toggle_theme)
            hl.addWidget(self.theme_btn)

            root_layout.addWidget(header)

            # ---- Main 2-Column Content ----
            body = QWidget()
            bl = QHBoxLayout(body)
            bl.setContentsMargins(20, 16, 20, 18)
            bl.setSpacing(16)

            left_col = QVBoxLayout()
            left_col.setSpacing(14)

            right_col = QVBoxLayout()
            right_col.setSpacing(14)

            self._build_left_column(left_col)
            self._build_right_column(right_col)

            bl.addLayout(left_col, 13)
            bl.addLayout(right_col, 7)
            root_layout.addWidget(body, 1)

        def _build_left_column(self, parent_layout: QVBoxLayout) -> None:
            # 1. HERO VOICE ORB + SPOTLIGHT STUDIO CARD
            hero = QFrame()
            hero.setObjectName("HeroCard")
            hero_v = QVBoxLayout(hero)
            hero_v.setContentsMargins(20, 16, 20, 16)
            hero_v.setSpacing(12)

            top_hero = QHBoxLayout()
            top_hero.setSpacing(18)

            self.orb = VoiceOrbWidget()
            self.orb.clicked.connect(self.start_listening)
            top_hero.addWidget(self.orb, 0, Qt.AlignVCenter)

            right_hero = QVBoxLayout()
            right_hero.setSpacing(6)

            hero_cap = QLabel("VOICE STUDIO  •  TAP ORB OR TYPE COMMAND")
            hero_cap.setObjectName("CardCaption")
            right_hero.addWidget(hero_cap)

            self.transcript_lbl = QLabel("Ready for your Linux command")
            self.transcript_lbl.setObjectName("HeroTranscript")
            self.transcript_lbl.setWordWrap(True)
            right_hero.addWidget(self.transcript_lbl)

            self.hero_hint_lbl = QLabel("Click the glowing orb to speak offline with Whisper, or type below.")
            self.hero_hint_lbl.setObjectName("HeroHint")
            self.hero_hint_lbl.setWordWrap(True)
            right_hero.addWidget(self.hero_hint_lbl)

            self.waveform = WaveformWidget()
            right_hero.addWidget(self.waveform)

            # Spotlight floating pill bar
            input_row = QHBoxLayout()
            input_row.setSpacing(8)
            self.cmd_input = QLineEdit()
            self.cmd_input.setObjectName("SpotlightInput")
            self.cmd_input.setPlaceholderText('Ask Linux anything... e.g. "open firefox", "check disk space"')
            self.cmd_input.returnPressed.connect(self.submit_text_command)
            input_row.addWidget(self.cmd_input, 1)

            self.run_btn = QPushButton("Run")
            self.run_btn.setObjectName("PrimaryBtn")
            self.run_btn.setCursor(QCursor(Qt.PointingHandCursor))
            self.run_btn.clicked.connect(self.submit_text_command)
            input_row.addWidget(self.run_btn)

            self.listen_btn = QPushButton("Speak")
            self.listen_btn.setObjectName("GlassBtn")
            self.listen_btn.setCursor(QCursor(Qt.PointingHandCursor))
            self.listen_btn.clicked.connect(self.start_listening)
            input_row.addWidget(self.listen_btn)

            self.demo_btn = QPushButton("Next Demo")
            self.demo_btn.setObjectName("GlassBtn")
            self.demo_btn.setCursor(QCursor(Qt.PointingHandCursor))
            self.demo_btn.clicked.connect(self.cycle_demo)
            input_row.addWidget(self.demo_btn)

            right_hero.addLayout(input_row)
            top_hero.addLayout(right_hero, 1)
            hero_v.addLayout(top_hero)

            # Quick Demo Glass Pills (2 rows of 5)
            chips_grid = QGridLayout()
            chips_grid.setHorizontalSpacing(7)
            chips_grid.setVerticalSpacing(6)
            for idx, (label, cmd_text) in enumerate(QUICK_CHIPS):
                btn = QPushButton(label)
                btn.setObjectName("QuickChip")
                btn.setCursor(QCursor(Qt.PointingHandCursor))
                btn.clicked.connect(lambda _checked=False, c=cmd_text: self.run_quick_command(c))
                chips_grid.addWidget(btn, idx // 5, idx % 5)
            hero_v.addLayout(chips_grid)

            parent_layout.addWidget(hero)

            # 2. 3-CARD PIPELINE STRIP (AI Intent | Entities | Security Shield)
            pipe_row = QHBoxLayout()
            pipe_row.setSpacing(12)

            # Card A: AI Classification
            c_ai = QFrame()
            c_ai.setObjectName("GlassCard")
            ai_l = QVBoxLayout(c_ai)
            ai_l.setContentsMargins(14, 12, 14, 12)
            ai_l.setSpacing(6)
            ai_hdr = QHBoxLayout()
            cap_ai = QLabel("AI INTENT")
            cap_ai.setObjectName("CardCaption")
            self.conf_lbl = QLabel("0%")
            self.conf_lbl.setObjectName("CardCaption")
            ai_hdr.addWidget(cap_ai)
            ai_hdr.addStretch()
            ai_hdr.addWidget(self.conf_lbl)
            ai_l.addLayout(ai_hdr)

            self.intent_lbl = QLabel("—")
            self.intent_lbl.setObjectName("IntentValue")
            ai_l.addWidget(self.intent_lbl)

            self.conf_bar = QProgressBar()
            self.conf_bar.setObjectName("ConfBar")
            self.conf_bar.setTextVisible(False)
            self.conf_bar.setRange(0, 100)
            self.conf_bar.setValue(0)
            ai_l.addWidget(self.conf_bar)
            pipe_row.addWidget(c_ai, 1)

            # Card B: Extracted Entities
            c_ent = QFrame()
            c_ent.setObjectName("GlassCard")
            ent_l = QVBoxLayout(c_ent)
            ent_l.setContentsMargins(14, 12, 14, 12)
            ent_l.setSpacing(8)
            cap_ent = QLabel("ENTITIES")
            cap_ent.setObjectName("CardCaption")
            ent_l.addWidget(cap_ent)
            self.entities_row = QHBoxLayout()
            self.entities_row.setSpacing(6)
            ent_l.addLayout(self.entities_row)
            ent_l.addStretch()
            pipe_row.addWidget(c_ent, 1)

            # Card C: Security Shield
            c_sec = QFrame()
            c_sec.setObjectName("GlassCard")
            sec_l = QVBoxLayout(c_sec)
            sec_l.setContentsMargins(14, 12, 14, 12)
            sec_l.setSpacing(6)
            cap_sec = QLabel("SECURITY VERDICT")
            cap_sec.setObjectName("CardCaption")
            sec_l.addWidget(cap_sec)
            self.sec_badge = QLabel("WAITING")
            self.sec_badge.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            sec_l.addWidget(self.sec_badge)
            self.sec_detail = QLabel("All commands validated before execution.")
            self.sec_detail.setObjectName("SecondaryText")
            self.sec_detail.setWordWrap(True)
            sec_l.addWidget(self.sec_detail)
            pipe_row.addWidget(c_sec, 1)

            parent_layout.addLayout(pipe_row)

            # 3. OBSIDIAN GLASS TERMINAL OUTPUT
            term_card = QFrame()
            term_card.setObjectName("TerminalCard")
            tl = QVBoxLayout(term_card)
            tl.setContentsMargins(16, 12, 16, 12)
            tl.setSpacing(8)

            thdr = QHBoxLayout()
            for dot_col in ("#ff5f56", "#ffbd2e", "#27c93f"):
                dot = QLabel("●")
                dot.setStyleSheet(f"color: {dot_col}; font-size: 10pt; background: transparent;")
                thdr.addWidget(dot)
            ttitle = QLabel("  LINUX EXECUTION OUTPUT  •  subprocess (shell=False)")
            ttitle.setStyleSheet("color: #64748b; font-size: 8pt; font-weight: 700; letter-spacing: 0.7px; background: transparent;")
            thdr.addWidget(ttitle)
            thdr.addStretch()

            self.copy_btn = QPushButton("Copy")
            self.copy_btn.setObjectName("GlassBtn")
            self.copy_btn.setCursor(QCursor(Qt.PointingHandCursor))
            self.copy_btn.clicked.connect(self._copy_terminal)
            thdr.addWidget(self.copy_btn)

            clear_term = QPushButton("Clear")
            clear_term.setObjectName("GlassBtn")
            clear_term.setCursor(QCursor(Qt.PointingHandCursor))
            clear_term.clicked.connect(lambda: self.terminal.clear())
            thdr.addWidget(clear_term)
            tl.addLayout(thdr)

            self.terminal = QPlainTextEdit()
            self.terminal.setObjectName("TerminalView")
            self.terminal.setReadOnly(True)
            tl.addWidget(self.terminal, 1)

            parent_layout.addWidget(term_card, 1)

        def _build_right_column(self, parent_layout: QVBoxLayout) -> None:
            # 1. Session Stats Strip
            stats_row = QHBoxLayout()
            stats_row.setSpacing(8)
            self._stat_labels: dict[str, QLabel] = {}
            specs = [
                ("total", "TOTAL", "#e2e8f0"),
                ("executed", "OK", "#34d399"),
                ("blocked", "BLOCKED", "#fbbf24"),
                ("failed", "FAILED", "#fb7185"),
            ]
            for key, title, col in specs:
                sc = QFrame()
                sc.setObjectName("StatCard")
                sl = QVBoxLayout(sc)
                sl.setContentsMargins(8, 10, 8, 10)
                sl.setSpacing(2)
                v = QLabel("0")
                v.setAlignment(Qt.AlignCenter)
                v.setStyleSheet(f"color: {col}; font-size: 16pt; font-weight: 800; background: transparent;")
                n = QLabel(title)
                n.setObjectName("CardCaption")
                n.setAlignment(Qt.AlignCenter)
                sl.addWidget(v)
                sl.addWidget(n)
                self._stat_labels[key] = v
                stats_row.addWidget(sc, 1)
            parent_layout.addLayout(stats_row)

            # 2. Interactive History Card
            hcard = QFrame()
            hcard.setObjectName("GlassCard")
            hl = QVBoxLayout(hcard)
            hl.setContentsMargins(14, 12, 14, 12)
            hl.setSpacing(8)

            htop = QHBoxLayout()
            self.hist_title = QLabel("COMMAND HISTORY (0)")
            self.hist_title.setObjectName("CardCaption")
            htop.addWidget(self.hist_title)
            htop.addStretch()

            exp_btn = QPushButton("Export")
            exp_btn.setObjectName("GlassBtn")
            exp_btn.setCursor(QCursor(Qt.PointingHandCursor))
            exp_btn.clicked.connect(self.export_history)
            htop.addWidget(exp_btn)

            clr_btn = QPushButton("Clear")
            clr_btn.setObjectName("GlassBtn")
            clr_btn.setCursor(QCursor(Qt.PointingHandCursor))
            clr_btn.clicked.connect(self.clear_history)
            htop.addWidget(clr_btn)
            hl.addLayout(htop)

            hint = QLabel("Click any past command to inspect its full details.")
            hint.setObjectName("MutedText")
            hl.addWidget(hint)

            self.hist_scroll = QScrollArea()
            self.hist_scroll.setObjectName("HistoryScroll")
            self.hist_scroll.setWidgetResizable(True)
            self.hist_container = QWidget()
            self.hist_layout = QVBoxLayout(self.hist_container)
            self.hist_layout.setContentsMargins(0, 2, 4, 2)
            self.hist_layout.setSpacing(7)
            self.hist_layout.addStretch()
            self.hist_scroll.setWidget(self.hist_container)
            hl.addWidget(self.hist_scroll, 1)

            parent_layout.addWidget(hcard, 1)

            # 3. Whitelist & Live Mic Status Card
            wcard = QFrame()
            wcard.setObjectName("GlassCard")
            wl = QVBoxLayout(wcard)
            wl.setContentsMargins(14, 12, 14, 12)
            wl.setSpacing(8)

            wcap = QLabel("ALLOWED APPS WHITELIST (6)")
            wcap.setObjectName("CardCaption")
            wl.addWidget(wcap)

            ag = QGridLayout()
            ag.setHorizontalSpacing(6)
            ag.setVerticalSpacing(6)
            for idx, app_name in enumerate(ALLOWED_APP_BADGES):
                lbl = QLabel(app_name)
                lbl.setObjectName("AppBadge")
                lbl.setAlignment(Qt.AlignCenter)
                ag.addWidget(lbl, idx // 3, idx % 3)
            wl.addLayout(ag)

            self.mic_status_lbl = QLabel()
            self.mic_status_lbl.setWordWrap(True)
            wl.addWidget(self.mic_status_lbl)
            self._update_mic_status_label()

            parent_layout.addWidget(wcard)

        def _update_mic_status_label(self) -> None:
            if self.start_handler and self.voice_available is not False:
                self.mic_status_lbl.setText("● Offline Whisper + Microphone Ready   •   shell=False")
                self.mic_status_lbl.setStyleSheet("color: #34d399; font-size: 8.2pt; font-weight: 600; background: transparent;")
            else:
                self.mic_status_lbl.setText("● Text & Demo Pipeline Ready (Install Whisper for Mic)")
                self.mic_status_lbl.setStyleSheet("color: #94a3b8; font-size: 8.2pt; font-weight: 600; background: transparent;")

        def _apply_theme(self) -> None:
            self.setStyleSheet(DARK_QSS if self.theme_name == "dark" else LIGHT_QSS)
            self.theme_btn.setText("Light Mode" if self.theme_name == "dark" else "Dark Mode")
            total_col = "#f8fafc" if self.theme_name == "dark" else "#0f172a"
            self._stat_labels["total"].setStyleSheet(
                f"color: {total_col}; font-size: 16pt; font-weight: 800; background: transparent;"
            )
            self._refresh_header_toggles()
            self._update_mic_status_label()
            if self._current_data is not None:
                self._update_inspector(self._current_data)
            else:
                self._set_status_pill("ready")
                self._style_sec_badge("WAITING", "ready")

        def _refresh_header_toggles(self) -> None:
            if self.tts_enabled:
                self.tts_btn.setText("TTS: On")
                self.tts_btn.setStyleSheet(
                    "background: rgba(16, 185, 129, 0.22); color: #10b981; "
                    "border: 1px solid rgba(16, 185, 129, 0.48); border-radius: 15px; "
                    "padding: 0 14px; min-height: 32px; max-height: 32px; font-weight: 700;"
                )
            else:
                self.tts_btn.setText("TTS: Off")
                self.tts_btn.setStyleSheet("")

            if self.safe_power_mode:
                self.safe_btn.setText("Safe Power: On")
                self.safe_btn.setStyleSheet(
                    "background: rgba(56, 189, 248, 0.18); color: #0ea5e9; "
                    "border: 1px solid rgba(56, 189, 248, 0.45); border-radius: 15px; "
                    "padding: 0 14px; min-height: 32px; max-height: 32px; font-weight: 700;"
                )
            else:
                self.safe_btn.setText("Safe Power: Off")
                self.safe_btn.setStyleSheet(
                    "background: rgba(245, 158, 11, 0.22); color: #f59e0b; "
                    "border: 1px solid rgba(245, 158, 11, 0.48); border-radius: 15px; "
                    "padding: 0 14px; min-height: 32px; max-height: 32px; font-weight: 700;"
                )

        def toggle_theme(self) -> None:
            self.theme_name = "light" if self.theme_name == "dark" else "dark"
            self._apply_theme()
            self._rebuild_history()

        def _toggle_tts(self) -> None:
            self.tts_enabled = not self.tts_enabled
            self._refresh_header_toggles()

        def _toggle_safe_power(self) -> None:
            self.safe_power_mode = not self.safe_power_mode
            self._refresh_header_toggles()

        def _set_status_pill(self, state: str, custom_text: str | None = None) -> None:
            key = state if state in STATE_PALETTES else "ready"
            c1, _, soft = STATE_PALETTES[key]
            text = custom_text or f"● {STATUS_LABELS.get(key, key.upper())}"
            self.status_pill.setText(text)
            self.status_pill.setStyleSheet(
                f"background: {soft}; color: {c1}; border: 1px solid {c1}; "
                "border-radius: 15px; padding: 5px 14px; font-size: 8.5pt; font-weight: 800; letter-spacing: 0.6px;"
            )
            self.orb.set_state(key)
            self.waveform.set_state(key)

        def _style_sec_badge(self, label: str, state: str) -> None:
            key = state if state in STATE_PALETTES else "ready"
            c1, _, soft = STATE_PALETTES[key]
            self.sec_badge.setText(label)
            self.sec_badge.setStyleSheet(
                f"background: {soft}; color: {c1}; border: 1px solid {c1}; "
                "border-radius: 9px; padding: 3px 9px; font-size: 7.8pt; font-weight: 800;"
            )

        def _set_entities_pills(self, pairs: list[tuple[str, str]]) -> None:
            while self.entities_row.count():
                item = self.entities_row.takeAt(0)
                w = item.widget()
                if w is not None:
                    w.setParent(None)
                    w.deleteLater()
            if not pairs:
                lbl = QLabel("No parameters")
                lbl.setObjectName("MutedText")
                self.entities_row.addWidget(lbl)
            else:
                for k, v in pairs:
                    pill = QLabel(f"{k}: {v}")
                    pill.setObjectName("EntityPill")
                    self.entities_row.addWidget(pill)
            self.entities_row.addStretch()

        def _write_terminal(self, header: str, body: str, color_hex: str) -> None:
            self.terminal.setStyleSheet(
                f"background: transparent; border: none; color: {color_hex}; "
                "font-family: 'DejaVu Sans Mono', 'Consolas', monospace; font-size: 9.5pt;"
            )
            self.terminal.setPlainText(f"{header}\n{'─' * 54}\n{body}")

        def _copy_terminal(self) -> None:
            txt = self.terminal.toPlainText().strip()
            if txt:
                QApplication.clipboard().setText(txt)
                self.copy_btn.setText("Copied!")
                QTimer.singleShot(1300, lambda: self.copy_btn.setText("Copy"))

        def _render_welcome(self) -> None:
            self._set_entities_pills([])
            self._write_terminal(
                "[READY] Voice-Controlled Linux System — Team Linux Helwan",
                "• Click the glowing orb (or Speak) to talk offline via Whisper.\n"
                "• Type any command in the Spotlight bar above and press Enter.\n"
                "• Or click any Quick Pill (Open Firefox, Disk, RAM, Attack, Shutdown).",
                "#94a3b8",
            )

        def _set_busy(self, busy: bool, state: str = "listening") -> None:
            self._is_busy = busy
            self.run_btn.setEnabled(not busy)
            self.listen_btn.setEnabled(not busy)
            self.demo_btn.setEnabled(not busy)
            if busy:
                self._set_status_pill(state)

        # ---- Handlers ----

        def set_start_handler(self, fn: Callable[[], dict[str, Any]] | None, voice_available: bool | None = None) -> None:
            self.start_handler = fn
            if voice_available is not None:
                self.voice_available = voice_available
            self._update_mic_status_label()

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
                        "error_message": (
                            "Offline Whisper or microphone audio capture is not ready yet. "
                            "Use the Spotlight bar or Quick Pills while audio dependencies finish installing."
                        ),
                    },
                    run_executor=False,
                )
                return

            self._set_busy(True, "listening")
            self.transcript_lbl.setText("Listening... speak now")
            self.hero_hint_lbl.setText("Speak clearly after the glow pulses — recording stops automatically on silence.")
            self._write_terminal(
                "[MICROPHONE ACTIVE] Offline Whisper Listening...",
                "Speak your Linux command now (e.g. 'open firefox', 'what time is it', 'check disk space').\n"
                "Note: First voice command downloads/loads the local Whisper model (~140 MB) once.",
                "#22d3ee",
            )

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
            self.run_quick_command(raw)

        def run_quick_command(self, text: str) -> None:
            if self._is_busy:
                return
            self._set_busy(True, "pending")
            self.transcript_lbl.setText(f'"{text}"')
            self.hero_hint_lbl.setText("Running AI Classifier -> Security Validator -> Safe Executor...")
            self._write_terminal(f"$ {text}", "Processing through AI -> Security -> Executor...", "#38bdf8")

            def worker() -> None:
                try:
                    data = self.text_handler(text)
                except Exception as exc:
                    data = {
                        "text": text,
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

        # ---- Rendering, History, Confirmation ----

        def render(self, data: dict[str, Any], run_executor: bool = True, record_history: bool = True) -> dict[str, Any]:
            payload = dict(data or {})
            if run_executor and payload.get("status") == "pending":
                payload = execute(payload)

            self._current_data = payload
            self._update_inspector(payload)

            if record_history:
                self._append_history(payload)

            if self.tts_enabled:
                st = payload.get("status")
                intent = str(payload.get("intent") or "").replace("_", " ")
                if st == "executed":
                    speak_async(f"Executed {intent}")
                elif st == "blocked_security":
                    speak_async("Command blocked by security")
                elif st == "needs_confirmation":
                    speak_async("Confirmation required")
                elif st == "failed":
                    speak_async("Command failed")

            if payload.get("status") == "needs_confirmation":
                QTimer.singleShot(80, lambda p=dict(payload): self.ask_confirmation(p))
            return payload

        def _update_inspector(self, payload: dict[str, Any]) -> None:
            status = str(payload.get("status") or "ready")
            text = payload.get("text") or "—"
            intent = payload.get("intent") or "unknown"
            conf = payload.get("confidence")
            conf_val = float(conf) if isinstance(conf, (int, float)) and not isinstance(conf, bool) else 0.0
            err = payload.get("error_message")

            self.transcript_lbl.setText(f'"{text}"' if text != "—" else "Ready for your Linux command")
            pairs, cmd_output = format_entities_summary(payload.get("entities"))
            sec_badge, sec_detail, sec_key = derive_security_decision(payload)

            self.hero_hint_lbl.setText(sec_detail)
            self.sec_detail.setText(sec_detail)
            self.intent_lbl.setText(str(intent))
            pct = int(round(max(0.0, min(1.0, conf_val)) * 100))
            self.conf_lbl.setText(f"{pct}%")
            self.conf_bar.setValue(pct)
            self._set_entities_pills(pairs)
            self._style_sec_badge(sec_badge, sec_key)
            self._set_status_pill(status)

            if status == "executed":
                self._write_terminal(f"[EXECUTED]  {intent}", cmd_output or "Command completed successfully.", "#4ade80")
            elif status == "blocked_security":
                self._write_terminal(f"[BLOCKED BY SECURITY]  {intent}", friendly_error(err), "#fbbf24")
            elif status == "needs_confirmation":
                self._write_terminal(
                    f"[AWAITING CONFIRMATION]  {intent}",
                    "High-risk operation paused.\nReview the security confirmation dialog to Confirm or Cancel.",
                    "#fde047",
                )
            elif status == "cancelled":
                self._write_terminal(f"[CANCELLED]  {intent}", "Operation cancelled safely by user.", "#94a3b8")
            elif status == "failed":
                self._write_terminal(f"[FAILED]  {intent}", friendly_error(err), "#fb7185")
            else:
                self._write_terminal(f"[{status.upper()}]  {intent}", cmd_output or "—", "#cbd5e1")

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

            for k, lbl in self._stat_labels.items():
                lbl.setText(str(self.stats[k]))
            self.hist_title.setText(f"COMMAND HISTORY ({len(self.history)})")
            self._rebuild_history()

        def _rebuild_history(self) -> None:
            while self.hist_layout.count():
                item = self.hist_layout.takeAt(0)
                w = item.widget()
                if w is not None:
                    w.setParent(None)
                    w.deleteLater()

            if not self.history:
                empty = QLabel("No commands executed in this session yet.")
                empty.setObjectName("MutedText")
                empty.setAlignment(Qt.AlignCenter)
                empty.setStyleSheet("padding: 24px 0;")
                self.hist_layout.addWidget(empty)
                self.hist_layout.addStretch()
                return

            title_color = "#f8fafc" if self.theme_name == "dark" else "#0f172a"
            sub_color = "#94a3b8" if self.theme_name == "dark" else "#64748b"

            for item in self.history[:40]:
                data = item["data"]
                status = str(data.get("status") or "ready")
                c1, _, _ = STATE_PALETTES.get(status, STATE_PALETTES["ready"])

                row = QFrame()
                row.setObjectName("HistoryRow")
                row.setCursor(QCursor(Qt.PointingHandCursor))
                rl = QHBoxLayout(row)
                rl.setContentsMargins(10, 8, 10, 8)
                rl.setSpacing(10)

                bar = QFrame()
                bar.setFixedWidth(4)
                bar.setStyleSheet(f"background: {c1}; border-radius: 2px; border: none;")
                rl.addWidget(bar)

                col = QVBoxLayout()
                col.setSpacing(2)

                top = QHBoxLayout()
                txt = str(data.get("text") or "—")
                if len(txt) > 30:
                    txt = txt[:27] + "..."
                cmd_l = QLabel(txt)
                cmd_l.setStyleSheet(f"color: {title_color}; font-size: 9pt; font-weight: 700; background: transparent;")
                ts_l = QLabel(item["timestamp"])
                ts_l.setStyleSheet(f"color: {sub_color}; font-size: 8pt; background: transparent;")
                top.addWidget(cmd_l, 1)
                top.addWidget(ts_l)
                col.addLayout(top)

                bot = QHBoxLayout()
                int_l = QLabel(str(data.get("intent") or "unknown"))
                int_l.setStyleSheet(
                    f"color: {sub_color}; font-family: 'DejaVu Sans Mono', Consolas, monospace; font-size: 7.8pt; background: transparent;"
                )
                st_l = QLabel(STATUS_LABELS.get(status, status.upper()))
                st_l.setStyleSheet(f"color: {c1}; font-size: 7.5pt; font-weight: 800; background: transparent;")
                bot.addWidget(int_l)
                bot.addStretch()
                bot.addWidget(st_l)
                col.addLayout(bot)

                rl.addLayout(col, 1)

                def _make_click(d: dict[str, Any]):
                    def _handler(_ev: Any) -> None:
                        self._current_data = d
                        self._update_inspector(d)
                    return _handler

                row.mousePressEvent = _make_click(data)  # type: ignore[method-assign]
                self.hist_layout.addWidget(row)

            self.hist_layout.addStretch()

        def clear_history(self) -> None:
            self.history.clear()
            self.stats = {"total": 0, "executed": 0, "blocked": 0, "failed": 0}
            for k, lbl in self._stat_labels.items():
                lbl.setText("0")
            self.hist_title.setText("COMMAND HISTORY (0)")
            self._rebuild_history()

        def export_history(self) -> None:
            export_path = Path.home() / "voice_assistant_history.json"
            try:
                with open(export_path, "w", encoding="utf-8") as fh:
                    json.dump(self.history, fh, indent=2, ensure_ascii=False)
                self._write_terminal(
                    "[HISTORY EXPORTED]",
                    f"Saved {len(self.history)} command record(s) to:\n{export_path}",
                    "#4ade80",
                )
            except OSError as exc:
                self._write_terminal("[EXPORT FAILED]", str(exc), "#fb7185")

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
    """Connect the Voice Orb / Speak button to the live voice pipeline."""
    global _pending_start_handler, _pending_voice_available
    _pending_start_handler = fn
    _pending_voice_available = voice_available
    if _window_instance is not None:
        _window_instance.set_start_handler(fn, voice_available=voice_available)


def set_text_handler(fn: Callable[[str], dict[str, Any]]) -> None:
    """Connect the Spotlight bar & Quick Pills to the live text pipeline."""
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
