"""
Siri-Style Voice-Reactive Dynamic Island Overlay — Voice-Controlled Linux System (Linux Helwan).

Owner: Execution & GUI Team (Youssef Mamdouh)

Behavior:
- Runs quietly in the background (hidden when idle, zero desktop clutter, <4% idle CPU).
- Listening passively with cached faster-whisper tiny.en (~0.55s, zero PyTorch) for:
  "Hey Liny" / "Hello Liny" / "Hey Linux" / "هالو ليني".
- The moment the wake word is heard:
  1. Drops smoothly from the top-center of the Ubuntu desktop as a sleek obsidian
     Dynamic Island pill (NO heavy full GUI window opens!).
  2. Plays a soft ascending Siri chime and reacts in real time to microphone loudness
     with a glowing Siri aurora orb + 17-bar live voice equalizer.
  3. Transcribes with HD Bilingual Auto/EN/Ar STT (with seamless offline Whisper
     fallback), validates through all 6 OS Security layers, executes safely, and
     displays a compact Executed / Blocked / Confirmation card inside the island.
  4. If a command is not understood (`failed`), keeps the island open and
     automatically listens again (up to 3 retries, or tap × to stop) so the user
     can immediately rephrase without repeating the wake word.
  5. Auto-glides away cleanly after displaying a completed/blocked result (hovering
     pauses dismiss, and a quick mic button lets the user speak again anytime).
- Pauses wake listening gracefully whenever the full GUI window owns the microphone.
- Headless-import safe: never instantiates QApplication on import so pytest stays clean.
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time
from typing import Any

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

ISLAND_SOCKET_PATH = "/tmp/voice_linux_island.sock"
ISLAND_PID_PATH = "/tmp/voice_linux_island.pid"
MAX_FAILED_RETRIES = 3

# Pill dimensions (width, height) per visual state
ISLAND_SIZES: dict[str, tuple[int, int]] = {
    "listening": (434, 60),
    "transcribing": (396, 60),
    "processing": (396, 60),
    "executed": (488, 96),
    "blocked_security": (508, 104),
    "failed": (516, 102),
    "cancelled": (404, 74),
    "needs_confirmation": (508, 134),
}

ISLAND_ACCENTS: dict[str, tuple[str, str]] = {
    "listening": ("#38bdf8", "#818cf8"),        # Siri cyan -> indigo
    "transcribing": ("#a78bfa", "#38bdf8"),     # violet -> cyan
    "processing": ("#a78bfa", "#60a5fa"),
    "executed": ("#22c55e", "#10b981"),         # emerald
    "blocked_security": ("#f59e0b", "#ef4444"), # amber -> red
    "failed": ("#f87171", "#ef4444"),
    "cancelled": ("#94a3b8", "#64748b"),
    "needs_confirmation": ("#f59e0b", "#eab308"),
}


# ---------------------------------------------------------------------------
# Pure helper functions (independently unit-testable without a display)
# ---------------------------------------------------------------------------

def island_geometry_for_state(
    state: str,
    screen_width: int = 1920,
    top_margin: int = 34,
) -> tuple[int, int, int, int]:
    """Compute centered top-notch (x, y, width, height) for a given Dynamic Island state."""
    w, h = ISLAND_SIZES.get(state, ISLAND_SIZES["listening"])
    x = max(8, (int(screen_width) - w) // 2)
    y = max(6, int(top_margin))
    return x, y, w, h


def compute_siri_bars(level: float, phase: float, bar_count: int = 17) -> list[float]:
    """
    Compute 17 symmetric Siri-style bar heights (0.06..1.0) strictly driven by real mic level.
    When mic is quiet (level <= 0.02), bars stay at calm minimal baseline dots.
    """
    lvl = max(0.0, min(1.0, float(level)))
    mid = (bar_count - 1) / 2.0
    bars: list[float] = []
    for i in range(bar_count):
        dist = abs(i - mid) / max(1.0, mid)
        bell = math.cos(dist * math.pi * 0.48) ** 1.45
        if lvl <= 0.025:
            bars.append(0.08 + 0.04 * bell)
        else:
            wave = 0.72 + 0.28 * math.sin(phase * 1.4 + i * 0.72)
            h = 0.12 + lvl * 0.88 * bell * wave
            bars.append(max(0.08, min(1.0, h)))
    return bars


def should_retry_island_listen(
    status: str,
    failed_count: int,
    max_retries: int = MAX_FAILED_RETRIES,
    silent: bool = False,
) -> bool:
    """
    Decide whether the Dynamic Island should stay open and automatically listen
    again after a command result so the user can rephrase without re-waking.
    Only retries on status == 'failed' up to max_retries consecutive attempts.
    """
    if silent:
        return False
    return str(status or "") == "failed" and 0 <= int(failed_count) < int(max_retries)


def format_island_result(data: dict[str, Any]) -> tuple[str, str, str]:
    """
    Extract concise (badge_title, headline, detail) strings for the compact Dynamic Island card.
    """
    status = str(data.get("status") or "failed")
    text = str(data.get("text") or "").strip()
    intent = str(data.get("intent") or "unknown")
    entities = data.get("entities") if isinstance(data.get("entities"), dict) else {}
    output = str(entities.get("output") or "").strip()
    err = str(data.get("error_message") or "").strip()

    if status == "executed":
        first_line = next((ln.strip() for ln in output.splitlines() if ln.strip()), "")
        if not first_line:
            first_line = f"Completed {intent.replace('_', ' ')}"
        if len(first_line) > 74:
            first_line = first_line[:71] + "..."
        return "Executed", first_line, (f'"{text}"' if text else intent)

    if status == "blocked_security":
        msg = err or "Blocked by OS Security Validator."
        if len(msg) > 84:
            msg = msg[:81] + "..."
        return "BLOCKED BY OS SECURITY", msg, (f'"{text}"' if text else "Security policy")

    if status == "needs_confirmation":
        prompt_text = text or intent.replace("_", " ")
        return "Confirmation Required", f'Allow "{prompt_text}"?', f"Protected OS action ({intent})"

    if status == "cancelled":
        return "Cancelled", "Action cancelled safely.", (f'"{text}"' if text else "")

    msg = err or "Didn't catch that. Say 'Hey Liny' to try again."
    if len(msg) > 78:
        msg = msg[:75] + "..."
    return "Not Understood", msg, (f'"{text}"' if text else "")


def send_island_ipc(payload: dict[str, Any]) -> bool:
    """Send a local Unix socket trigger to a running Dynamic Island overlay."""
    if not hasattr(socket, "AF_UNIX") or not Path(ISLAND_SOCKET_PATH).exists():
        return False
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(1.2)
            sock.connect(ISLAND_SOCKET_PATH)
            sock.sendall((json.dumps(payload) + "\n").encode("utf-8"))
        return True
    except OSError:
        return False


def _configure_island_qt_platform() -> None:
    """
    Prefer X11/Xwayland ('xcb') on Ubuntu GNOME so top-center overlay positioning
    (self.move) and frameless transparency work reliably above all desktop windows.
    """
    if os.environ.get("QT_QPA_PLATFORM"):
        return
    if os.environ.get("DISPLAY"):
        os.environ["QT_QPA_PLATFORM"] = "xcb"


# ---------------------------------------------------------------------------
# Lazy PyQt5 Dynamic Island Implementation (safe to import headlessly)
# ---------------------------------------------------------------------------

def _build_island_qt_classes():
    from PyQt5.QtCore import QEasingCurve, QPropertyAnimation, QRect, QRectF, Qt, QTimer, pyqtSignal
    from PyQt5.QtGui import (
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
        QHBoxLayout,
        QLabel,
        QPushButton,
        QVBoxLayout,
        QWidget,
    )

    class SiriOrbWidget(QWidget):
        """Compact glowing Siri-like aurora orb that pulses with real mic level or status color."""

        def __init__(self, parent: QWidget | None = None) -> None:
            super().__init__(parent)
            self.setFixedSize(36, 36)
            self._level = 0.0
            self._phase = 0.0
            self._state = "listening"
            self.setAttribute(Qt.WA_TransparentForMouseEvents)

        def set_visual(self, state: str, level: float, phase: float) -> None:
            self._state = state
            self._level = max(0.0, min(1.0, float(level)))
            self._phase = phase
            self.update()

        def paintEvent(self, _event: Any) -> None:
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing, True)
            cx, cy = self.width() / 2.0, self.height() / 2.0
            c1_hex, c2_hex = ISLAND_ACCENTS.get(self._state, ("#38bdf8", "#818cf8"))
            c1, c2 = QColor(c1_hex), QColor(c2_hex)

            pulse = 1.0
            if self._state == "listening":
                pulse = 0.88 + 0.24 * self._level
            elif self._state in ("transcribing", "processing"):
                pulse = 0.92 + 0.12 * math.sin(self._phase * 2.2)

            # Soft outer aurora halo
            halo_r = 16.5 * pulse
            halo = QRadialGradient(cx, cy, halo_r)
            glow_c = QColor(c1)
            glow_c.setAlpha(int(125 + 95 * self._level) if self._state == "listening" else 135)
            halo.setColorAt(0.0, glow_c)
            halo.setColorAt(0.55, QColor(c2.red(), c2.green(), c2.blue(), 65))
            halo.setColorAt(1.0, QColor(0, 0, 0, 0))
            p.setPen(Qt.NoPen)
            p.setBrush(halo)
            p.drawEllipse(QRectF(cx - halo_r, cy - halo_r, halo_r * 2, halo_r * 2))

            # Swirling inner Siri orb core
            core_r = 10.2 * (0.94 + 0.12 * self._level)
            ox = cx + math.cos(self._phase * 1.6) * 2.4
            oy = cy + math.sin(self._phase * 1.6) * 2.4
            grad = QRadialGradient(ox, oy, core_r * 1.4)
            grad.setColorAt(0.0, QColor("#ffffff"))
            grad.setColorAt(0.35, c1)
            grad.setColorAt(0.85, c2)
            grad.setColorAt(1.0, QColor(15, 23, 42, 220))
            p.setBrush(grad)
            p.drawEllipse(QRectF(cx - core_r, cy - core_r, core_r * 2, core_r * 2))

            # Status glyph for terminal states
            glyph = ""
            if self._state == "executed":
                glyph = "✓"
            elif self._state in ("blocked_security", "needs_confirmation"):
                glyph = "!"
            elif self._state == "failed":
                glyph = "×"
            if glyph:
                p.setPen(QColor("#ffffff"))
                f = QFont("DejaVu Sans", 11, QFont.Bold)
                p.setFont(f)
                p.drawText(QRectF(0, 0, self.width(), self.height()), Qt.AlignCenter, glyph)
            p.end()

    class SiriWaveWidget(QWidget):
        """17-bar voice-reactive Siri equalizer embedded inside the Dynamic Island."""

        def __init__(self, parent: QWidget | None = None) -> None:
            super().__init__(parent)
            self.setMinimumSize(148, 34)
            self.setFixedHeight(34)
            self._level = 0.0
            self._phase = 0.0
            self._state = "listening"
            self.setAttribute(Qt.WA_TransparentForMouseEvents)

        def set_visual(self, state: str, level: float, phase: float) -> None:
            self._state = state
            self._level = max(0.0, min(1.0, float(level)))
            self._phase = phase
            self.update()

        def paintEvent(self, _event: Any) -> None:
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing, True)
            p.setPen(Qt.NoPen)

            w, h = self.width(), self.height()
            count = 17
            eff_level = self._level if self._state == "listening" else 0.38
            bars = compute_siri_bars(eff_level, self._phase, bar_count=count)

            bar_w = 4.0
            gap = 4.2
            total_w = count * bar_w + (count - 1) * gap
            start_x = (w - total_w) / 2.0
            max_h = h - 6.0

            c1_hex, c2_hex = ISLAND_ACCENTS.get(self._state, ("#38bdf8", "#818cf8"))
            grad = QLinearGradient(start_x, 0, start_x + total_w, 0)
            grad.setColorAt(0.0, QColor(c2_hex))
            grad.setColorAt(0.5, QColor(c1_hex))
            grad.setColorAt(1.0, QColor("#34d399" if eff_level > 0.55 else c2_hex))

            for i, bh in enumerate(bars):
                px_h = max(4.0, bh * max_h)
                x = start_x + i * (bar_w + gap)
                y = (h - px_h) / 2.0
                if self._state == "listening" and self._level <= 0.025:
                    p.setBrush(QColor(148, 163, 184, 90))
                else:
                    p.setBrush(grad)
                p.drawRoundedRect(QRectF(x, y, bar_w, px_h), bar_w / 2.0, bar_w / 2.0)
            p.end()

    class DynamicIslandOverlay(QWidget):
        """
        Floating top-center Apple-style Dynamic Island assistant overlay for Ubuntu Desktop.
        """
        _sig_wake = pyqtSignal(dict)
        _sig_level = pyqtSignal(float)
        _sig_stage = pyqtSignal(str)
        _sig_done = pyqtSignal(dict)
        _sig_retry_listen = pyqtSignal()

        def __init__(self, language_mode: str = "auto") -> None:
            super().__init__()
            self._state = "listening"
            self._language_mode = language_mode
            self._voice_reply_enabled = True
            self._target_level = 0.0
            self._smooth_level = 0.0
            self._phase = 0.0
            self._is_busy = False
            self._retry_pending = False
            self._dismissed = False
            self._consecutive_failed = 0
            self._hovered = False
            self._pending_confirm: dict[str, Any] | None = None
            self._stop_event: threading.Event | None = None
            self._daemon_stop = threading.Event()
            self._geo_anim: QPropertyAnimation | None = None

            self.setWindowTitle("Liny Dynamic Island")
            self.setWindowFlags(
                Qt.FramelessWindowHint
                | Qt.WindowStaysOnTopHint
                | Qt.Tool
            )
            self.setAttribute(Qt.WA_TranslucentBackground, True)
            self.setAttribute(Qt.WA_ShowWithoutActivating, False)

            self._build_ui()

            # Smooth 30 FPS visual animation timer (runs ONLY while visible -> 0% idle CPU!)
            self._anim_timer = QTimer(self)
            self._anim_timer.setInterval(33)
            self._anim_timer.timeout.connect(self._tick_visuals)

            self._hide_timer = QTimer(self)
            self._hide_timer.setSingleShot(True)
            self._hide_timer.timeout.connect(self._auto_hide_if_idle)

            self._sig_wake.connect(self._handle_wake_event)
            self._sig_level.connect(self._on_mic_level)
            self._sig_stage.connect(self._on_stage)
            self._sig_done.connect(self._on_command_done)
            self._sig_retry_listen.connect(self._on_retry_listen)

            # Pre-position cleanly at top center and start hidden
            x, y, w, h = island_geometry_for_state("listening", self._screen_width())
            self.setGeometry(x, y, w, h)

        def _screen_width(self) -> int:
            scr = QApplication.primaryScreen()
            if scr is not None:
                return int(scr.geometry().width())
            return 1920

        def _build_ui(self) -> None:
            root = QVBoxLayout(self)
            root.setContentsMargins(16, 10, 14, 10)
            root.setSpacing(6)

            # Row 1: Always visible sleek top bar (Orb + Wave/Title + Controls)
            top_row = QHBoxLayout()
            top_row.setContentsMargins(0, 0, 0, 0)
            top_row.setSpacing(10)

            self.orb = SiriOrbWidget(self)
            top_row.addWidget(self.orb, 0, Qt.AlignVCenter)

            # Listening wave + status container
            self.wave_box = QWidget(self)
            wl = QHBoxLayout(self.wave_box)
            wl.setContentsMargins(0, 0, 0, 0)
            wl.setSpacing(8)
            self.wave = SiriWaveWidget(self.wave_box)
            self.status_lbl = QLabel("Listening...", self.wave_box)
            self.status_lbl.setStyleSheet("color: #e2e8f0; font-size: 9.8pt; font-weight: 600;")
            wl.addWidget(self.wave, 1)
            wl.addWidget(self.status_lbl, 0, Qt.AlignVCenter)
            top_row.addWidget(self.wave_box, 1)

            # Result text container (shown in Executed / Blocked / Failed / Confirmation)
            self.result_box = QWidget(self)
            rl = QVBoxLayout(self.result_box)
            rl.setContentsMargins(0, 0, 0, 0)
            rl.setSpacing(2)
            self.badge_lbl = QLabel("Executed", self.result_box)
            self.badge_lbl.setStyleSheet("color: #4ade80; font-size: 8.2pt; font-weight: 700; letter-spacing: 0.4px;")
            self.headline_lbl = QLabel("", self.result_box)
            self.headline_lbl.setWordWrap(True)
            self.headline_lbl.setStyleSheet("color: #f8fafc; font-size: 10pt; font-weight: 600;")
            self.detail_lbl = QLabel("", self.result_box)
            self.detail_lbl.setStyleSheet("color: #94a3b8; font-size: 8.3pt;")
            rl.addWidget(self.badge_lbl)
            rl.addWidget(self.headline_lbl)
            rl.addWidget(self.detail_lbl)
            self.result_box.setVisible(False)
            top_row.addWidget(self.result_box, 1)

            # Right mini controls: Mic + Language toggle + Voice reply + Open full GUI + Dismiss
            ctrl_col = QHBoxLayout()
            ctrl_col.setSpacing(5)

            self.mic_btn = QPushButton("🎤", self)
            self.mic_btn.setFixedSize(24, 24)
            self.mic_btn.setCursor(QCursor(Qt.PointingHandCursor))
            self.mic_btn.setToolTip("Speak a command now")
            self.mic_btn.setStyleSheet(
                "QPushButton { background: rgba(56,189,248,0.22); color: #7dd3fc; "
                "border: 1px solid rgba(56,189,248,0.45); border-radius: 12px; font-size: 8.6pt; }"
                "QPushButton:hover { background: rgba(56,189,248,0.45); color: #ffffff; }"
            )
            self.mic_btn.clicked.connect(self._on_mic_btn_clicked)
            ctrl_col.addWidget(self.mic_btn)

            self.lang_btn = QPushButton(self._lang_label(), self)
            self.lang_btn.setFixedSize(42, 24)
            self.lang_btn.setCursor(QCursor(Qt.PointingHandCursor))
            self.lang_btn.setToolTip("Switch speech language: Auto / EN / Ar")
            self.lang_btn.setStyleSheet(
                "QPushButton { background: rgba(59,130,246,0.22); color: #93c5fd; "
                "border: 1px solid rgba(96,165,250,0.45); border-radius: 12px; font-size: 8pt; font-weight: 700; }"
                "QPushButton:hover { background: rgba(59,130,246,0.42); color: #ffffff; }"
            )
            self.lang_btn.clicked.connect(self._cycle_language)
            ctrl_col.addWidget(self.lang_btn)

            self.voice_btn = QPushButton("🔊", self)
            self.voice_btn.setFixedSize(24, 24)
            self.voice_btn.setCursor(QCursor(Qt.PointingHandCursor))
            self.voice_btn.setToolTip("Toggle human voice reply (ElevenLabs / Neural TTS)")
            self.voice_btn.setStyleSheet(
                "QPushButton { background: rgba(16,185,129,0.22); color: #6ee7b7; "
                "border: 1px solid rgba(52,211,153,0.45); border-radius: 12px; font-size: 8.8pt; }"
                "QPushButton:hover { background: rgba(16,185,129,0.40); color: #ffffff; }"
            )
            self.voice_btn.clicked.connect(self._toggle_voice_reply)
            ctrl_col.addWidget(self.voice_btn)

            self.expand_btn = QPushButton("↗", self)
            self.expand_btn.setFixedSize(24, 24)
            self.expand_btn.setCursor(QCursor(Qt.PointingHandCursor))
            self.expand_btn.setToolTip("Open full Voice Linux Assistant window")
            self.expand_btn.setStyleSheet(
                "QPushButton { background: rgba(255,255,255,0.08); color: #cbd5e1; "
                "border: none; border-radius: 12px; font-size: 9pt; font-weight: 700; }"
                "QPushButton:hover { background: rgba(255,255,255,0.20); color: #ffffff; }"
            )
            self.expand_btn.clicked.connect(self._open_full_gui)
            ctrl_col.addWidget(self.expand_btn)

            self.close_btn = QPushButton("×", self)
            self.close_btn.setFixedSize(24, 24)
            self.close_btn.setCursor(QCursor(Qt.PointingHandCursor))
            self.close_btn.setToolTip("Dismiss")
            self.close_btn.setStyleSheet(
                "QPushButton { background: rgba(255,255,255,0.08); color: #cbd5e1; "
                "border: none; border-radius: 12px; font-size: 10pt; font-weight: 700; }"
                "QPushButton:hover { background: rgba(239,68,68,0.45); color: #ffffff; }"
            )
            self.close_btn.clicked.connect(self._dismiss_now)
            ctrl_col.addWidget(self.close_btn)

            top_row.addLayout(ctrl_col)
            root.addLayout(top_row)

            # Row 2: Inline Confirmation Buttons (ONLY shown when status == 'needs_confirmation')
            self.confirm_row = QWidget(self)
            cl = QHBoxLayout(self.confirm_row)
            cl.setContentsMargins(46, 2, 0, 0)
            cl.setSpacing(8)
            cl.addStretch(1)

            self.cancel_btn = QPushButton("Cancel", self.confirm_row)
            self.cancel_btn.setFixedSize(82, 28)
            self.cancel_btn.setCursor(QCursor(Qt.PointingHandCursor))
            self.cancel_btn.setStyleSheet(
                "QPushButton { background: rgba(148,163,184,0.18); color: #e2e8f0; "
                "border: 1px solid rgba(148,163,184,0.35); border-radius: 14px; font-size: 8.8pt; font-weight: 600; }"
                "QPushButton:hover { background: rgba(148,163,184,0.32); }"
            )
            self.cancel_btn.clicked.connect(self._on_cancel_clicked)

            self.confirm_btn = QPushButton("Confirm", self.confirm_row)
            self.confirm_btn.setFixedSize(92, 28)
            self.confirm_btn.setCursor(QCursor(Qt.PointingHandCursor))
            self.confirm_btn.setStyleSheet(
                "QPushButton { background: #2563eb; color: #ffffff; border: none; "
                "border-radius: 14px; font-size: 8.8pt; font-weight: 700; }"
                "QPushButton:hover { background: #1d4ed8; }"
            )
            self.confirm_btn.clicked.connect(self._on_confirm_clicked)

            cl.addWidget(self.cancel_btn)
            cl.addWidget(self.confirm_btn)
            self.confirm_row.setVisible(False)
            root.addWidget(self.confirm_row)

        def _lang_label(self) -> str:
            return {"auto": "Auto", "en": "EN", "ar": "Ar"}.get(self._language_mode, "Auto")

        def _cycle_language(self) -> None:
            order = ("auto", "en", "ar")
            idx = (order.index(self._language_mode) + 1) % len(order) if self._language_mode in order else 0
            self._language_mode = order[idx]
            self.lang_btn.setText(self._lang_label())

        def _toggle_voice_reply(self) -> None:
            self._voice_reply_enabled = not self._voice_reply_enabled
            if self._voice_reply_enabled:
                self.voice_btn.setText("🔊")
                self.voice_btn.setStyleSheet(
                    "QPushButton { background: rgba(16,185,129,0.22); color: #6ee7b7; "
                    "border: 1px solid rgba(52,211,153,0.45); border-radius: 12px; font-size: 8.8pt; }"
                    "QPushButton:hover { background: rgba(16,185,129,0.40); color: #ffffff; }"
                )
            else:
                self.voice_btn.setText("🔇")
                self.voice_btn.setStyleSheet(
                    "QPushButton { background: rgba(255,255,255,0.08); color: #94a3b8; "
                    "border: none; border-radius: 12px; font-size: 8.8pt; }"
                    "QPushButton:hover { background: rgba(255,255,255,0.18); color: #ffffff; }"
                )

        def _morph_to(self, state: str, animate: bool = True) -> None:
            self._state = state
            x, y, w, h = island_geometry_for_state(state, self._screen_width())
            target = QRect(x, y, w, h)
            if animate and self.isVisible():
                if self._geo_anim is not None:
                    self._geo_anim.stop()
                anim = QPropertyAnimation(self, b"geometry")
                anim.setDuration(220)
                anim.setStartValue(self.geometry())
                anim.setEndValue(target)
                anim.setEasingCurve(QEasingCurve.OutCubic)
                anim.start()
                self._geo_anim = anim
            else:
                self.setGeometry(target)
            self.update()

        def paintEvent(self, _event: Any) -> None:
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing, True)
            rect = QRectF(2.0, 2.0, self.width() - 4.0, self.height() - 4.0)
            radius = min(30.0, rect.height() / 2.0)

            path = QPainterPath()
            path.addRoundedRect(rect, radius, radius)

            # Deep obsidian Dynamic Island fill
            p.fillPath(path, QColor(9, 12, 20, 242))

            # Subtle Siri gradient luminous border
            c1_hex, c2_hex = ISLAND_ACCENTS.get(self._state, ("#38bdf8", "#818cf8"))
            grad = QLinearGradient(rect.left(), rect.top(), rect.right(), rect.bottom())
            c1, c2 = QColor(c1_hex), QColor(c2_hex)
            alpha = int(145 + 100 * self._smooth_level) if self._state == "listening" else 175
            c1.setAlpha(alpha)
            c2.setAlpha(alpha)
            grad.setColorAt(0.0, c1)
            grad.setColorAt(1.0, c2)
            pen = QPen(grad, 1.8)
            p.setPen(pen)
            p.drawPath(path)
            p.end()

        def enterEvent(self, _event: Any) -> None:
            self._hovered = True
            self._hide_timer.stop()

        def leaveEvent(self, _event: Any) -> None:
            self._hovered = False
            if (
                not self._is_busy
                and not self._retry_pending
                and self._pending_confirm is None
                and self.isVisible()
            ):
                self._hide_timer.start(2200)

        def _tick_visuals(self) -> None:
            self._phase += 0.20
            # Fast attack, smooth decay for silky real-time Siri bars
            if self._target_level > self._smooth_level:
                self._smooth_level = 0.55 * self._smooth_level + 0.45 * self._target_level
            else:
                self._smooth_level = 0.78 * self._smooth_level + 0.22 * self._target_level
            self.orb.set_visual(self._state, self._smooth_level, self._phase)
            self.wave.set_visual(self._state, self._smooth_level, self._phase)
            if self._state == "listening":
                self.update()

        def _show_island(self, state: str) -> None:
            self._hide_timer.stop()
            x, y, w, h = island_geometry_for_state(state, self._screen_width())
            if not self.isVisible():
                # Smooth drop-in animation from top screen edge
                self.setGeometry(x, -h + 10, w, h)
                self.show()
                self.raise_()
                self._morph_to(state, animate=True)
            else:
                self.raise_()
                self._morph_to(state, animate=True)
            if not self._anim_timer.isActive():
                self._anim_timer.start()

        def _dismiss_now(self) -> None:
            self._dismissed = True
            self._retry_pending = False
            self._consecutive_failed = 0
            if self._stop_event is not None:
                self._stop_event.set()
            self._pending_confirm = None
            self._hide_timer.stop()
            self._anim_timer.stop()
            self.hide()
            try:
                from execution.voice_reply import stop_human_reply
                stop_human_reply()
            except Exception:
                pass
            try:
                from execution.wake_daemon import set_gui_busy_flag
                set_gui_busy_flag(False)
            except Exception:
                pass

        def _auto_hide_if_idle(self) -> None:
            if (
                self._hovered
                or self._is_busy
                or self._retry_pending
                or self._pending_confirm is not None
            ):
                return
            self._anim_timer.stop()
            self.hide()

        def _on_mic_btn_clicked(self) -> None:
            """Let the user tap the mic button anytime to speak or rephrase immediately."""
            if self._is_busy:
                return
            try:
                from execution.voice_reply import stop_human_reply
                stop_human_reply()
            except Exception:
                pass
            self._dismissed = False
            self._retry_pending = False
            self._consecutive_failed = 0
            self._start_voice_in_island(is_retry=False)

        def _open_full_gui(self) -> None:
            """Launch the full Voice Linux Assistant desktop GUI on demand."""
            self._dismiss_now()
            try:
                from execution.wake_daemon import _launch_gui_subprocess
                _launch_gui_subprocess([])
            except Exception:
                pass

        # ---- Wake & Command Execution Flow ----

        def _handle_wake_event(self, payload: dict[str, Any]) -> None:
            if self._is_busy:
                return
            self._dismissed = False
            self._retry_pending = False
            self._consecutive_failed = 0
            action = str(payload.get("action") or "listen")
            if action == "demo_state":
                # Helper hook for visual verification / screenshots (silent)
                demo_res = payload.get("result")
                if isinstance(demo_res, dict):
                    self._on_command_done({**demo_res, "_silent": True})
                else:
                    self._enter_listening_visual(demo_level=float(payload.get("level", 0.62)))
                return
            if action == "demo_retry":
                # Visual verification helper for failed -> auto-retry listening card
                self._hide_timer.stop()
                self._pending_confirm = None
                self.confirm_row.setVisible(False)
                self.wave_box.setVisible(False)
                self.result_box.setVisible(True)
                self.badge_lbl.setText("NOT UNDERSTOOD • RETRY 1/3")
                self.badge_lbl.setStyleSheet("color: #f87171; font-size: 8.2pt; font-weight: 700; letter-spacing: 0.4px;")
                self.headline_lbl.setText("Listening again — speak now...")
                self.detail_lbl.setText(str(payload.get("detail") or "Rephrase your command — or tap ×"))
                self.detail_lbl.setVisible(True)
                self._show_island("failed")
                return

            if action == "run" and payload.get("text"):
                self._run_text_in_island(str(payload["text"]))
                return

            self._start_voice_in_island(is_retry=False)

        def _enter_listening_visual(self, demo_level: float = 0.0, status_text: str = "Listening...") -> None:
            self._pending_confirm = None
            self.result_box.setVisible(False)
            self.confirm_row.setVisible(False)
            self.wave_box.setVisible(True)
            self.status_lbl.setText(status_text)
            self._target_level = demo_level
            self._smooth_level = demo_level
            self._show_island("listening")

        def _start_voice_in_island(self, is_retry: bool = False) -> None:
            self._dismissed = False
            self._retry_pending = False
            self._is_busy = True
            self._stop_event = threading.Event()
            label = (
                f"Retry {self._consecutive_failed}/{MAX_FAILED_RETRIES}..."
                if is_retry and self._consecutive_failed > 0
                else "Listening..."
            )
            self._enter_listening_visual(demo_level=0.0, status_text=label)

            from execution.wake_daemon import set_gui_busy_flag
            set_gui_busy_flag(True)

            lang_mode = self._language_mode
            stop_ev = self._stop_event

            def _worker() -> None:
                try:
                    from main import voice_command_for_gui

                    res = voice_command_for_gui(
                        level_callback=lambda lvl: self._sig_level.emit(float(lvl)),
                        stage_callback=lambda st: self._sig_stage.emit(str(st)),
                        stop_event=stop_ev,
                        language_mode=lang_mode,
                    )
                except Exception as exc:
                    res = {
                        "text": "",
                        "intent": "unknown",
                        "confidence": 0.0,
                        "entities": {},
                        "status": "failed",
                        "error_message": str(exc),
                    }
                finally:
                    set_gui_busy_flag(False)
                self._sig_done.emit(res)

            threading.Thread(target=_worker, daemon=True).start()

        def _run_text_in_island(self, text: str) -> None:
            self._is_busy = True
            self._pending_confirm = None
            self.result_box.setVisible(False)
            self.confirm_row.setVisible(False)
            self.wave_box.setVisible(True)
            self.status_lbl.setText("Running...")
            self._show_island("processing")

            def _worker() -> None:
                try:
                    from main import process_text_command
                    res = process_text_command(text)
                except Exception as exc:
                    res = {"text": text, "intent": "unknown", "status": "failed", "error_message": str(exc), "entities": {}}
                self._sig_done.emit(res)

            threading.Thread(target=_worker, daemon=True).start()

        def _on_mic_level(self, lvl: float) -> None:
            self._target_level = max(0.0, min(1.0, float(lvl)))

        def _on_stage(self, stage: str) -> None:
            if stage == "listening":
                self.status_lbl.setText("Listening...")
                self._morph_to("listening")
            elif stage == "transcribing":
                self._target_level = 0.0
                self.status_lbl.setText("Thinking...")
                self._morph_to("transcribing")
            elif stage == "processing":
                self.status_lbl.setText("Running...")
                self._morph_to("processing")

        def _on_command_done(self, data: dict[str, Any]) -> None:
            self._is_busy = False
            self._target_level = 0.0
            if self._dismissed:
                self._retry_pending = False
                self._consecutive_failed = 0
                return

            status = str(data.get("status") or "failed")
            silent = bool(data.get("_silent"))
            badge, headline, detail = format_island_result(data)

            # Continuous Retry-Listening on 'failed': keep Dynamic Island open & listen again
            # so the user can smoothly rephrase without repeating "Hey Liny"!
            if should_retry_island_listen(status, self._consecutive_failed, MAX_FAILED_RETRIES, silent=silent):
                self._consecutive_failed += 1
                self._pending_confirm = None
                self.confirm_row.setVisible(False)
                self.wave_box.setVisible(False)
                self.result_box.setVisible(True)
                self._hide_timer.stop()

                c1_hex, _ = ISLAND_ACCENTS["failed"]
                self.badge_lbl.setText(f"NOT UNDERSTOOD • RETRY {self._consecutive_failed}/{MAX_FAILED_RETRIES}")
                self.badge_lbl.setStyleSheet(f"color: {c1_hex}; font-size: 8.2pt; font-weight: 700; letter-spacing: 0.4px;")
                self.headline_lbl.setText("Listening again — speak now...")
                heard_txt = str(data.get("text") or "").strip()
                if len(heard_txt) > 26:
                    heard_txt = heard_txt[:23] + "..."
                retry_detail = f'Heard "{heard_txt}" — rephrase or ×' if heard_txt else "Rephrase your command — or tap ×"
                self.detail_lbl.setText(retry_detail)
                self.detail_lbl.setVisible(True)
                self._show_island("failed")
                self._schedule_retry_listen(data)
                return

            # Terminal state (executed / blocked_security / needs_confirmation / cancelled / retries exhausted)
            self._consecutive_failed = 0
            self._retry_pending = False

            if status == "failed" and not silent:
                headline = "Didn't catch that. Say 'Hey Liny' or tap 🎤."

            c1_hex, _ = ISLAND_ACCENTS.get(status, ("#38bdf8", "#818cf8"))
            self.badge_lbl.setText(badge.upper())
            self.badge_lbl.setStyleSheet(f"color: {c1_hex}; font-size: 8.2pt; font-weight: 700; letter-spacing: 0.4px;")
            self.headline_lbl.setText(headline)
            self.detail_lbl.setText(detail)
            self.detail_lbl.setVisible(bool(detail))

            self.wave_box.setVisible(False)
            self.result_box.setVisible(True)

            if status == "needs_confirmation":
                self._pending_confirm = dict(data)
                self.confirm_row.setVisible(True)
                self._show_island("needs_confirmation")
                self._speak_result_if_enabled(data)
                return

            self._pending_confirm = None
            self.confirm_row.setVisible(False)
            self._show_island(status if status in ISLAND_SIZES else "failed")
            self._speak_result_if_enabled(data)

            # Auto-dismiss smoothly after showing feedback
            dismiss_ms = 4800 if status == "blocked_security" else 3600
            if not self._hovered:
                self._hide_timer.start(dismiss_ms)

        def _schedule_retry_listen(self, failed_data: dict[str, Any]) -> None:
            """Wait for voice reply (if enabled) + brief buffer, then automatically reopen the mic."""
            self._retry_pending = True
            try:
                from execution.wake_daemon import set_gui_busy_flag
                set_gui_busy_flag(True)
            except Exception:
                pass

            speak_enabled = self._voice_reply_enabled

            def _wait_and_retry() -> None:
                try:
                    if speak_enabled:
                        from execution.voice_reply import build_spoken_reply, speak_human_reply

                        reply_txt, is_ar = build_spoken_reply(failed_data)
                        if reply_txt and not self._dismissed and not self._daemon_stop.is_set():
                            # Blocking playback with hold_mic_lock=False because retry flow already holds busy lock!
                            speak_human_reply(reply_txt, is_arabic=is_ar, blocking=True, hold_mic_lock=False)
                        tail_s = 0.25
                    else:
                        tail_s = 1.0

                    deadline = time.monotonic() + tail_s
                    while time.monotonic() < deadline:
                        if self._dismissed or self._daemon_stop.is_set():
                            return
                        time.sleep(0.05)

                    if not self._dismissed and not self._daemon_stop.is_set():
                        self._sig_retry_listen.emit()
                except Exception:
                    if not self._dismissed and not self._daemon_stop.is_set():
                        self._sig_retry_listen.emit()

            threading.Thread(target=_wait_and_retry, daemon=True).start()

        def _on_retry_listen(self) -> None:
            if self._dismissed or self._is_busy or not self._retry_pending:
                self._retry_pending = False
                try:
                    from execution.wake_daemon import set_gui_busy_flag
                    set_gui_busy_flag(False)
                except Exception:
                    pass
                return
            self._start_voice_in_island(is_retry=True)

        def _speak_result_if_enabled(self, data: dict[str, Any]) -> None:
            if not self._voice_reply_enabled or data.get("_silent"):
                return
            try:
                from execution.voice_reply import build_spoken_reply, speak_human_reply

                reply_txt, is_ar = build_spoken_reply(data)
                if reply_txt:
                    speak_human_reply(reply_txt, is_arabic=is_ar, blocking=False, hold_mic_lock=True)
            except Exception:
                pass

        def _on_confirm_clicked(self) -> None:
            data = self._pending_confirm
            if not data:
                return
            self._pending_confirm = None
            self.confirm_row.setVisible(False)
            from gui.app import build_confirmed_command

            confirmed_cmd, simulated = build_confirmed_command(data, safe_power_mode=True)
            if simulated:
                self._on_command_done(confirmed_cmd)
                return

            self._is_busy = True
            self.result_box.setVisible(False)
            self.wave_box.setVisible(True)
            self.status_lbl.setText("Running...")
            self._show_island("processing")

            def _worker() -> None:
                try:
                    from execution.executor import execute

                    res = execute(confirmed_cmd)
                except Exception as exc:
                    res = {
                        "text": data.get("text", ""),
                        "status": "failed",
                        "error_message": str(exc),
                        "entities": {},
                    }
                self._sig_done.emit(res)

            threading.Thread(target=_worker, daemon=True).start()

        def _on_cancel_clicked(self) -> None:
            data = self._pending_confirm or {}
            self._pending_confirm = None
            self.confirm_row.setVisible(False)
            self._on_command_done({**data, "status": "cancelled", "needs_confirmation": False})

        # ---- Background Always-On Wake Word + IPC Threads ----

        def start_background_listeners(self) -> None:
            """Start the local IPC socket and always-on 'Hey Liny' / 'Hey Linux' wake daemon."""
            self._start_ipc_thread()
            threading.Thread(target=self._wake_loop, daemon=True).start()

        def _start_ipc_thread(self) -> None:
            if not hasattr(socket, "AF_UNIX"):
                return
            try:
                Path(ISLAND_SOCKET_PATH).unlink(missing_ok=True)
            except OSError:
                pass

            def _serve() -> None:
                srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                try:
                    srv.bind(ISLAND_SOCKET_PATH)
                    os.chmod(ISLAND_SOCKET_PATH, 0o600)
                    srv.listen(4)
                    while not self._daemon_stop.is_set():
                        conn, _ = srv.accept()
                        with conn:
                            raw = conn.recv(4096).decode("utf-8", errors="ignore").strip()
                            if not raw:
                                continue
                            try:
                                msg = json.loads(raw)
                                if isinstance(msg, dict):
                                    self._sig_wake.emit(msg)
                            except json.JSONDecodeError:
                                continue
                except OSError:
                    return
                finally:
                    try:
                        srv.close()
                    except OSError:
                        pass

            threading.Thread(target=_serve, daemon=True).start()

        def _wake_loop(self) -> None:
            from execution.fast_stt import get_fast_wake_model, warm_up_fast_stt
            from execution.wake_daemon import (
                _capture_short_wake_clip,
                _configure_wake_logger,
                _decode_wake_clip,
                is_gui_busy,
                is_hello_liny,
                logger as wake_logger,
                play_siri_chime,
            )

            _configure_wake_logger()
            Path(ISLAND_PID_PATH).write_text(str(os.getpid()), encoding="utf-8")
            wake_logger.info("Starting Dynamic Island always-on daemon (PID %d)...", os.getpid())

            # Warm up tiny.en CTranslate2 wake model (zero PyTorch, ~75 MB!)
            model: Any = "fast_stt" if get_fast_wake_model(allow_download=True) is not None else None
            if model is None:
                try:
                    import torch
                    import whisper

                    try:
                        torch.set_num_threads(1)
                    except Exception:
                        pass
                    model = whisper.load_model("tiny.en")
                except Exception:
                    wake_logger.warning(
                        "No local wake model installed (faster-whisper / whisper). "
                        "Dynamic Island will remain active for IPC trigger (`main.py --island-trigger`)."
                    )
                    return
            else:
                # Warm up already-cached fast command models in background (never blocks!)
                threading.Thread(target=warm_up_fast_stt, daemon=True).start()

            wake_logger.info("Dynamic Island ready! Say 'Hey Liny', 'Hello Liny', or 'Hey Linux' anytime.")

            empty_streak = 0
            while not self._daemon_stop.is_set():
                if self._is_busy or self._retry_pending or is_gui_busy():
                    time.sleep(0.25)
                    continue
                try:
                    audio = _capture_short_wake_clip(stop_event=self._daemon_stop)
                    if audio is None or audio.size == 0:
                        empty_streak = min(empty_streak + 1, 10)
                        time.sleep(min(2.0, 0.15 * empty_streak))
                        continue
                    empty_streak = 0
                    if self._is_busy or self._retry_pending or is_gui_busy():
                        continue
                    heard = _decode_wake_clip(model, audio)
                    if not heard:
                        continue
                    matched, trailing = is_hello_liny(heard)
                    wake_logger.info("[ISLAND] Heard: %r -> wake=%s tail=%r", heard, matched, trailing)
                    if matched:
                        play_siri_chime()
                        if trailing:
                            self._sig_wake.emit({"action": "run", "text": trailing})
                        else:
                            self._sig_wake.emit({"action": "listen"})
                        # Wait cleanly until island finishes its voice command (including any failed retries)
                        time.sleep(1.0)
                        while (self._is_busy or self._retry_pending or is_gui_busy()) and not self._daemon_stop.is_set():
                            time.sleep(0.25)
                except Exception:
                    wake_logger.exception("Dynamic Island wake loop error")
                    time.sleep(1.5)

        def closeEvent(self, event: Any) -> None:
            self._daemon_stop.set()
            for p in (ISLAND_SOCKET_PATH, ISLAND_PID_PATH):
                try:
                    Path(p).unlink(missing_ok=True)
                except OSError:
                    pass
            super().closeEvent(event)

    return QApplication, DynamicIslandOverlay


def launch_dynamic_island(language_mode: str = "auto") -> None:
    """Run the always-on Siri-style Dynamic Island background assistant."""
    _configure_island_qt_platform()
    QApplication, DynamicIslandOverlay = _build_island_qt_classes()
    app = QApplication.instance() or QApplication(sys.argv)
    # Keep Qt event loop alive even while the Dynamic Island overlay is hidden!
    app.setQuitOnLastWindowClosed(False)
    island = DynamicIslandOverlay(language_mode=language_mode)
    island.start_background_listeners()
    app.exec_()


if __name__ == "__main__":
    launch_dynamic_island()
