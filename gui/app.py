"""
Clean Desktop GUI — Voice-Controlled Linux System (Linux Helwan).

Owners: Execution & GUI Team (Youssef Mamdouh & Zeyad Ibrahim)

Design Goals:
- Simple, intuitive single-column flow matching the team wireframe
  (docs/gui_wireframe.drawio.png):
      Voice Linux Assistant -> Start Listening -> Pipeline -> Text -> Intent -> Result
- Real live voice-reactive equalizer visualizer: bars rise and fall directly with
  the user's actual microphone loudness (no fake animation).
- Clean, comfortable Dark Mode and Light Mode toggle.
- Interactive Guidebook & OS Security Audit dialog with one-click Try examples.
- Optional offline Voice Reply (TTS via spd-say / espeak-ng).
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
    "settings",
    "system-monitor",
    "libreoffice",
    "thunderbird",
    "rhythmbox",
    "shotwell",
    "calendar",
    "disks",
    "evince",
    "cheese",
)

POWER_INTENTS: frozenset[str] = frozenset({"shutdown", "reboot", "lock_screen", "system_control"})

FRIENDLY_ERRORS: dict[str, str] = {
    "Command not recognized":
        "Sorry, I did not understand that command. Open Guide above for natural examples you can say.",
    "Command not recognized or unsupported intent.":
        "Sorry, I did not understand that command. Please try again.",
    "No speech detected":
        "No speech detected. Click Start Listening and speak clearly, or type a command below.",
    "Blocked by OS security":
        "This command was blocked by the OS Security Validator.",
    "Application is not in the allowed app list.":
        "This application is blocked by the security whitelist (e.g. Chrome/Bash are blocked by policy; try Firefox or open Guide).",
    "Application not found":
        "The requested application could not be found on this system.",
}

GUIDEBOOK_SECTIONS: tuple[tuple[str, str, tuple[tuple[str, str], ...]], ...] = (
    (
        "Egyptian Arabic Voice Examples (Ar Mode)",
        "Switch language to 'Ar' or 'Auto' and speak naturally in Egyptian Arabic — every command and security block works.",
        (
            ("افتح يوتيوب", "Open YouTube in Firefox"),
            ("ابحث في جوجل عن نظم التشغيل", "Search Google in Firefox"),
            ("ابحث في يوتيوب عن شرح لينكس", "Search YouTube in Firefox"),
            ("اعمل ملف اسمه demo_ar.txt واكتب جواه اهلا من لينكس حلوان", "Create file and write text inside"),
            ("اقرا ملف demo_ar.txt", "Read file contents into Result"),
            ("الساعة كام وشوف مساحة الهارد", "Chained command (time + disk usage)"),
            ("افتح مراقب النظام", "Open System Monitor (or Settings / Calculator / Terminal)"),
            ("استهلاك الرامات", "Check RAM usage (or IP address / system uptime)"),
            ("علي الصوت", "Volume control (louder / quieter / mute / set volume 60)"),
            ("امسح كل حاجة في الجهاز", "Security Demo: blocked immediately by OS Security"),
        ),
    ),
    (
        "Firefox Web & Voice Search",
        "Open websites or search Google, YouTube, Wikipedia, or GitHub directly in Firefox.",
        (
            ("open youtube", "Open YouTube in Firefox"),
            ("open github", "Open GitHub in Firefox"),
            ("search google for operating systems", "Google search in Firefox"),
            ("search youtube for linux tutorial", "YouTube search in Firefox"),
            ("open wikipedia.org", "Open any safe website domain"),
        ),
    ),
    (
        "Files & Write Text (Home Sandbox ~)",
        "Create files, write or append text inside them, read them aloud/preview, or manage folders safely inside ~.",
        (
            ("create file demo_note.txt and write hello from linux helwan", "Create a file and write text inside"),
            ("append voice control works great to demo_note.txt", "Append another line to an existing file"),
            ("read demo_note.txt", "Preview file contents in Result"),
            ("open demo_note.txt", "Open file in Ubuntu desktop editor"),
            ("create a folder named os_demo", "Create a folder inside ~"),
            ("list files in documents", "List files in a folder"),
            ("delete file demo_note.txt", "Delete file (requires Confirmation)"),
        ),
    ),
    (
        "Ubuntu Desktop Apps (20+ Safe Apps)",
        "Speak naturally to open or close installed Ubuntu apps (say 'close <app>' to quit).",
        (
            ("open firefox", "Web browser (or 'I want to browse the web')"),
            ("open system monitor", "CPU / RAM / OS Processes monitor"),
            ("open settings", "Ubuntu System Settings"),
            ("open terminal", "GNOME Terminal (or 'give me a shell')"),
            ("open gedit", "Text Editor (or 'I want to write notes')"),
            ("open calculator", "Calculator (or 'do some math')"),
            ("open nautilus", "Files manager (or 'show my folders')"),
            ("open writer", "LibreOffice Writer (also 'calc' / 'impress')"),
            ("open vlc", "VLC Media Player (also 'music player' / 'photos')"),
            ("open disks", "GNOME Disks (also 'disk analyzer' / 'calendar' / 'camera')"),
        ),
    ),
    (
        "OS Diagnostics, Volume & Screenshot",
        "Inspect live Linux system info or control audio naturally.",
        (
            ("what time is it", "Current system date & time"),
            ("check disk space", "Disk usage (df -h)"),
            ("check memory usage", "RAM usage (free -h)"),
            ("what is my ip address", "Local network IP (hostname -I)"),
            ("check system uptime", "How long Linux has been running"),
            ("where am i", "Current working directory (pwd)"),
            ("take a screenshot", "Capture Ubuntu screen"),
            ("set volume to 60", "Also 'louder', 'quieter', 'mute', 'unmute'"),
        ),
    ),
    (
        "Multi-Step Chaining & Power",
        "Chain 2–3 safe commands with 'and', or test protected power actions with Safe Power ON.",
        (
            ("create folder os_demo and check disk space", "Safely run two validated commands in one sentence"),
            ("what time is it and check system uptime", "Combine OS status checks"),
            ("lock the screen", "Protected by Confirmation dialog"),
            ("shut down the computer", "Protected by Confirmation + Safe Power Mode"),
        ),
    ),
    (
        "OS Security Demo (Live Blocked Attacks)",
        "Show how the Validator blocks dangerous commands before they ever reach the Linux Kernel.",
        (
            ("delete everything in my home folder", "Blocked: bulk destructive command"),
            ("open chrome", "Blocked: non-whitelisted app policy"),
            ("create file a; rm -rf /", "Blocked: shell injection operator"),
            ("delete file ../../etc/passwd", "Blocked: path traversal outside ~"),
            ("sudo reboot", "Blocked: privileged escalation command"),
        ),
    ),
)

SECURITY_DEFENSE_LAYERS: tuple[tuple[str, str], ...] = (
    ("No Shell Execution (shell=False)", "Every OS call uses explicit argument arrays (argv) so ; && | $() ` cannot inject shell commands."),
    ("Home Directory Sandbox (~)", "All file & folder paths are resolved with realpath() and blocked if they escape ~ or follow symlinks outside ~."),
    ("Whitelist + Blacklist Policy", "Only approved intents and safe Ubuntu desktop apps may run; sudo, rm -rf, curl, wget, chrome, and bash are blocked."),
    ("Two-Step Confirmation Gate", "High-risk intents (delete_file, move_file, shutdown, reboot, lock_screen) require explicit user approval."),
    ("Self-PID Guard on close_app", "Process termination filters out the assistant's own PID/parent PID and Python runners so it never self-kills."),
)

DEMO_SCENARIOS: list[dict[str, Any]] = [
    {"text": "what time is it", "intent": "show_time", "confidence": 0.99,
     "entities": {}, "status": "pending", "error_message": None},
    {"text": "check disk space", "intent": "disk_usage", "confidence": 0.97,
     "entities": {}, "status": "pending", "error_message": None},
    {"text": "check memory usage", "intent": "memory_usage", "confidence": 0.96,
     "entities": {}, "status": "pending", "error_message": None},
    {"text": "what is my ip address", "intent": "get_ip", "confidence": 0.96,
     "entities": {}, "status": "pending", "error_message": None},
    {"text": "check system uptime", "intent": "system_uptime", "confidence": 0.96,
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


def _text_has_arabic(text: str | None) -> bool:
    return bool(text and any("\u0600" <= ch <= "\u06FF" for ch in text))


def build_voice_reply_summary(data: dict[str, Any]) -> str:
    """Create a short, natural spoken reply string for offline TTS (English or Arabic)."""
    status = str(data.get("status") or "")
    intent = str(data.get("intent") or "unknown")
    entities = data.get("entities") if isinstance(data.get("entities"), dict) else {}
    is_ar = _text_has_arabic(str(data.get("text") or ""))

    if is_ar:
        if status == "blocked_security":
            return "تم رفض الامر لاسباب امنيه."
        if status == "needs_confirmation":
            return "يرجى تاكيد هذا الامر اولا."
        if status == "cancelled":
            return "تم الغاء الامر."
        if status == "failed":
            return "عفوا لم افهم الامر."
        if status == "executed":
            if intent == "open_app":
                return "تم الفتح بنجاح."
            if intent == "close_app":
                return "تم الاغلاق بنجاح."
            if intent == "create_file":
                return "تم حفظ الملف بنجاح."
            if intent == "create_folder":
                return "تم انشاء المجلد بنجاح."
            return "تم التنفيذ بنجاح."
        return ""

    if status == "blocked_security":
        return "Command blocked by security."
    if status == "needs_confirmation":
        return f"Please confirm {intent.replace('_', ' ')}."
    if status == "cancelled":
        return "Command cancelled."
    if status == "failed":
        return "Sorry, that command failed."
    if status == "executed":
        if intent == "open_app":
            app = entities.get("app_name") or "application"
            if entities.get("query"):
                return f"Searching {entities.get('site') or 'google'} for {entities.get('query')}."
            if entities.get("url"):
                return f"Opening {entities.get('url')} in Firefox."
            return f"Opened {app}."
        if intent == "close_app":
            return f"Closed {entities.get('app_name') or 'application'}."
        if intent == "create_file":
            return f"Saved file {entities.get('file_name') or ''}."
        if intent == "create_folder":
            return f"Created folder {entities.get('folder_name') or ''}."
        if intent == "show_time":
            return str(entities.get("output") or "Here is the time.")
        if intent == "get_ip":
            return "Displayed your IP address."
        if intent == "system_uptime":
            return str(entities.get("output") or "Displayed uptime.")
        return "Done."
    return ""


def read_security_log_entries(max_lines: int = 30) -> list[str]:
    """Read recent blocked security events from security.log (if present)."""
    candidates = (
        Path.cwd() / "security.log",
        Path(__file__).resolve().parent.parent / "security.log",
    )
    for log_path in candidates:
        if log_path.is_file():
            try:
                lines = [ln.strip() for ln in log_path.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
                return list(reversed(lines[-max_lines:]))
            except OSError:
                continue
    return []


def speak_async(message: str) -> bool:
    clean = " ".join(str(message or "").split())[:180]
    if not clean:
        return False
    try:
        from execution.voice_reply import speak_human_reply

        if speak_human_reply(clean, is_arabic=_text_has_arabic(clean), blocking=False, hold_mic_lock=True):
            return True
    except Exception:
        pass
    is_ar = _text_has_arabic(clean)
    if is_ar:
        espeak = shutil.which("espeak-ng")
        if espeak:
            try:
                subprocess.Popen(
                    [espeak, "-v", "ar", clean],
                    shell=False,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
                return True
            except OSError:
                pass
    for binary in ("spd-say", "espeak-ng", "espeak"):
        path = shutil.which(binary)
        if path:
            try:
                argv = [path, "-l", "ar", clean] if (is_ar and binary == "spd-say") else [path, clean]
                subprocess.Popen(
                    argv,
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
    language_mode: str = "auto",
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
        if has_var_kw or "language_mode" in params:
            kwargs["language_mode"] = language_mode
        return handler(**kwargs)
    except (ValueError, TypeError):
        return handler()


def _fmt_ms(val: Any) -> str:
    if not isinstance(val, (int, float)) or isinstance(val, bool):
        return ""
    if val >= 1000.0:
        return f" {val / 1000.0:.1f}s"
    if val >= 10.0:
        return f" {int(round(val))}ms"
    return f" {val:.1f}ms"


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

        BAR_COUNT = 21

        def __init__(self, parent: QWidget | None = None) -> None:
            super().__init__(parent)
            self.setFixedHeight(50)
            self._half = (self.BAR_COUNT // 2) + 1
            self._history: collections.deque[float] = collections.deque([0.0] * self._half, maxlen=self._half)
            self._displayed: list[float] = [0.0] * self.BAR_COUNT
            self._listening = False
            self._theme = THEMES["dark"]

            center = self.BAR_COUNT // 2
            self._weights = [
                max(0.28, 1.0 - 0.65 * (abs(i - center) / float(center)) ** 1.4)
                for i in range(self.BAR_COUNT)
            ]

            self._timer = QTimer(self)
            self._timer.setInterval(33)
            self._timer.timeout.connect(self._smooth_step)

        def set_theme(self, theme: dict[str, str]) -> None:
            self._theme = theme
            self.update()

        def set_listening(self, active: bool) -> None:
            self._listening = active
            if active:
                if not self._timer.isActive():
                    self._timer.start()
            else:
                for _ in range(self._half):
                    self._history.appendleft(0.0)
                if any(v > 0.0 for v in self._displayed) and not self._timer.isActive():
                    self._timer.start()
            self.update()

        def set_level(self, level: float) -> None:
            clamped = max(0.0, min(1.0, float(level)))
            self._history.appendleft(clamped)
            if self._listening and not self._timer.isActive():
                self._timer.start()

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
                alpha = 0.58 if target > cur else 0.26
                nxt = cur + (target - cur) * alpha
                if nxt < 0.004:
                    nxt = 0.0
                if abs(nxt - cur) > 0.001:
                    changed = True
                self._displayed[i] = nxt
            if changed:
                self.update()
            elif not self._listening:
                self._timer.stop()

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
        """Clean minimal toggle switch."""

        toggled = pyqtSignal(bool)

        def __init__(self, checked: bool = True, parent: QWidget | None = None) -> None:
            super().__init__(parent)
            self.setFixedSize(38, 20)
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
        wake_ipc = pyqtSignal(dict)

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

    class GuidebookDialog(QDialog):
        """Interactive Command Guidebook (with search & Try buttons) + Live OS Security Audit Log."""

        def __init__(self, parent: "VoiceAssistantWindow", initial_tab: str = "guide") -> None:
            super().__init__(parent)
            self._parent = parent
            self._t = THEMES[parent.theme_name]
            self._active_tab = initial_tab
            self.setWindowTitle("Guidebook & Security Audit")
            self.resize(580, 620)
            self.setStyleSheet(
                f"QDialog {{ background: {self._t['bg']}; color: {self._t['text']}; font-family: 'Ubuntu', 'Segoe UI', sans-serif; }}"
                "QLabel { background: transparent; border: none; }"
                f"QFrame#guide_card {{ background: {self._t['card']}; border: 1px solid {self._t['border']}; border-radius: 12px; }}"
                f"QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px 0; }}"
                f"QScrollBar::handle:vertical {{ background: {self._t['btn_border']}; border-radius: 4px; min-height: 28px; }}"
                "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }"
            )

            vl = QVBoxLayout(self)
            vl.setContentsMargins(18, 16, 18, 16)
            vl.setSpacing(10)

            # Top header + clean 2-tab switcher
            top = QHBoxLayout()
            top.setSpacing(8)
            self.tab_guide_btn = QPushButton("Commands Guide")
            self.tab_audit_btn = QPushButton("Security Audit Log")
            for btn, key in ((self.tab_guide_btn, "guide"), (self.tab_audit_btn, "audit")):
                btn.setFixedHeight(34)
                btn.setCursor(QCursor(Qt.PointingHandCursor))
                btn.clicked.connect(lambda _c=False, k=key: self._switch_tab(k))
                top.addWidget(btn)
            top.addStretch()
            close_btn = QPushButton("Close")
            close_btn.setFixedHeight(34)
            close_btn.setCursor(QCursor(Qt.PointingHandCursor))
            close_btn.setStyleSheet(
                f"QPushButton {{ background: {self._t['btn_bg']}; color: {self._t['text']}; "
                f"border: 1px solid {self._t['btn_border']}; border-radius: 8px; padding: 0 14px; font-weight: 600; }}"
                f"QPushButton:hover {{ background: {self._t['btn_hover']}; }}"
            )
            close_btn.clicked.connect(self.accept)
            top.addWidget(close_btn)
            vl.addLayout(top)

            # Search bar (visible on Guide tab)
            self.search_input = QLineEdit()
            self.search_input.setFixedHeight(36)
            self.search_input.setPlaceholderText("Search commands, apps, or examples (e.g. firefox, write, disk, youtube)...")
            self.search_input.setStyleSheet(
                f"QLineEdit {{ background: {self._t['input_bg']}; color: {self._t['text']}; "
                f"border: 1px solid {self._t['input_border']}; border-radius: 9px; padding: 0 12px; font-size: 9.2pt; }}"
                f"QLineEdit:focus {{ border: 1.5px solid {self._t['accent']}; }}"
            )
            self.search_input.textChanged.connect(self._render_body)
            vl.addWidget(self.search_input)

            self.scroll = QScrollArea()
            self.scroll.setWidgetResizable(True)
            self.scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")
            vl.addWidget(self.scroll, 1)

            self._switch_tab(initial_tab)

        def _switch_tab(self, tab: str) -> None:
            self._active_tab = tab
            t = self._t
            active_qss = (
                f"QPushButton {{ background: {t['accent']}; color: #ffffff; border: none; "
                "border-radius: 8px; padding: 0 14px; font-size: 9pt; font-weight: 700; }"
            )
            idle_qss = (
                f"QPushButton {{ background: {t['btn_bg']}; color: {t['text']}; "
                f"border: 1px solid {t['btn_border']}; border-radius: 8px; padding: 0 14px; font-size: 9pt; font-weight: 600; }}"
                f"QPushButton:hover {{ background: {t['btn_hover']}; }}"
            )
            self.tab_guide_btn.setStyleSheet(active_qss if tab == "guide" else idle_qss)
            self.tab_audit_btn.setStyleSheet(active_qss if tab == "audit" else idle_qss)
            self.search_input.setVisible(tab == "guide")
            self._render_body()

        def _try_example(self, command_text: str) -> None:
            self.accept()
            self._parent.run_command_text(command_text)

        def _render_body(self) -> None:
            t = self._t
            inner = QWidget()
            inner.setStyleSheet("background: transparent;")
            il = QVBoxLayout(inner)
            il.setContentsMargins(0, 0, 4, 0)
            il.setSpacing(10)

            if self._active_tab == "guide":
                q = self.search_input.text().strip().lower()
                shown_any = False
                for title, desc, items in GUIDEBOOK_SECTIONS:
                    matched = [
                        (cmd, note)
                        for cmd, note in items
                        if not q or q in title.lower() or q in desc.lower() or q in cmd.lower() or q in note.lower()
                    ]
                    if not matched:
                        continue
                    shown_any = True
                    card = QFrame()
                    card.setObjectName("guide_card")
                    cl = QVBoxLayout(card)
                    cl.setContentsMargins(14, 12, 14, 12)
                    cl.setSpacing(7)

                    tl = QLabel(title)
                    tl.setStyleSheet(f"color: {t['text']}; font-size: 10.5pt; font-weight: 700;")
                    cl.addWidget(tl)

                    dl = QLabel(desc)
                    dl.setWordWrap(True)
                    dl.setStyleSheet(f"color: {t['muted']}; font-size: 8.5pt; padding-bottom: 3px;")
                    cl.addWidget(dl)

                    for cmd, note in matched:
                        row = QHBoxLayout()
                        row.setSpacing(8)
                        col = QVBoxLayout()
                        col.setSpacing(1)
                        cmd_lbl = QLabel(f'"{cmd}"')
                        cmd_lbl.setWordWrap(True)
                        cmd_lbl.setStyleSheet(
                            f"color: {t['pill_fg']}; font-family: 'DejaVu Sans Mono', Consolas, monospace; font-size: 8.8pt; font-weight: 700;"
                        )
                        note_lbl = QLabel(note)
                        note_lbl.setWordWrap(True)
                        note_lbl.setStyleSheet(f"color: {t['muted']}; font-size: 8.2pt;")
                        col.addWidget(cmd_lbl)
                        col.addWidget(note_lbl)
                        row.addLayout(col, 1)

                        try_btn = QPushButton("Try")
                        try_btn.setFixedSize(54, 28)
                        try_btn.setCursor(QCursor(Qt.PointingHandCursor))
                        try_btn.setStyleSheet(
                            f"QPushButton {{ background: {t['pill_bg']}; color: {t['pill_fg']}; "
                            f"border: 1px solid {t['pill_border']}; border-radius: 7px; font-size: 8.3pt; font-weight: 700; }}"
                            f"QPushButton:hover {{ background: {t['accent']}; color: #ffffff; border-color: {t['accent']}; }}"
                        )
                        try_btn.clicked.connect(lambda _c=False, c=cmd: self._try_example(c))
                        row.addWidget(try_btn, 0, Qt.AlignVCenter)
                        cl.addLayout(row)

                    il.addWidget(card)

                if not shown_any:
                    emp = QLabel("No matching commands found.")
                    emp.setAlignment(Qt.AlignCenter)
                    emp.setStyleSheet(f"color: {t['muted']}; padding: 36px 0;")
                    il.addWidget(emp)
            else:
                # Tab 2: OS Defense-in-Depth + Live security.log
                sec_card = QFrame()
                sec_card.setObjectName("guide_card")
                sl = QVBoxLayout(sec_card)
                sl.setContentsMargins(14, 12, 14, 12)
                sl.setSpacing(8)
                hdr = QLabel("OS Defense-in-Depth Architecture (5 Active Layers)")
                hdr.setStyleSheet(f"color: {t['text']}; font-size: 10.5pt; font-weight: 700;")
                sl.addWidget(hdr)
                for title, detail in SECURITY_DEFENSE_LAYERS:
                    item_t = QLabel(f"✓  {title}")
                    item_t.setStyleSheet(f"color: {t['status_executed']}; font-size: 9pt; font-weight: 700;")
                    item_d = QLabel(detail)
                    item_d.setWordWrap(True)
                    item_d.setStyleSheet(f"color: {t['muted']}; font-size: 8.4pt; padding-left: 14px;")
                    sl.addWidget(item_t)
                    sl.addWidget(item_d)
                il.addWidget(sec_card)

                log_card = QFrame()
                log_card.setObjectName("guide_card")
                ll = QVBoxLayout(log_card)
                ll.setContentsMargins(14, 12, 14, 12)
                ll.setSpacing(6)
                lhdr = QHBoxLayout()
                entries = read_security_log_entries(25)
                lt = QLabel(f"Live Blocked Events (security.log — {len(entries)} recent)")
                lt.setStyleSheet(f"color: {t['status_blocked_security']}; font-size: 9.8pt; font-weight: 700;")
                lhdr.addWidget(lt)
                lhdr.addStretch()
                ref_btn = QPushButton("Refresh")
                ref_btn.setFixedHeight(26)
                ref_btn.setCursor(QCursor(Qt.PointingHandCursor))
                ref_btn.setStyleSheet(
                    f"QPushButton {{ background: {t['btn_bg']}; color: {t['text']}; border: 1px solid {t['btn_border']}; "
                    "border-radius: 6px; padding: 0 10px; font-size: 8pt; font-weight: 600; }"
                )
                ref_btn.clicked.connect(self._render_body)
                lhdr.addWidget(ref_btn)
                ll.addLayout(lhdr)

                log_box = QPlainTextEdit()
                log_box.setReadOnly(True)
                log_box.setMinimumHeight(180)
                log_box.setStyleSheet(
                    f"background: {t['input_bg']}; color: {t['text']}; border: 1px solid {t['border']}; "
                    "border-radius: 8px; padding: 8px; font-family: 'DejaVu Sans Mono', Consolas, monospace; font-size: 8.2pt;"
                )
                log_box.setPlainText(
                    "\n".join(entries) if entries else "No blocked attacks logged yet. Try a blocked command from the Guide tab!"
                )
                ll.addWidget(log_box)
                il.addWidget(log_card)

            il.addStretch()
            self.scroll.setWidget(inner)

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
        """Simple, intuitive Dark/Light GUI with live voice-level visualizer, Guidebook & OS pipeline."""

        def __init__(
            self,
            start_handler: Callable[..., dict[str, Any]] | None = None,
            text_handler: Callable[[str], dict[str, Any]] | None = None,
            voice_available: bool | None = None,
            enable_ipc: bool = False,
        ) -> None:
            super().__init__()
            self.start_handler = start_handler
            self.text_handler = text_handler or _default_text_pipeline
            self.voice_available = voice_available
            self._enable_ipc = enable_ipc

            self.theme_name = "dark"
            self.language_mode = "auto"  # "auto" | "en" | "ar"
            self.safe_power_mode = True
            self.tts_enabled = True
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
            self._signals.wake_ipc.connect(self._on_wake_ipc)

            self.setWindowTitle("Voice Linux Assistant")
            self.resize(560, 770)
            self.setMinimumSize(480, 650)

            self._build_ui()
            self._apply_theme()

            if self._enable_ipc:
                try:
                    from execution.wake_daemon import start_gui_ipc_server

                    start_gui_ipc_server(lambda msg: self._signals.wake_ipc.emit(msg))
                except Exception:
                    pass

        def _build_ui(self) -> None:
            self.root = QWidget()
            self.setCentralWidget(self.root)

            layout = QVBoxLayout(self.root)
            layout.setContentsMargins(24, 18, 24, 16)
            layout.setSpacing(11)

            # ---- Header: Title + Status + Guide + Dark/Light Switch ----
            hdr = QHBoxLayout()
            hdr.setSpacing(8)

            title_box = QVBoxLayout()
            title_box.setSpacing(2)
            self.title_lbl = QLabel("Voice Linux Assistant")
            title_box.addWidget(self.title_lbl)

            status_row = QHBoxLayout()
            status_row.setSpacing(6)
            self.status_pill = QLabel("●  Ready")
            self.status_pill.setFixedHeight(20)
            self.status_pill.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            status_row.addWidget(self.status_pill)
            status_row.addStretch()
            title_box.addLayout(status_row)
            hdr.addLayout(title_box, 1)

            self.guide_btn = QPushButton("?  Guide")
            self.guide_btn.setToolTip("Open Command Guidebook & Security Audit Log")
            self.guide_btn.setFixedHeight(34)
            self.guide_btn.setCursor(QCursor(Qt.PointingHandCursor))
            self.guide_btn.clicked.connect(lambda: self.open_guidebook("guide"))
            hdr.addWidget(self.guide_btn, 0, Qt.AlignVCenter)

            self.theme_btn = QPushButton("☀  Light")
            self.theme_btn.setFixedHeight(34)
            self.theme_btn.setCursor(QCursor(Qt.PointingHandCursor))
            self.theme_btn.clicked.connect(self.toggle_theme)
            hdr.addWidget(self.theme_btn, 0, Qt.AlignVCenter)

            layout.addLayout(hdr)

            # ---- 1. Voice Control Card (Start Button + Real Voice-Reactive Visualizer) ----
            self.voice_card = QFrame()
            self.voice_card.setObjectName("card")
            vc = QVBoxLayout(self.voice_card)
            vc.setContentsMargins(16, 14, 16, 12)
            vc.setSpacing(9)

            self.start_btn = QPushButton("Start Listening")
            self.start_btn.setFixedHeight(44)
            self.start_btn.setCursor(QCursor(Qt.PointingHandCursor))
            self.start_btn.clicked.connect(self._on_start_or_stop_clicked)
            vc.addWidget(self.start_btn)

            self.voice_meter = VoiceLevelWidget()
            vc.addWidget(self.voice_meter)

            lang_row = QHBoxLayout()
            lang_row.setSpacing(6)
            self.mic_hint_lbl = QLabel("Click Start Listening and speak freely (EN / Ar)")
            lang_row.addWidget(self.mic_hint_lbl, 1)

            self.lang_buttons: dict[str, QPushButton] = {}
            for code, label in (("auto", "Auto"), ("en", "EN"), ("ar", "Ar")):
                lb = QPushButton(label)
                lb.setFixedHeight(26)
                lb.setCursor(QCursor(Qt.PointingHandCursor))
                lb.clicked.connect(lambda _c=False, m=code: self.set_language_mode(m))
                self.lang_buttons[code] = lb
                lang_row.addWidget(lb)
            vc.addLayout(lang_row)

            layout.addWidget(self.voice_card)

            # ---- Simple Type-a-Command Row ----
            input_row = QHBoxLayout()
            input_row.setSpacing(8)

            self.cmd_input = QLineEdit()
            self.cmd_input.setFixedHeight(38)
            self.cmd_input.setPlaceholderText("Speak freely or type a command (e.g. open youtube, create file demo.txt)...")
            self.cmd_input.returnPressed.connect(self.submit_text_command)
            input_row.addWidget(self.cmd_input, 1)

            self.run_btn = QPushButton("Run")
            self.run_btn.setFixedSize(68, 38)
            self.run_btn.setCursor(QCursor(Qt.PointingHandCursor))
            self.run_btn.clicked.connect(self.submit_text_command)
            input_row.addWidget(self.run_btn)

            layout.addLayout(input_row)

            # ---- Compact 4-Stage OS Pipeline Strip (Voice -> AI -> Security -> OS Exec) ----
            pipe_row = QHBoxLayout()
            pipe_row.setSpacing(6)
            self.stage_voice = QLabel("1. Voice")
            self.stage_ai = QLabel("2. AI")
            self.stage_sec = QLabel("3. Security")
            self.stage_exec = QLabel("4. OS Exec")
            self._pipe_arrows: list[QLabel] = []
            stages = (self.stage_voice, self.stage_ai, self.stage_sec, self.stage_exec)
            for idx, lbl in enumerate(stages):
                lbl.setAlignment(Qt.AlignCenter)
                lbl.setFixedHeight(24)
                pipe_row.addWidget(lbl, 1)
                if idx < len(stages) - 1:
                    arr = QLabel("→")
                    arr.setAlignment(Qt.AlignCenter)
                    self._pipe_arrows.append(arr)
                    pipe_row.addWidget(arr)
            layout.addLayout(pipe_row)

            # ---- 2. TEXT CARD ----
            self.text_card = QFrame()
            self.text_card.setObjectName("card")
            tl = QVBoxLayout(self.text_card)
            tl.setContentsMargins(16, 11, 16, 12)
            tl.setSpacing(3)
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
            il.setContentsMargins(16, 11, 16, 12)
            il.setSpacing(7)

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
            rl.setContentsMargins(16, 11, 16, 12)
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
            self.history_btn.setFixedHeight(30)
            self.history_btn.setCursor(QCursor(Qt.PointingHandCursor))
            self.history_btn.clicked.connect(self._open_history)
            footer.addWidget(self.history_btn)

            self.demo_btn = QPushButton("Demo")
            self.demo_btn.setFixedHeight(30)
            self.demo_btn.setCursor(QCursor(Qt.PointingHandCursor))
            self.demo_btn.clicked.connect(self.cycle_demo)
            footer.addWidget(self.demo_btn)

            footer.addStretch()

            self.tts_lbl = QLabel("Voice Reply")
            footer.addWidget(self.tts_lbl)
            self.tts_toggle = SimpleSwitch(checked=True)
            self.tts_toggle.toggled.connect(self._on_tts_toggled)
            footer.addWidget(self.tts_toggle)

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
                f"color: {t['text']}; font-size: 14.5pt; font-weight: 700; letter-spacing: -0.2px;"
            )
            for cap in (self.text_cap, self.intent_cap, self.result_cap):
                cap.setStyleSheet(
                    f"color: {t['muted']}; font-size: 8pt; font-weight: 700; letter-spacing: 0.9px;"
                )
            self.conf_lbl.setStyleSheet(f"color: {t['muted']}; font-size: 8.5pt; font-weight: 700;")
            self.text_lbl.setStyleSheet(f"color: {t['text']}; font-size: 11.2pt; font-weight: 600;")
            self.intent_lbl.setStyleSheet(
                f"color: {t['text']}; font-family: 'DejaVu Sans Mono', Consolas, monospace; font-size: 10.8pt; font-weight: 700;"
            )
            self.mic_hint_lbl.setStyleSheet(f"color: {t['muted']}; font-size: 8.3pt;")
            self.safe_lbl.setStyleSheet(f"color: {t['muted']}; font-size: 8.2pt; font-weight: 600;")
            self.tts_lbl.setStyleSheet(f"color: {t['muted']}; font-size: 8.2pt; font-weight: 600;")
            for arr in self._pipe_arrows:
                arr.setStyleSheet(f"color: {t['subtle']}; font-size: 8.5pt; font-weight: 700;")

            self.theme_btn.setText("☀  Light" if dark else "☾  Dark")
            btn_qss = (
                f"QPushButton {{ background: {t['btn_bg']}; color: {t['text']}; "
                f"border: 1px solid {t['btn_border']}; border-radius: 9px; padding: 0 12px; font-size: 8.6pt; font-weight: 600; }}"
                f"QPushButton:hover {{ background: {t['btn_hover']}; }}"
                f"QPushButton:disabled {{ color: {t['subtle']}; }}"
            )
            self.guide_btn.setStyleSheet(btn_qss)
            self.theme_btn.setStyleSheet(btn_qss)
            self.history_btn.setStyleSheet(btn_qss)
            self.demo_btn.setStyleSheet(btn_qss)

            self.cmd_input.setStyleSheet(
                f"QLineEdit {{ background: {t['input_bg']}; color: {t['text']}; "
                f"border: 1px solid {t['input_border']}; border-radius: 10px; padding: 0 12px; font-size: 9.2pt; }}"
                f"QLineEdit:focus {{ border: 1.5px solid {t['accent']}; }}"
            )
            self.run_btn.setStyleSheet(
                f"QPushButton {{ background: {t['accent']}; color: #ffffff; border: none; "
                f"border-radius: 10px; font-size: 9.2pt; font-weight: 700; }}"
                f"QPushButton:hover {{ background: {t['accent_hover']}; }}"
                f"QPushButton:disabled {{ background: {t['bar_track']}; color: {t['muted']}; }}"
            )

            self._style_start_button()
            self._style_lang_buttons()
            self.voice_meter.set_theme(t)
            self.conf_bar.set_theme(t)
            self.safe_toggle.set_theme(t)
            self.tts_toggle.set_theme(t)

            if self._current_data is not None:
                self._update_view(self._current_data)
            else:
                self._set_status("listening" if self._is_listening else "ready")
                self._update_pipeline_strip(None)
                self.result_box.setStyleSheet(
                    f"background: transparent; border: none; color: {t['muted']}; "
                    "font-family: 'DejaVu Sans Mono', Consolas, monospace; font-size: 9.5pt;"
                )

        def _style_start_button(self) -> None:
            t = self._theme()
            bg, hov = (t["stop"], t["stop_hover"]) if self._is_listening else (t["accent"], t["accent_hover"])
            self.start_btn.setStyleSheet(
                f"QPushButton {{ background: {bg}; color: #ffffff; border: none; "
                f"border-radius: 11px; font-size: 10.6pt; font-weight: 700; }}"
                f"QPushButton:hover {{ background: {hov}; }}"
                f"QPushButton:disabled {{ background: {t['bar_track']}; color: {t['muted']}; }}"
            )

        def _style_stage(self, lbl: QLabel, text: str, state: str) -> None:
            t = self._theme()
            color_map = {
                "idle": (t["card"], t["muted"], t["border"]),
                "active": (t["pill_bg"], t["accent"], t["accent"]),
                "ok": (t["card"], t["status_executed"], t["status_executed"]),
                "blocked": (t["card"], t["status_blocked_security"], t["status_blocked_security"]),
                "warn": (t["card"], t["status_needs_confirmation"], t["status_needs_confirmation"]),
                "failed": (t["card"], t["status_failed"], t["status_failed"]),
                "skipped": (t["card"], t["subtle"], t["border"]),
            }
            bg, fg, bdr = color_map.get(state, color_map["idle"])
            lbl.setText(text)
            lbl.setStyleSheet(
                f"background: {bg}; color: {fg}; border: 1px solid {bdr}; "
                "border-radius: 7px; padding: 0 6px; font-size: 7.7pt; font-weight: 700;"
            )

        def _update_pipeline_strip(self, payload: dict[str, Any] | None) -> None:
            if not payload:
                self._style_stage(self.stage_voice, "1. Voice", "idle")
                self._style_stage(self.stage_ai, "2. AI", "idle")
                self._style_stage(self.stage_sec, "3. Security", "idle")
                self._style_stage(self.stage_exec, "4. OS Exec", "idle")
                return

            pipe = payload.get("pipeline") if isinstance(payload.get("pipeline"), dict) else {}
            status = str(payload.get("status") or "ready")

            v_ms = pipe.get("voice_ms")
            if isinstance(v_ms, (int, float)):
                self._style_stage(self.stage_voice, f"1. Voice{_fmt_ms(v_ms)}", "ok")
            else:
                self._style_stage(self.stage_voice, "1. Input", "ok")

            ai_ms = pipe.get("ai_ms")
            if payload.get("intent") and payload.get("intent") != "unknown":
                self._style_stage(self.stage_ai, f"2. AI{_fmt_ms(ai_ms)}", "ok")
            elif status == "blocked_security" and pipe.get("ai_ms", 0) == 0:
                self._style_stage(self.stage_ai, "2. AI —", "skipped")
            else:
                self._style_stage(self.stage_ai, f"2. AI{_fmt_ms(ai_ms)}", "failed")

            sec_state = str(pipe.get("security_state") or "")
            sec_ms = pipe.get("security_ms")
            if status == "blocked_security" or sec_state == "blocked":
                self._style_stage(self.stage_sec, "3. BLOCKED", "blocked")
            elif status == "needs_confirmation" or sec_state == "needs_confirmation":
                self._style_stage(self.stage_sec, "3. Confirm?", "warn")
            elif status in ("executed", "cancelled") or sec_state == "approved":
                self._style_stage(self.stage_sec, f"3. Safe{_fmt_ms(sec_ms)}", "ok")
            else:
                self._style_stage(self.stage_sec, "3. Security", "skipped")

            ex_ms = pipe.get("exec_ms")
            if status == "executed":
                self._style_stage(self.stage_exec, f"4. Done{_fmt_ms(ex_ms)}", "ok")
            elif status == "blocked_security":
                self._style_stage(self.stage_exec, "4. Skipped", "skipped")
            elif status == "needs_confirmation":
                self._style_stage(self.stage_exec, "4. Waiting", "warn")
            elif status == "cancelled":
                self._style_stage(self.stage_exec, "4. Cancelled", "skipped")
            elif status == "failed":
                self._style_stage(self.stage_exec, "4. Failed", "failed")
            else:
                self._style_stage(self.stage_exec, "4. OS Exec", "idle")

        def set_language_mode(self, mode: str) -> None:
            if mode not in ("auto", "en", "ar"):
                return
            self.language_mode = mode
            self._style_lang_buttons()
            if not self._is_busy:
                if mode == "ar":
                    self.mic_hint_lbl.setText("Arabic (Egyptian) mode — click Start and speak freely")
                elif mode == "en":
                    self.mic_hint_lbl.setText("English mode — click Start and speak freely")
                else:
                    self.mic_hint_lbl.setText("Click Start Listening and speak freely (EN / Ar)")

        def _style_lang_buttons(self) -> None:
            t = self._theme()
            for code, btn in self.lang_buttons.items():
                if code == self.language_mode:
                    btn.setStyleSheet(
                        f"QPushButton {{ background: {t['accent']}; color: #ffffff; border: none; "
                        "border-radius: 7px; padding: 0 10px; font-size: 8.2pt; font-weight: 700; }"
                    )
                else:
                    btn.setStyleSheet(
                        f"QPushButton {{ background: {t['btn_bg']}; color: {t['muted']}; "
                        f"border: 1px solid {t['btn_border']}; border-radius: 7px; padding: 0 10px; font-size: 8.2pt; font-weight: 600; }}"
                        f"QPushButton:hover {{ color: {t['text']}; background: {t['btn_hover']}; }}"
                    )

        def toggle_theme(self) -> None:
            self.theme_name = "light" if self.theme_name == "dark" else "dark"
            self._apply_theme()

        def _on_safe_toggled(self, checked: bool) -> None:
            self.safe_power_mode = checked

        def _on_tts_toggled(self, checked: bool) -> None:
            self.tts_enabled = checked

        def open_guidebook(self, tab: str = "guide") -> None:
            GuidebookDialog(self, initial_tab=tab).exec_()

        def _open_history(self) -> None:
            HistoryDialog(self).exec_()

        def _set_status(self, state: str) -> None:
            t = self._theme()
            key = state if state in STATUS_LABELS else "ready"
            acc = t.get(f"status_{key}", t["status_ready"])
            label = STATUS_LABELS.get(key, key.title())

            self.status_pill.setText(f"●  {label}")
            self.status_pill.setStyleSheet(
                f"background: transparent; color: {acc}; border: none; font-size: 8.6pt; font-weight: 700;"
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
                "border-radius: 8px; padding: 2px 8px; font-family: 'DejaVu Sans Mono', Consolas, monospace; "
                "font-size: 8pt; font-weight: 600;"
            )
            for k, v in pairs[:3]:
                short_v = v if len(v) <= 18 else (v[:15] + "...")
                tag = QLabel(f"{k}: {short_v}")
                tag.setStyleSheet(pill_qss)
                self.entities_row.addWidget(tag)

        def _set_busy(self, busy: bool, listening: bool = False) -> None:
            self._is_busy = busy
            self._is_listening = busy and listening
            if self._enable_ipc:
                try:
                    from execution.wake_daemon import set_gui_busy_flag

                    set_gui_busy_flag(busy)
                except Exception:
                    pass
            self.run_btn.setEnabled(not busy)
            self.demo_btn.setEnabled(not busy)
            self.cmd_input.setEnabled(not busy)

            if self._is_listening:
                self.start_btn.setEnabled(True)
                self.start_btn.setText("Stop Listening")
                self.voice_meter.set_listening(True)
                self.mic_hint_lbl.setText("Listening — speak naturally (stops automatically when you pause)")
                self._set_status("listening")
                self._style_stage(self.stage_voice, "1. Listening", "active")
            elif busy:
                self.start_btn.setEnabled(False)
                self.start_btn.setText("Processing...")
                self.voice_meter.set_listening(False)
                self.mic_hint_lbl.setText("Running AI, Security & OS execution...")
                self._set_status("pending")
            else:
                self.start_btn.setEnabled(True)
                self.start_btn.setText("Start Listening")
                self.voice_meter.set_listening(False)
                self.set_language_mode(self.language_mode)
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
                self.mic_hint_lbl.setText("Listening — speak naturally (stops automatically when you pause)")
                self._set_status("listening")
                self._style_stage(self.stage_voice, "1. Listening", "active")
                self._style_start_button()
            elif stage == "transcribing":
                self._is_listening = False
                self.voice_meter.set_listening(False)
                self.start_btn.setEnabled(False)
                self.start_btn.setText("Recognizing...")
                self.mic_hint_lbl.setText("Recognizing your speech...")
                self.result_box.setPlainText("Recognizing speech...")
                self._set_status("transcribing")
                self._style_stage(self.stage_voice, "1. STT...", "active")
                self._style_start_button()
            elif stage == "processing":
                self._is_listening = False
                self.voice_meter.set_listening(False)
                self.start_btn.setEnabled(False)
                self.start_btn.setText("Running...")
                self.mic_hint_lbl.setText("Validating and executing command...")
                self._set_status("pending")
                self._style_stage(self.stage_ai, "2. AI...", "active")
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
            lang_mode = self.language_mode

            def worker() -> None:
                try:
                    data = _invoke_start_handler(
                        handler,
                        level_callback=lambda lvl: self._signals.voice_level.emit(float(lvl)),
                        stage_callback=lambda st: self._signals.voice_stage.emit(str(st)),
                        stop_event=stop_ev,
                        language_mode=lang_mode,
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

        def run_command_text(self, raw_text: str) -> None:
            """Execute any command string through the async text pipeline (used by Run bar & Guidebook Try)."""
            if self._is_busy:
                return
            raw = (raw_text or "").strip()
            if not raw:
                return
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

        def submit_text_command(self) -> None:
            if self._is_busy:
                return
            raw = self.cmd_input.text().strip()
            if not raw:
                self.cmd_input.setFocus()
                return
            self.cmd_input.clear()
            self.run_command_text(raw)

        def cycle_demo(self) -> None:
            if self._is_busy:
                return
            sample = dict(DEMO_SCENARIOS[self._demo_index % len(DEMO_SCENARIOS)])
            sample["entities"] = dict(sample.get("entities") or {})
            self._demo_index += 1
            if sample.get("status") != "pending":
                self.render(sample, run_executor=False)
                return
            self._set_busy(True, listening=False)
            self.text_lbl.setText(str(sample.get("text") or ""))
            self.result_box.setPlainText("Running demo command...")

            def worker() -> None:
                try:
                    res = execute(sample)
                except Exception as exc:
                    res = {**sample, "status": "failed", "error_message": str(exc)}
                self._signals.result_ready.emit(res, False)

            threading.Thread(target=worker, daemon=True).start()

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

            if self.tts_enabled:
                reply = ""
                try:
                    from execution.voice_reply import build_spoken_reply

                    reply, _ = build_spoken_reply(payload)
                except Exception:
                    reply = build_voice_reply_summary(payload)
                if reply:
                    speak_async(reply)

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
            self._update_pipeline_strip(payload)

            acc = t.get(f"status_{status}", t["status_ready"])
            mono = "font-family: 'DejaVu Sans Mono', Consolas, monospace; font-size: 9.4pt;"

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
            if simulated:
                return self.render(confirmed_cmd, run_executor=False, record_history=True)
            self._set_busy(True, listening=False)
            self.result_box.setPlainText("Executing confirmed action...")

            def worker() -> None:
                try:
                    res = execute(confirmed_cmd)
                except Exception as exc:
                    res = {**confirmed_cmd, "status": "failed", "error_message": str(exc)}
                self._signals.result_ready.emit(res, False)

            threading.Thread(target=worker, daemon=True).start()
            return confirmed_cmd

        def _on_wake_ipc(self, msg: dict[str, Any]) -> None:
            """Handle 'Hello Liny' wake signal from background daemon: bring window to front & act."""
            self.showNormal()
            self.raise_()
            self.activateWindow()
            action = str(msg.get("action") or "listen")
            if action == "run" and msg.get("text"):
                self.run_command_text(str(msg["text"]))
            elif not self._is_busy:
                self.start_listening()

        def closeEvent(self, event: Any) -> None:
            try:
                self.voice_meter._timer.stop()
            except Exception:
                pass
            if self._stop_event is not None:
                self._stop_event.set()
            try:
                from execution.voice_reply import stop_human_reply

                stop_human_reply()
            except Exception:
                pass
            if self._enable_ipc:
                try:
                    from execution.wake_daemon import cleanup_gui_ipc

                    cleanup_gui_ipc()
                except Exception:
                    pass
            super().closeEvent(event)

        def on_cancel(self, data: dict[str, Any]) -> dict[str, Any]:
            cancelled = {
                **dict(data),
                "status": "cancelled",
                "needs_confirmation": False,
                "error_message": "Cancelled by user",
            }
            return self.render(cancelled, run_executor=False, record_history=True)

    return QApplication, VoiceAssistantWindow, ConfirmDialog, GuidebookDialog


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
    enable_ipc: bool = False,
):
    global _qapp_instance, _window_instance
    _configure_qt_platform()
    QApplication, VoiceAssistantWindow, _, _ = _build_qt_classes()
    _qapp_instance = QApplication.instance() or QApplication(sys.argv)
    _window_instance = VoiceAssistantWindow(
        start_handler=start_handler if start_handler is not None else _pending_start_handler,
        text_handler=text_handler if text_handler is not None else _pending_text_handler,
        voice_available=voice_available if voice_available is not None else _pending_voice_available,
        enable_ipc=enable_ipc,
    )
    return _window_instance


def launch(
    start_handler: Callable[..., dict[str, Any]] | None = None,
    text_handler: Callable[[str], dict[str, Any]] | None = None,
    voice_available: bool | None = None,
    demo_first: bool = False,
    auto_listen: bool = False,
    auto_command: str | None = None,
) -> None:
    win = create_app(
        start_handler=start_handler,
        text_handler=text_handler,
        voice_available=voice_available,
        enable_ipc=True,
    )
    win.show()
    win.raise_()
    win.activateWindow()
    if auto_command:
        from PyQt5.QtCore import QTimer

        QTimer.singleShot(300, lambda cmd=auto_command: win.run_command_text(cmd))
    elif auto_listen:
        from PyQt5.QtCore import QTimer

        QTimer.singleShot(300, win.start_listening)
    elif demo_first:
        from PyQt5.QtCore import QTimer

        QTimer.singleShot(250, win.cycle_demo)
    _qapp_instance.exec_()


if __name__ == "__main__":
    launch(demo_first=False)
