"""
Modern Desktop GUI — Voice-Controlled Linux System (Linux Helwan).

Owners: Execution & GUI Team (Youssef Mamdouh & Zeyad Ibrahim)

Features:
- Contemporary Dark / Light theme dashboard built with pure Python tkinter + ttk
  (zero extra pip dependencies; works offline on Ubuntu 22.04 LTS, WSLg, and Windows).
- Voice Push-to-Talk ("Start Listening") running in a background thread so the UI
  never freezes, plus a Live Command Input bar and 1-click Quick Demo chips.
- 4-Stage Pipeline Inspector showing Recognized Text, AI Intent + Confidence Bar,
  Extracted Entities, Security Validator Verdict, and full multi-line Terminal Output.
- Interactive Command History Log (click any item to inspect its full details,
  export session history to JSON, or clear) and live Session Statistics.
- Modern modal Confirmation Dialog for high-risk commands (delete_file, move_file,
  shutdown, reboot, lock_screen, system_control) with Safe Power Mode guard for demos.
- Optional 100% offline Voice Feedback (TTS via spd-say / espeak-ng / espeak).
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
import tkinter as tk
from tkinter import ttk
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
        "No speech was detected. Speak clearly after clicking Start Listening, or type a command below.",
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
    ("Where Am I", "where am i"),
    ("List Files", "list files"),
    ("Create Demo", "create a folder named demo"),
    ("Open Firefox", "open firefox"),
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

THEMES: dict[str, dict[str, str]] = {
    "dark": {
        "bg": "#0b1120",
        "surface": "#111827",
        "card": "#1e293b",
        "card_alt": "#162032",
        "border": "#334155",
        "text": "#f8fafc",
        "text_secondary": "#cbd5e1",
        "text_muted": "#94a3b8",
        "input_bg": "#0f172a",
        "terminal_bg": "#020617",
        "terminal_fg": "#e2e8f0",
        "accent": "#3b82f6",
        "accent_hover": "#2563eb",
        "accent_soft": "#172554",
        "chip_bg": "#1e293b",
        "chip_hover": "#334155",
        "chip_fg": "#e2e8f0",
        "executed": "#22c55e",
        "executed_bg": "#052e16",
        "blocked_security": "#f59e0b",
        "blocked_security_bg": "#451a03",
        "needs_confirmation": "#eab308",
        "needs_confirmation_bg": "#422006",
        "failed": "#ef4444",
        "failed_bg": "#450a0a",
        "listening": "#06b6d4",
        "listening_bg": "#083344",
        "pending": "#38bdf8",
        "pending_bg": "#0c4a6e",
        "ready": "#38bdf8",
        "ready_bg": "#0f2942",
        "cancelled": "#94a3b8",
        "cancelled_bg": "#1e293b",
    },
    "light": {
        "bg": "#f1f5f9",
        "surface": "#ffffff",
        "card": "#ffffff",
        "card_alt": "#f8fafc",
        "border": "#cbd5e1",
        "text": "#0f172a",
        "text_secondary": "#334155",
        "text_muted": "#64748b",
        "input_bg": "#f8fafc",
        "terminal_bg": "#0f172a",
        "terminal_fg": "#e2e8f0",
        "accent": "#2563eb",
        "accent_hover": "#1d4ed8",
        "accent_soft": "#dbeafe",
        "chip_bg": "#e2e8f0",
        "chip_hover": "#cbd5e1",
        "chip_fg": "#1e293b",
        "executed": "#15803d",
        "executed_bg": "#dcfce7",
        "blocked_security": "#b45309",
        "blocked_security_bg": "#fef3c7",
        "needs_confirmation": "#a16207",
        "needs_confirmation_bg": "#fef9c3",
        "failed": "#b91c1c",
        "failed_bg": "#fee2e2",
        "listening": "#0e7490",
        "listening_bg": "#cffafe",
        "pending": "#1d4ed8",
        "pending_bg": "#dbeafe",
        "ready": "#0369a1",
        "ready_bg": "#e0f2fe",
        "cancelled": "#475569",
        "cancelled_bg": "#e2e8f0",
    },
}

STATUS_LABELS: dict[str, str] = {
    "ready": "READY",
    "listening": "LISTENING...",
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
    """
    Return ``(badge_label, detail_text, status_key)`` describing the security verdict
    for a command dictionary.
    """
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
    return "WAITING", "No command submitted yet.", "ready"


def format_entities_summary(entities: dict[str, Any] | None) -> tuple[list[tuple[str, str]], str | None]:
    """
    Separate command ``output`` from displayable parameter entities.
    Returns ``(list_of_key_value_pairs, output_text_or_none)``.
    """
    if not isinstance(entities, dict):
        return [], None
    clean = dict(entities)
    output = clean.pop("output", None)
    pairs = [(str(k), str(v)) for k, v in clean.items() if v is not None and str(v) != ""]
    return pairs, (str(output) if output is not None else None)


def build_confirmed_command(data: dict[str, Any], safe_power_mode: bool = True) -> tuple[dict[str, Any], bool]:
    """
    Prepare a confirmed command dictionary for execution.
    Returns ``(command_dict, simulated_power_flag)``.
    When ``safe_power_mode`` is True and the intent is a system power action
    (shutdown / reboot / lock_screen / system_control), returns a safe simulated
    executed payload so demo presenters never accidentally power off their laptop.
    """
    confirmed_cmd = dict(data)
    confirmed_cmd["confirmed"] = True
    confirmed_cmd["status"] = "pending"
    intent = str(confirmed_cmd.get("intent") or "").strip().lower()

    if safe_power_mode and intent in POWER_INTENTS:
        entities = dict(confirmed_cmd.get("entities") or {})
        entities["output"] = (
            f"[Safe Power Mode] Confirmed '{intent}' command successfully.\n"
            "Execution was simulated to protect your active demo session.\n"
            "Disable 'Safe Power' in the top bar to invoke the real Linux system command."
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
    """
    Optionally speak short status feedback 100% offline using standard Linux TTS tools
    (``spd-say``, ``espeak-ng``, or ``espeak``) with ``shell=False``.
    Returns True if a local TTS binary was invoked, False otherwise.
    """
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


def _pick_fonts() -> tuple[str, str]:
    if sys.platform.startswith("win"):
        return "Segoe UI", "Consolas"
    if sys.platform == "darwin":
        return "SF Pro Text", "Menlo"
    return "DejaVu Sans", "DejaVu Sans Mono"


def _default_text_pipeline(raw_text: str) -> dict[str, Any]:
    """Try using the full AI -> Security -> Executor pipeline, with a safe fallback."""
    try:
        from main import process_text_command

        return process_text_command(raw_text)
    except Exception:
        # Lightweight keyword fallback when scikit-learn isn't installed (e.g. Windows preview).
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
            ("open chrome", {"intent": "open_app", "confidence": 0.91, "entities": {"app_name": "chrome"}, "status": "pending"}),
            ("shut down", {"intent": "shutdown", "confidence": 0.99, "entities": {}, "status": "pending", "needs_confirmation": True}),
            ("shutdown", {"intent": "shutdown", "confidence": 0.99, "entities": {}, "status": "pending", "needs_confirmation": True}),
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
# Modern Dashboard GUI Application
# ---------------------------------------------------------------------------

class VoiceAssistantGUI:
    """Modern dark/light Tkinter desktop interface for the Voice-Controlled Linux System."""

    def __init__(
        self,
        root: tk.Tk | None = None,
        start_handler: Callable[[], dict[str, Any]] | None = None,
        text_handler: Callable[[str], dict[str, Any]] | None = None,
        voice_available: bool | None = None,
    ) -> None:
        self.root = root or tk.Tk()
        self.start_handler = start_handler
        self.text_handler = text_handler or _default_text_pipeline
        self.voice_available = voice_available

        self.theme_name = "dark"
        self.safe_power_mode = tk.BooleanVar(value=True)
        self.tts_enabled = tk.BooleanVar(value=False)

        self.ui_font, self.mono_font = _pick_fonts()
        self.history: list[dict[str, Any]] = []
        self.stats = {"total": 0, "executed": 0, "blocked": 0, "failed": 0}
        self._demo_index = 0
        self._is_busy = False
        self._pulse_step = 0
        self._pulse_job: str | None = None
        self._current_data: dict[str, Any] | None = None
        self._placeholder = 'Type a command & press Enter (e.g. "what time is it", "open firefox")...'
        self._placeholder_active = True

        self._setup_window()
        self._build_layout()
        self._apply_theme()
        self._render_welcome()

    def _t(self, key: str) -> str:
        return THEMES[self.theme_name][key]

    def _setup_window(self) -> None:
        self.root.title("Voice-Controlled Linux System — Team Linux Helwan")
        self.root.geometry("1140x750")
        self.root.minsize(920, 620)
        self.root.bind("<Control-l>", lambda _e: self.start_listening())

    def _style_hover(self, widget: tk.Button, normal_key: str, hover_key: str) -> None:
        widget.bind("<Enter>", lambda _e: widget.configure(bg=self._t(hover_key)) if widget["state"] != "disabled" else None)
        widget.bind("<Leave>", lambda _e: widget.configure(bg=self._t(normal_key)) if widget["state"] != "disabled" else None)

    def _build_layout(self) -> None:
        # ---- Top Header Bar ----
        self.header_frame = tk.Frame(self.root, height=68)
        self.header_frame.pack(fill="x", side="top")
        self.header_frame.pack_propagate(False)

        left_brand = tk.Frame(self.header_frame)
        left_brand.pack(side="left", padx=20, pady=12)
        self._brand_container = left_brand

        self.brand_badge = tk.Label(
            left_brand, text="VL", font=(self.ui_font, 12, "bold"), width=3, pady=4
        )
        self.brand_badge.pack(side="left", padx=(0, 12))

        title_col = tk.Frame(left_brand)
        title_col.pack(side="left")
        self._title_col = title_col

        self.title_lbl = tk.Label(
            title_col,
            text="Voice-Controlled Linux System",
            font=(self.ui_font, 14, "bold"),
            anchor="w",
        )
        self.title_lbl.pack(anchor="w")

        self.subtitle_lbl = tk.Label(
            title_col,
            text="Team Linux Helwan  •  Ubuntu 22.04 LTS  •  100% Offline Safe Layer",
            font=(self.ui_font, 9),
            anchor="w",
        )
        self.subtitle_lbl.pack(anchor="w")

        right_controls = tk.Frame(self.header_frame)
        right_controls.pack(side="right", padx=20, pady=12)
        self._header_right = right_controls

        self.status_pill = tk.Label(
            right_controls,
            text="● READY",
            font=(self.ui_font, 9, "bold"),
            padx=12,
            pady=5,
        )
        self.status_pill.pack(side="left", padx=(0, 12))

        self.tts_btn = tk.Button(
            right_controls,
            text="TTS: Off",
            command=self._toggle_tts,
            font=(self.ui_font, 9, "bold"),
            relief="flat",
            bd=0,
            padx=10,
            pady=5,
            cursor="hand2",
        )
        self.tts_btn.pack(side="left", padx=4)

        self.safe_power_btn = tk.Button(
            right_controls,
            text="Safe Power: On",
            command=self._toggle_safe_power,
            font=(self.ui_font, 9, "bold"),
            relief="flat",
            bd=0,
            padx=10,
            pady=5,
            cursor="hand2",
        )
        self.safe_power_btn.pack(side="left", padx=4)

        self.theme_btn = tk.Button(
            right_controls,
            text="Light Theme",
            command=self.toggle_theme,
            font=(self.ui_font, 9, "bold"),
            relief="flat",
            bd=0,
            padx=10,
            pady=5,
            cursor="hand2",
        )
        self.theme_btn.pack(side="left", padx=(4, 0))

        self.header_divider = tk.Frame(self.root, height=1)
        self.header_divider.pack(fill="x")

        # ---- Main 2-Column Content Area ----
        self.body = tk.Frame(self.root)
        self.body.pack(fill="both", expand=True, padx=18, pady=14)
        self.body.grid_columnconfigure(0, weight=13, uniform="cols")
        self.body.grid_columnconfigure(1, weight=8, uniform="cols")
        self.body.grid_rowconfigure(0, weight=1)

        self.left_col = tk.Frame(self.body)
        self.left_col.grid(row=0, column=0, sticky="nsew", padx=(0, 10))

        self.right_col = tk.Frame(self.body)
        self.right_col.grid(row=0, column=1, sticky="nsew", padx=(10, 0))

        self._build_left_column()
        self._build_right_column()

    def _make_card(self, parent: tk.Widget, title: str | None = None, right_text: str | None = None) -> tuple[tk.Frame, tk.Frame]:
        outer = tk.Frame(parent, highlightthickness=1)
        inner = tk.Frame(outer)
        inner.pack(fill="both", expand=True, padx=14, pady=12)

        if title:
            top = tk.Frame(inner)
            top.pack(fill="x", pady=(0, 8))
            lbl = tk.Label(top, text=title.upper(), font=(self.ui_font, 8, "bold"), anchor="w")
            lbl.pack(side="left")
            if right_text:
                rlbl = tk.Label(top, text=right_text, font=(self.ui_font, 8), anchor="e")
                rlbl.pack(side="right")
                self._muted_labels.append(rlbl)
            self._card_headers.append(top)
            self._muted_labels.append(lbl)

        self._cards.append((outer, inner))
        return outer, inner

    def _build_left_column(self) -> None:
        self._cards: list[tuple[tk.Frame, tk.Frame]] = []
        self._card_headers: list[tk.Frame] = []
        self._muted_labels: list[tk.Label] = []
        self._primary_labels: list[tk.Label] = []
        self._secondary_labels: list[tk.Label] = []
        self._chip_buttons: list[tk.Button] = []

        # 1. Command Control Card
        mode_note = "Mic Pipeline Connected" if self.start_handler else "Text & Demo Mode (Attach mic via main.py)"
        cmd_outer, cmd_inner = self._make_card(self.left_col, "Command Center", mode_note)
        cmd_outer.pack(fill="x", pady=(0, 12))
        self.mode_note_lbl = self._muted_labels[-2] if mode_note else None

        action_row = tk.Frame(cmd_inner)
        action_row.pack(fill="x", pady=(0, 10))
        self._action_row = action_row

        self.listen_btn = tk.Button(
            action_row,
            text="Start Listening",
            command=self.start_listening,
            font=(self.ui_font, 10, "bold"),
            relief="flat",
            bd=0,
            padx=18,
            pady=9,
            cursor="hand2",
        )
        self.listen_btn.pack(side="left", padx=(0, 8))
        self._style_hover(self.listen_btn, "accent", "accent_hover")

        self.input_box_frame = tk.Frame(action_row, highlightthickness=1)
        self.input_box_frame.pack(side="left", fill="x", expand=True, padx=(0, 8))

        self.cmd_entry = tk.Entry(
            self.input_box_frame,
            font=(self.ui_font, 10),
            relief="flat",
            bd=0,
        )
        self.cmd_entry.pack(fill="x", expand=True, padx=10, pady=8)
        self.cmd_entry.insert(0, self._placeholder)
        self.cmd_entry.bind("<FocusIn>", self._on_entry_focus_in)
        self.cmd_entry.bind("<FocusOut>", self._on_entry_focus_out)
        self.cmd_entry.bind("<Return>", lambda _e: self.submit_text_command())

        self.run_btn = tk.Button(
            action_row,
            text="Run",
            command=self.submit_text_command,
            font=(self.ui_font, 10, "bold"),
            relief="flat",
            bd=0,
            padx=16,
            pady=9,
            cursor="hand2",
        )
        self.run_btn.pack(side="left", padx=(0, 6))
        self._style_hover(self.run_btn, "accent", "accent_hover")

        self.demo_btn = tk.Button(
            action_row,
            text="Next Demo",
            command=self.cycle_demo,
            font=(self.ui_font, 9, "bold"),
            relief="flat",
            bd=0,
            padx=12,
            pady=9,
            cursor="hand2",
        )
        self.demo_btn.pack(side="left")
        self._style_hover(self.demo_btn, "chip_bg", "chip_hover")

        # Quick Command Chips (2 neat rows of 5)
        chips_wrap = tk.Frame(cmd_inner)
        chips_wrap.pack(fill="x")
        self._chips_wrap = chips_wrap

        for row_idx in range(2):
            row_frame = tk.Frame(chips_wrap)
            row_frame.pack(fill="x", pady=(0, 4 if row_idx == 0 else 0))
            self._card_headers.append(row_frame)
            slice_chips = QUICK_CHIPS[row_idx * 5 : (row_idx + 1) * 5]
            for label, cmd_text in slice_chips:
                chip = tk.Button(
                    row_frame,
                    text=label,
                    command=lambda c=cmd_text: self.run_quick_command(c),
                    font=(self.ui_font, 8, "bold"),
                    relief="flat",
                    bd=0,
                    padx=9,
                    pady=4,
                    cursor="hand2",
                )
                chip.pack(side="left", padx=(0, 6))
                self._style_hover(chip, "chip_bg", "chip_hover")
                self._chip_buttons.append(chip)

        # 2. 4-Stage Pipeline Cards (2x2 Grid)
        self.pipeline_grid = tk.Frame(self.left_col)
        self.pipeline_grid.pack(fill="x", pady=(0, 12))
        self.pipeline_grid.grid_columnconfigure(0, weight=1, uniform="pipe")
        self.pipeline_grid.grid_columnconfigure(1, weight=1, uniform="pipe")

        # Stage 1: Recognized Text
        s1_outer, s1_inner = self._make_card(self.pipeline_grid, "1. Recognized Command")
        s1_outer.grid(row=0, column=0, sticky="nsew", padx=(0, 6), pady=(0, 10))
        self.recognized_lbl = tk.Label(
            s1_inner,
            text="Ready for voice or text command...",
            font=(self.ui_font, 11, "bold"),
            anchor="w",
            justify="left",
            wraplength=290,
        )
        self.recognized_lbl.pack(fill="x", anchor="w")
        self._primary_labels.append(self.recognized_lbl)

        # Stage 2: AI Understanding (Intent + Confidence Bar)
        s2_outer, s2_inner = self._make_card(self.pipeline_grid, "2. AI Classification")
        s2_outer.grid(row=0, column=1, sticky="nsew", padx=(6, 0), pady=(0, 10))

        intent_row = tk.Frame(s2_inner)
        intent_row.pack(fill="x")
        self._card_headers.append(intent_row)

        self.intent_lbl = tk.Label(
            intent_row, text="—", font=(self.mono_font, 11, "bold"), anchor="w"
        )
        self.intent_lbl.pack(side="left")
        self._primary_labels.append(self.intent_lbl)

        self.conf_pct_lbl = tk.Label(
            intent_row, text="0%", font=(self.ui_font, 9, "bold"), anchor="e"
        )
        self.conf_pct_lbl.pack(side="right")
        self._muted_labels.append(self.conf_pct_lbl)

        self.conf_canvas = tk.Canvas(s2_inner, width=10, height=8, highlightthickness=0, bd=0)
        self.conf_canvas.pack(fill="x", pady=(8, 0))
        self._last_confidence = 0.0
        self.conf_canvas.bind("<Configure>", lambda _e: self._draw_confidence_bar(self._last_confidence))

        # Stage 3: Entities
        s3_outer, s3_inner = self._make_card(self.pipeline_grid, "3. Extracted Entities")
        s3_outer.grid(row=1, column=0, sticky="nsew", padx=(0, 6))
        self.entities_container = tk.Frame(s3_inner)
        self.entities_container.pack(fill="x", anchor="w")
        self._card_headers.append(self.entities_container)

        # Stage 4: Security Decision
        s4_outer, s4_inner = self._make_card(self.pipeline_grid, "4. Security Verdict")
        s4_outer.grid(row=1, column=1, sticky="nsew", padx=(6, 0))

        self.sec_badge_lbl = tk.Label(
            s4_inner,
            text="WAITING",
            font=(self.ui_font, 8, "bold"),
            padx=8,
            pady=3,
            anchor="w",
        )
        self.sec_badge_lbl.pack(anchor="w")

        self.sec_detail_lbl = tk.Label(
            s4_inner,
            text="All commands are validated before reaching Linux.",
            font=(self.ui_font, 9),
            anchor="w",
            justify="left",
            wraplength=290,
        )
        self.sec_detail_lbl.pack(fill="x", anchor="w", pady=(6, 0))
        self._secondary_labels.append(self.sec_detail_lbl)

        # 3. Execution Output Terminal Card (expands to fill remaining height)
        term_outer, term_inner = self._make_card(self.left_col)
        term_outer.pack(fill="both", expand=True)

        term_top = tk.Frame(term_inner)
        term_top.pack(fill="x", pady=(0, 8))
        self._card_headers.append(term_top)

        dots_lbl = tk.Label(term_top, text="● ● ●", font=(self.ui_font, 9), fg="#64748b")
        dots_lbl.pack(side="left", padx=(0, 8))
        self._muted_labels.append(dots_lbl)

        term_title = tk.Label(
            term_top,
            text="EXECUTION OUTPUT  (subprocess • shell=False)",
            font=(self.ui_font, 8, "bold"),
        )
        term_title.pack(side="left")
        self._muted_labels.append(term_title)

        self.clear_term_btn = tk.Button(
            term_top,
            text="Clear",
            command=self._clear_terminal,
            font=(self.ui_font, 8, "bold"),
            relief="flat",
            bd=0,
            padx=8,
            pady=2,
            cursor="hand2",
        )
        self.clear_term_btn.pack(side="right", padx=(4, 0))
        self._style_hover(self.clear_term_btn, "chip_bg", "chip_hover")

        self.copy_term_btn = tk.Button(
            term_top,
            text="Copy Output",
            command=self._copy_terminal,
            font=(self.ui_font, 8, "bold"),
            relief="flat",
            bd=0,
            padx=8,
            pady=2,
            cursor="hand2",
        )
        self.copy_term_btn.pack(side="right")
        self._style_hover(self.copy_term_btn, "chip_bg", "chip_hover")

        term_box = tk.Frame(term_inner)
        term_box.pack(fill="both", expand=True)
        self._term_box = term_box

        self.terminal_text = tk.Text(
            term_box,
            font=(self.mono_font, 10),
            relief="flat",
            bd=0,
            padx=12,
            pady=10,
            wrap="word",
            state="disabled",
            width=10,
            height=9,
        )
        term_scroll = ttk.Scrollbar(term_box, orient="vertical", command=self.terminal_text.yview)
        self.terminal_text.configure(yscrollcommand=term_scroll.set)
        self.terminal_text.pack(side="left", fill="both", expand=True)
        term_scroll.pack(side="right", fill="y")

        self.terminal_text.tag_configure("header", foreground="#38bdf8", font=(self.mono_font, 10, "bold"))
        self.terminal_text.tag_configure("executed", foreground="#4ade80")
        self.terminal_text.tag_configure("blocked", foreground="#fbbf24", font=(self.mono_font, 10, "bold"))
        self.terminal_text.tag_configure("failed", foreground="#f87171", font=(self.mono_font, 10, "bold"))
        self.terminal_text.tag_configure("confirm", foreground="#fde047", font=(self.mono_font, 10, "bold"))
        self.terminal_text.tag_configure("muted", foreground="#94a3b8")

    def _build_right_column(self) -> None:
        # 1. Session Stats Strip (4 mini counters)
        self.stats_frame = tk.Frame(self.right_col)
        self.stats_frame.pack(fill="x", pady=(0, 12))
        for i in range(4):
            self.stats_frame.grid_columnconfigure(i, weight=1, uniform="stats")

        self._stat_cards: list[tuple[tk.Frame, tk.Label, tk.Label, str]] = []
        stat_specs = [
            ("total", "TOTAL", "text"),
            ("executed", "EXECUTED", "executed"),
            ("blocked", "BLOCKED", "blocked_security"),
            ("failed", "FAILED", "failed"),
        ]
        self._stat_value_labels: dict[str, tk.Label] = {}
        for idx, (key, title, color_key) in enumerate(stat_specs):
            card = tk.Frame(self.stats_frame, highlightthickness=1)
            pad_l = 0 if idx == 0 else 4
            pad_r = 0 if idx == 3 else 4
            card.grid(row=0, column=idx, sticky="nsew", padx=(pad_l, pad_r))
            val_lbl = tk.Label(card, text="0", font=(self.ui_font, 15, "bold"))
            val_lbl.pack(pady=(8, 0))
            name_lbl = tk.Label(card, text=title, font=(self.ui_font, 7, "bold"))
            name_lbl.pack(pady=(0, 8))
            self._stat_value_labels[key] = val_lbl
            self._stat_cards.append((card, val_lbl, name_lbl, color_key))

        # 2. Command History Log Card
        hist_outer, hist_inner = self._make_card(self.right_col)
        hist_outer.pack(fill="both", expand=True, pady=(0, 12))

        hist_top = tk.Frame(hist_inner)
        hist_top.pack(fill="x", pady=(0, 8))
        self._card_headers.append(hist_top)

        self.hist_title_lbl = tk.Label(
            hist_top, text="COMMAND HISTORY (0)", font=(self.ui_font, 8, "bold")
        )
        self.hist_title_lbl.pack(side="left")
        self._muted_labels.append(self.hist_title_lbl)

        self.clear_hist_btn = tk.Button(
            hist_top,
            text="Clear",
            command=self.clear_history,
            font=(self.ui_font, 8, "bold"),
            relief="flat",
            bd=0,
            padx=8,
            pady=2,
            cursor="hand2",
        )
        self.clear_hist_btn.pack(side="right", padx=(4, 0))
        self._style_hover(self.clear_hist_btn, "chip_bg", "chip_hover")

        self.export_hist_btn = tk.Button(
            hist_top,
            text="Export JSON",
            command=self.export_history,
            font=(self.ui_font, 8, "bold"),
            relief="flat",
            bd=0,
            padx=8,
            pady=2,
            cursor="hand2",
        )
        self.export_hist_btn.pack(side="right")
        self._style_hover(self.export_hist_btn, "chip_bg", "chip_hover")

        hist_hint = tk.Label(
            hist_inner,
            text="Click any history entry to inspect its pipeline details & output.",
            font=(self.ui_font, 8),
            anchor="w",
        )
        hist_hint.pack(fill="x", pady=(0, 6))
        self._muted_labels.append(hist_hint)

        hist_list_wrap = tk.Frame(hist_inner)
        hist_list_wrap.pack(fill="both", expand=True)
        self._hist_list_wrap = hist_list_wrap

        self.hist_canvas = tk.Canvas(hist_list_wrap, width=10, height=10, highlightthickness=0, bd=0)
        hist_scroll = ttk.Scrollbar(hist_list_wrap, orient="vertical", command=self.hist_canvas.yview)
        self.hist_items_frame = tk.Frame(self.hist_canvas)

        self._hist_window_id = self.hist_canvas.create_window((0, 0), window=self.hist_items_frame, anchor="nw")
        self.hist_canvas.configure(yscrollcommand=hist_scroll.set)
        self.hist_canvas.pack(side="left", fill="both", expand=True)
        hist_scroll.pack(side="right", fill="y")

        self.hist_items_frame.bind(
            "<Configure>",
            lambda _e: self.hist_canvas.configure(scrollregion=self.hist_canvas.bbox("all")),
        )
        self.hist_canvas.bind(
            "<Configure>",
            lambda e: self.hist_canvas.itemconfigure(self._hist_window_id, width=e.width),
        )
        self.hist_canvas.bind(
            "<MouseWheel>",
            lambda e: self.hist_canvas.yview_scroll(int(-1 * (e.delta / 120)), "units"),
        )
        self.hist_canvas.bind("<Button-4>", lambda _e: self.hist_canvas.yview_scroll(-1, "units"))
        self.hist_canvas.bind("<Button-5>", lambda _e: self.hist_canvas.yview_scroll(1, "units"))

        # 3. Allowed Apps & Safety Reference Card
        safe_outer, safe_inner = self._make_card(self.right_col, "Security Whitelist & Guardrails")
        safe_outer.pack(fill="x")

        badges_row = tk.Frame(safe_inner)
        badges_row.pack(fill="x", pady=(0, 8))
        for col_i in range(3):
            badges_row.grid_columnconfigure(col_i, weight=1, uniform="apps")
        self._card_headers.append(badges_row)
        self._app_badge_labels: list[tk.Label] = []
        for idx, app_name in enumerate(ALLOWED_APP_BADGES):
            b = tk.Label(
                badges_row,
                text=app_name,
                font=(self.mono_font, 8, "bold"),
                padx=8,
                pady=4,
            )
            b.grid(row=idx // 3, column=idx % 3, sticky="ew", padx=(0 if idx % 3 == 0 else 4, 0), pady=(0, 4))
            self._app_badge_labels.append(b)

        self.guard_lbl = tk.Label(
            safe_inner,
            text="No shell=True  •  Confined to Home (~)  •  2-Step High-Risk Confirmation",
            font=(self.ui_font, 8),
            anchor="w",
            justify="left",
            wraplength=360,
        )
        self.guard_lbl.pack(fill="x")
        self._muted_labels.append(self.guard_lbl)

    # -----------------------------------------------------------------------
    # Theme & Visual Rendering
    # -----------------------------------------------------------------------

    def _apply_theme(self) -> None:
        bg = self._t("bg")
        surface = self._t("surface")
        card = self._t("card")
        border = self._t("border")
        text = self._t("text")
        sec_text = self._t("text_secondary")
        muted = self._t("text_muted")

        self.root.configure(bg=bg)
        self.header_frame.configure(bg=surface)
        self._brand_container.configure(bg=surface)
        self._title_col.configure(bg=surface)
        self._header_right.configure(bg=surface)
        self.header_divider.configure(bg=border)

        self.brand_badge.configure(bg=self._t("accent"), fg="#ffffff")
        self.title_lbl.configure(bg=surface, fg=text)
        self.subtitle_lbl.configure(bg=surface, fg=muted)

        self.body.configure(bg=bg)
        self.left_col.configure(bg=bg)
        self.right_col.configure(bg=bg)
        self.pipeline_grid.configure(bg=bg)
        self.stats_frame.configure(bg=bg)

        for outer, inner in self._cards:
            outer.configure(bg=card, highlightbackground=border, highlightcolor=border)
            inner.configure(bg=card)

        for hdr in self._card_headers:
            hdr.configure(bg=card)
        self._action_row.configure(bg=card)
        self._chips_wrap.configure(bg=card)
        self._term_box.configure(bg=self._t("terminal_bg"))
        self._hist_list_wrap.configure(bg=card)
        self.hist_canvas.configure(bg=card)
        self.hist_items_frame.configure(bg=card)

        for lbl in self._muted_labels:
            lbl.configure(bg=card, fg=muted)
        for lbl in self._primary_labels:
            lbl.configure(bg=card, fg=text)
        for lbl in self._secondary_labels:
            lbl.configure(bg=card, fg=sec_text)

        self.input_box_frame.configure(bg=self._t("input_bg"), highlightbackground=border, highlightcolor=self._t("accent"))
        self.cmd_entry.configure(
            bg=self._t("input_bg"),
            fg=muted if self._placeholder_active else text,
            insertbackground=text,
        )

        self.listen_btn.configure(bg=self._t("accent"), fg="#ffffff", activebackground=self._t("accent_hover"), activeforeground="#ffffff")
        self.run_btn.configure(bg=self._t("accent"), fg="#ffffff", activebackground=self._t("accent_hover"), activeforeground="#ffffff")

        for b in (self.demo_btn, self.clear_term_btn, self.copy_term_btn, self.clear_hist_btn, self.export_hist_btn):
            b.configure(bg=self._t("chip_bg"), fg=self._t("chip_fg"), activebackground=self._t("chip_hover"))

        for chip in self._chip_buttons:
            chip.configure(bg=self._t("chip_bg"), fg=self._t("chip_fg"), activebackground=self._t("chip_hover"))

        for b in (self.tts_btn, self.safe_power_btn, self.theme_btn):
            b.configure(bg=self._t("chip_bg"), fg=self._t("chip_fg"), activebackground=self._t("chip_hover"))
        self._refresh_header_toggles()

        self.terminal_text.configure(bg=self._t("terminal_bg"), fg=self._t("terminal_fg"))
        self.conf_canvas.configure(bg=card)

        for stat_card, val_lbl, name_lbl, color_key in self._stat_cards:
            stat_card.configure(bg=card, highlightbackground=border, highlightcolor=border)
            val_lbl.configure(bg=card, fg=self._t(color_key))
            name_lbl.configure(bg=card, fg=muted)

        for ab in self._app_badge_labels:
            ab.configure(bg=self._t("accent_soft"), fg=self._t("accent"))

        self._draw_confidence_bar(self._last_confidence)
        self._rebuild_history_widgets()
        if self._current_data is not None:
            self._update_inspector(self._current_data)
        else:
            self._set_status_pill("ready")
            self.sec_badge_lbl.configure(bg=self._t("ready_bg"), fg=self._t("ready"))

    def _refresh_header_toggles(self) -> None:
        if self.tts_enabled.get():
            self.tts_btn.configure(text="TTS: On", bg=self._t("executed_bg"), fg=self._t("executed"))
        else:
            self.tts_btn.configure(text="TTS: Off", bg=self._t("chip_bg"), fg=self._t("chip_fg"))

        if self.safe_power_mode.get():
            self.safe_power_btn.configure(text="Safe Power: On", bg=self._t("ready_bg"), fg=self._t("ready"))
        else:
            self.safe_power_btn.configure(text="Safe Power: Off", bg=self._t("blocked_security_bg"), fg=self._t("blocked_security"))

        self.theme_btn.configure(text="Light Theme" if self.theme_name == "dark" else "Dark Theme")

    def toggle_theme(self) -> None:
        self.theme_name = "light" if self.theme_name == "dark" else "dark"
        self._apply_theme()

    def _toggle_tts(self) -> None:
        self.tts_enabled.set(not self.tts_enabled.get())
        self._refresh_header_toggles()

    def _toggle_safe_power(self) -> None:
        self.safe_power_mode.set(not self.safe_power_mode.get())
        self._refresh_header_toggles()

    def _set_status_pill(self, status_key: str, custom_text: str | None = None) -> None:
        key = status_key if status_key in STATUS_LABELS else "ready"
        label = custom_text or f"● {STATUS_LABELS[key]}"
        fg = self._t(key)
        bg = self._t(f"{key}_bg")
        self.status_pill.configure(text=label, fg=fg, bg=bg)

    def _draw_confidence_bar(self, confidence: float) -> None:
        self._last_confidence = max(0.0, min(1.0, float(confidence or 0.0)))
        w = max(self.conf_canvas.winfo_width(), 180)
        h = 8
        self.conf_canvas.delete("all")
        self.conf_canvas.create_rectangle(0, 0, w, h, fill=self._t("border"), outline="")
        fill_w = int(w * self._last_confidence)
        if fill_w > 0:
            if self._last_confidence >= 0.75:
                bar_color = self._t("executed")
            elif self._last_confidence >= 0.40:
                bar_color = self._t("blocked_security")
            else:
                bar_color = self._t("failed")
            self.conf_canvas.create_rectangle(0, 0, fill_w, h, fill=bar_color, outline="")

    def _render_entities_chips(self, pairs: list[tuple[str, str]]) -> None:
        for child in self.entities_container.winfo_children():
            child.destroy()
        if not pairs:
            lbl = tk.Label(
                self.entities_container,
                text="No parameters extracted",
                font=(self.ui_font, 9),
                bg=self._t("card"),
                fg=self._t("text_muted"),
            )
            lbl.pack(anchor="w")
            return
        for key, val in pairs:
            pill = tk.Label(
                self.entities_container,
                text=f"{key}: {val}",
                font=(self.mono_font, 9, "bold"),
                bg=self._t("accent_soft"),
                fg=self._t("accent"),
                padx=8,
                pady=3,
            )
            pill.pack(side="left", padx=(0, 6), pady=2)

    def _write_terminal(self, header: str, body: str, tag: str) -> None:
        self.terminal_text.configure(state="normal")
        self.terminal_text.delete("1.0", "end")
        self.terminal_text.insert("end", header + "\n", "header")
        self.terminal_text.insert("end", "─" * 52 + "\n", "muted")
        self.terminal_text.insert("end", body + "\n", tag)
        self.terminal_text.configure(state="disabled")

    def _clear_terminal(self) -> None:
        self.terminal_text.configure(state="normal")
        self.terminal_text.delete("1.0", "end")
        self.terminal_text.configure(state="disabled")

    def _copy_terminal(self) -> None:
        content = self.terminal_text.get("1.0", "end").strip()
        if content:
            self.root.clipboard_clear()
            self.root.clipboard_append(content)
            self.copy_term_btn.configure(text="Copied!")
            self.root.after(1400, lambda: self.copy_term_btn.configure(text="Copy Output"))

    def _render_welcome(self) -> None:
        self._render_entities_chips([])
        self._write_terminal(
            "Voice-Controlled Linux System — Ready",
            "• Click 'Start Listening' (or Ctrl+L) to speak a command.\n"
            "• Or type any command in the bar above and press Enter.\n"
            "• Or click any Quick Command chip to test the full AI -> Security -> Execution pipeline.",
            "muted",
        )

    # -----------------------------------------------------------------------
    # Entry Placeholder & Input Handling
    # -----------------------------------------------------------------------

    def _on_entry_focus_in(self, _event: Any = None) -> None:
        if self._placeholder_active:
            self.cmd_entry.delete(0, "end")
            self.cmd_entry.configure(fg=self._t("text"))
            self._placeholder_active = False

    def _on_entry_focus_out(self, _event: Any = None) -> None:
        if not self.cmd_entry.get().strip():
            self._placeholder_active = True
            self.cmd_entry.delete(0, "end")
            self.cmd_entry.insert(0, self._placeholder)
            self.cmd_entry.configure(fg=self._t("text_muted"))

    def _set_busy(self, busy: bool, status_key: str = "listening", btn_text: str = "Listening...") -> None:
        self._is_busy = busy
        if busy:
            self.listen_btn.configure(state="disabled", text=btn_text)
            self.run_btn.configure(state="disabled")
            self._set_status_pill(status_key)
            if status_key == "listening":
                self._pulse_step = 0
                self._animate_listening()
        else:
            if self._pulse_job:
                try:
                    self.root.after_cancel(self._pulse_job)
                except Exception:
                    pass
                self._pulse_job = None
            self.listen_btn.configure(state="normal", text="Start Listening")
            self.run_btn.configure(state="normal")

    def _animate_listening(self) -> None:
        if not self._is_busy:
            return
        dots = "." * ((self._pulse_step % 3) + 1)
        self._pulse_step += 1
        self._set_status_pill("listening", f"● LISTENING{dots}")
        self._pulse_job = self.root.after(420, self._animate_listening)

    # -----------------------------------------------------------------------
    # Handlers & Pipeline Execution
    # -----------------------------------------------------------------------

    def set_start_handler(self, fn: Callable[[], dict[str, Any]] | None, voice_available: bool | None = None) -> None:
        self.start_handler = fn
        if voice_available is not None:
            self.voice_available = voice_available
        if self.mode_note_lbl is not None:
            if fn and self.voice_available is not False:
                self.mode_note_lbl.configure(text="Mic Pipeline Connected (Push-to-Talk)")
            elif fn and self.voice_available is False:
                self.mode_note_lbl.configure(text="Text Pipeline Active (Mic/Whisper optional)")
            else:
                self.mode_note_lbl.configure(text="Text & Demo Mode")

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
                        "Audio dependencies (sounddevice / openai-whisper) are not installed "
                        "in this Python environment. Use the Command Input bar or Quick Chips below."
                    ),
                },
                run_executor=False,
            )
            return

        self._set_busy(True, "listening", "Listening...")
        self._write_terminal(
            "Microphone Active",
            "Listening... Speak your Linux command clearly, then pause for silence detection.",
            "muted",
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
            self.root.after(0, lambda: self._finish_async(data, run_executor=False))

        threading.Thread(target=worker, daemon=True).start()

    def submit_text_command(self) -> None:
        if self._is_busy:
            return
        raw = "" if self._placeholder_active else self.cmd_entry.get().strip()
        if not raw:
            self.cmd_entry.focus_set()
            return
        self.cmd_entry.delete(0, "end")
        self.run_quick_command(raw)

    def run_quick_command(self, text: str) -> None:
        if self._is_busy:
            return
        self._set_busy(True, "pending", "Running...")
        self._write_terminal(f"$ {text}", "Running AI Classifier -> Security Validator -> Executor...", "muted")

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
            self.root.after(0, lambda: self._finish_async(data, run_executor=False))

        threading.Thread(target=worker, daemon=True).start()

    def cycle_demo(self) -> None:
        if self._is_busy:
            return
        sample = dict(DEMO_SCENARIOS[self._demo_index % len(DEMO_SCENARIOS)])
        sample["entities"] = dict(sample.get("entities") or {})
        self._demo_index += 1
        self.render(sample, run_executor=(sample.get("status") == "pending"))

    def _finish_async(self, data: dict[str, Any], run_executor: bool = False) -> None:
        self._set_busy(False)
        self.render(data, run_executor=run_executor)

    # -----------------------------------------------------------------------
    # Rendering, History & Confirmation Modal
    # -----------------------------------------------------------------------

    def render(self, data: dict[str, Any], run_executor: bool = True, record_history: bool = True) -> dict[str, Any]:
        payload = dict(data or {})
        if run_executor and payload.get("status") == "pending":
            payload = execute(payload)

        self._current_data = payload
        self._update_inspector(payload)

        if record_history:
            self._append_history(payload)

        if self.tts_enabled.get():
            status = payload.get("status")
            intent = payload.get("intent")
            if status == "executed":
                speak_async(f"Executed {str(intent).replace('_', ' ')}")
            elif status == "blocked_security":
                speak_async("Command blocked by security")
            elif status == "needs_confirmation":
                speak_async("Confirmation required")
            elif status == "failed":
                speak_async("Command failed")

        if payload.get("status") == "needs_confirmation":
            self.root.after(80, lambda p=dict(payload): self.ask_confirmation(p))

        return payload

    def _update_inspector(self, payload: dict[str, Any]) -> None:
        status = str(payload.get("status") or "ready")
        text = payload.get("text") or "—"
        intent = payload.get("intent") or "unknown"
        conf = payload.get("confidence")
        conf_val = float(conf) if isinstance(conf, (int, float)) and not isinstance(conf, bool) else 0.0
        err = payload.get("error_message")

        # 1. Recognized text (never wiped!)
        self.recognized_lbl.configure(text=f'"{text}"' if text != "—" else "—")

        # 2. Intent & confidence bar
        self.intent_lbl.configure(text=str(intent))
        self.conf_pct_lbl.configure(text=f"{conf_val:.0%}")
        self._draw_confidence_bar(conf_val)

        # 3. Entities chips + terminal output
        pairs, cmd_output = format_entities_summary(payload.get("entities"))
        self._render_entities_chips(pairs)

        # 4. Security decision card
        sec_badge, sec_detail, sec_key = derive_security_decision(payload)
        self.sec_badge_lbl.configure(
            text=sec_badge,
            fg=self._t(sec_key),
            bg=self._t(f"{sec_key}_bg"),
        )
        self.sec_detail_lbl.configure(text=sec_detail)

        # Top status pill & Terminal Output
        self._set_status_pill(status)
        if status == "executed":
            body = cmd_output if cmd_output else "Command completed successfully."
            self._write_terminal(f"[EXECUTED]  {intent}", body, "executed")
        elif status == "blocked_security":
            self._write_terminal(f"[BLOCKED BY SECURITY]  {intent}", friendly_error(err), "blocked")
        elif status == "needs_confirmation":
            self._write_terminal(
                f"[AWAITING CONFIRMATION]  {intent}",
                "High-risk operation paused.\nReview the confirmation dialog and choose Confirm or Cancel.",
                "confirm",
            )
        elif status == "cancelled":
            self._write_terminal(f"[CANCELLED]  {intent}", "Operation cancelled safely by user.", "muted")
        elif status == "failed":
            self._write_terminal(f"[FAILED]  {intent}", friendly_error(err), "failed")
        else:
            self._write_terminal(f"[{status.upper()}]  {intent}", cmd_output or "—", "muted")

    def _append_history(self, payload: dict[str, Any]) -> None:
        entry = {
            "timestamp": datetime.now().strftime("%H:%M:%S"),
            "data": dict(payload),
        }
        self.history.insert(0, entry)
        status = payload.get("status")
        self.stats["total"] += 1
        if status == "executed":
            self.stats["executed"] += 1
        elif status == "blocked_security":
            self.stats["blocked"] += 1
        elif status == "failed":
            self.stats["failed"] += 1

        self._refresh_stats()
        self._rebuild_history_widgets()

    def _refresh_stats(self) -> None:
        for key, lbl in self._stat_value_labels.items():
            lbl.configure(text=str(self.stats[key]))
        self.hist_title_lbl.configure(text=f"COMMAND HISTORY ({len(self.history)})")

    def _rebuild_history_widgets(self) -> None:
        for child in self.hist_items_frame.winfo_children():
            child.destroy()

        if not self.history:
            empty = tk.Label(
                self.hist_items_frame,
                text="No commands executed in this session yet.",
                font=(self.ui_font, 9),
                bg=self._t("card"),
                fg=self._t("text_muted"),
                pady=20,
            )
            empty.pack(fill="x")
            return

        for idx, item in enumerate(self.history[:50]):
            data = item["data"]
            status = str(data.get("status") or "ready")
            dot_color = self._t(status if status in STATUS_LABELS else "ready")
            row_bg = self._t("card_alt")

            row = tk.Frame(
                self.hist_items_frame,
                bg=row_bg,
                highlightthickness=1,
                highlightbackground=self._t("border"),
                cursor="hand2",
            )
            row.pack(fill="x", pady=(0, 6))

            top = tk.Frame(row, bg=row_bg)
            top.pack(fill="x", padx=10, pady=(6, 2))

            dot = tk.Label(top, text="●", fg=dot_color, bg=row_bg, font=(self.ui_font, 9))
            dot.pack(side="left", padx=(0, 6))

            txt_preview = str(data.get("text") or "—")
            if len(txt_preview) > 34:
                txt_preview = txt_preview[:31] + "..."
            cmd_lbl = tk.Label(top, text=txt_preview, fg=self._t("text"), bg=row_bg, font=(self.ui_font, 9, "bold"), anchor="w")
            cmd_lbl.pack(side="left", fill="x", expand=True)

            time_lbl = tk.Label(top, text=item["timestamp"], fg=self._t("text_muted"), bg=row_bg, font=(self.mono_font, 8))
            time_lbl.pack(side="right")

            bottom = tk.Frame(row, bg=row_bg)
            bottom.pack(fill="x", padx=10, pady=(0, 6))

            intent_lbl = tk.Label(
                bottom,
                text=str(data.get("intent") or "unknown"),
                fg=self._t("text_muted"),
                bg=row_bg,
                font=(self.mono_font, 8),
            )
            intent_lbl.pack(side="left")

            st_lbl = tk.Label(
                bottom,
                text=STATUS_LABELS.get(status, status.upper()),
                fg=dot_color,
                bg=row_bg,
                font=(self.ui_font, 7, "bold"),
            )
            st_lbl.pack(side="right")

            def _select(_e: Any = None, d: dict[str, Any] = data) -> None:
                self._current_data = d
                self._update_inspector(d)

            for w in (row, top, bottom, dot, cmd_lbl, time_lbl, intent_lbl, st_lbl):
                w.bind("<Button-1>", _select)

    def clear_history(self) -> None:
        self.history.clear()
        self.stats = {"total": 0, "executed": 0, "blocked": 0, "failed": 0}
        self._refresh_stats()
        self._rebuild_history_widgets()

    def export_history(self) -> None:
        export_path = Path.home() / "voice_assistant_history.json"
        try:
            with open(export_path, "w", encoding="utf-8") as fh:
                json.dump(self.history, fh, indent=2, ensure_ascii=False)
            self._write_terminal(
                "[HISTORY EXPORTED]",
                f"Saved {len(self.history)} command record(s) to:\n{export_path}",
                "executed",
            )
        except OSError as exc:
            self._write_terminal("[EXPORT FAILED]", str(exc), "failed")

    def on_confirm(self, data: dict[str, Any]) -> dict[str, Any]:
        confirmed_cmd, simulated = build_confirmed_command(data, safe_power_mode=self.safe_power_mode.get())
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

    def ask_confirmation(self, data: dict[str, Any]) -> None:
        win = tk.Toplevel(self.root)
        win.title("Confirmation Required — Security Gate")
        win.resizable(False, False)
        win.configure(bg=self._t("surface"))
        win.transient(self.root)
        win.grab_set()

        w, h = 440, 260
        rx = self.root.winfo_rootx() + max(0, (self.root.winfo_width() - w) // 2)
        ry = self.root.winfo_rooty() + max(0, (self.root.winfo_height() - h) // 2)
        win.geometry(f"{w}x{h}+{rx}+{ry}")

        stripe = tk.Frame(win, bg=self._t("needs_confirmation"), height=5)
        stripe.pack(fill="x")

        body = tk.Frame(win, bg=self._t("surface"))
        body.pack(fill="both", expand=True, padx=22, pady=16)

        tk.Label(
            body,
            text="HIGH-RISK COMMAND CONFIRMATION",
            font=(self.ui_font, 10, "bold"),
            bg=self._t("surface"),
            fg=self._t("needs_confirmation"),
            anchor="w",
        ).pack(fill="x")

        tk.Label(
            body,
            text=f'"{data.get("text") or "-"}"',
            font=(self.ui_font, 13, "bold"),
            bg=self._t("surface"),
            fg=self._t("text"),
            anchor="w",
            wraplength=390,
            justify="left",
        ).pack(fill="x", pady=(8, 4))

        intent = str(data.get("intent") or "unknown")
        pairs, _ = format_entities_summary(data.get("entities"))
        ent_str = ", ".join(f"{k}={v}" for k, v in pairs) if pairs else "none"
        tk.Label(
            body,
            text=f"Intent: {intent}   |   Parameters: {ent_str}",
            font=(self.mono_font, 9),
            bg=self._t("surface"),
            fg=self._t("text_muted"),
            anchor="w",
        ).pack(fill="x", pady=(0, 8))

        note_text = (
            "Safe Power Mode is ON — confirming will simulate this power command safely."
            if (self.safe_power_mode.get() and intent in POWER_INTENTS)
            else "This action modifies files or system state. Confirm only if intended."
        )
        tk.Label(
            body,
            text=note_text,
            font=(self.ui_font, 9),
            bg=self._t("surface"),
            fg=self._t("text_secondary"),
            anchor="w",
            wraplength=390,
            justify="left",
        ).pack(fill="x", pady=(0, 16))

        btn_row = tk.Frame(body, bg=self._t("surface"))
        btn_row.pack(fill="x", side="bottom")

        def _confirm(_e: Any = None) -> None:
            win.destroy()
            self.on_confirm(data)

        def _cancel(_e: Any = None) -> None:
            win.destroy()
            self.on_cancel(data)

        cancel_btn = tk.Button(
            btn_row,
            text="Cancel Safely",
            command=_cancel,
            font=(self.ui_font, 10, "bold"),
            bg=self._t("failed"),
            fg="#ffffff",
            relief="flat",
            bd=0,
            padx=16,
            pady=8,
            cursor="hand2",
        )
        cancel_btn.pack(side="right", padx=(8, 0))

        confirm_btn = tk.Button(
            btn_row,
            text="Confirm & Execute",
            command=_confirm,
            font=(self.ui_font, 10, "bold"),
            bg=self._t("executed"),
            fg="#ffffff",
            relief="flat",
            bd=0,
            padx=16,
            pady=8,
            cursor="hand2",
        )
        confirm_btn.pack(side="right")

        win.bind("<Escape>", _cancel)
        win.bind("<Return>", _confirm)
        win.protocol("WM_DELETE_WINDOW", _cancel)


# ---------------------------------------------------------------------------
# Module-level compatibility helpers (safe to import without a display)
# ---------------------------------------------------------------------------

_app_instance: VoiceAssistantGUI | None = None
_pending_start_handler: Callable[[], dict[str, Any]] | None = None
_pending_text_handler: Callable[[str], dict[str, Any]] | None = None
_pending_voice_available: bool | None = None


def set_start_handler(fn: Callable[[], dict[str, Any]] | None, voice_available: bool | None = None) -> None:
    """Connect the GUI Start Listening button to the live voice pipeline."""
    global _pending_start_handler, _pending_voice_available
    _pending_start_handler = fn
    _pending_voice_available = voice_available
    if _app_instance is not None:
        _app_instance.set_start_handler(fn, voice_available=voice_available)


def set_text_handler(fn: Callable[[str], dict[str, Any]]) -> None:
    """Connect the GUI text bar & quick chips to the live text pipeline."""
    global _pending_text_handler
    _pending_text_handler = fn
    if _app_instance is not None:
        _app_instance.set_text_handler(fn)


def create_app(
    start_handler: Callable[[], dict[str, Any]] | None = None,
    text_handler: Callable[[str], dict[str, Any]] | None = None,
    voice_available: bool | None = None,
) -> VoiceAssistantGUI:
    """Instantiate the Tkinter GUI window (only creates tk.Tk when explicitly called)."""
    global _app_instance
    _app_instance = VoiceAssistantGUI(
        start_handler=start_handler if start_handler is not None else _pending_start_handler,
        text_handler=text_handler if text_handler is not None else _pending_text_handler,
        voice_available=voice_available if voice_available is not None else _pending_voice_available,
    )
    return _app_instance


def launch(
    start_handler: Callable[[], dict[str, Any]] | None = None,
    text_handler: Callable[[str], dict[str, Any]] | None = None,
    voice_available: bool | None = None,
    demo_first: bool = False,
) -> None:
    """Create and run the desktop application event loop."""
    app = create_app(
        start_handler=start_handler,
        text_handler=text_handler,
        voice_available=voice_available,
    )
    if demo_first:
        app.root.after(200, app.cycle_demo)
    app.root.mainloop()


if __name__ == "__main__":
    launch(demo_first=False)
