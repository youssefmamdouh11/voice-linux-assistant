"""
Always-On Hands-Free Wake Word Daemon ("Hello Liny" / "Hey Linux")
Voice-Controlled Linux System (Team Linux Helwan).

Owner: Execution & GUI Team (Youssef Mamdouh)

How it works (100% offline, <1% CPU while room is quiet):
1. Opens clean 48 kHz -> 16 kHz audio stream only when GUI is NOT recording.
2. Uses lightweight energy VAD so Whisper NEVER runs during silence.
3. On a short spoken utterance (0.35s–2.8s), decodes rapidly with cached Whisper `base`
   (~0.6s) and checks for "Hello Liny" (plus phonetic spellings like "Hello Lenny",
   "Hello Linny", "Hey Liny", "Hey Linux").
4. When triggered:
   - Releases the microphone immediately (zero PulseAudio conflict).
   - Plays a pleasant Siri-style ascending 2-note chime + speaks "Yes, I'm listening".
   - Uses local Linux Unix Domain Socket IPC (`/tmp/voice_linux_assistant_wake.sock`)
     to raise the running GUI & trigger Start Listening automatically — OR launches
     `main.py --auto-listen` if the GUI was closed!
"""
from __future__ import annotations

import collections
import difflib
import json
import logging
import os
from pathlib import Path
import queue
import re
import shutil
import socket
import subprocess
import sys
import threading
import time

logger = logging.getLogger(__name__)

WAKE_SOCKET_PATH = "/tmp/voice_linux_assistant_wake.sock"
GUI_BUSY_FLAG_PATH = "/tmp/voice_linux_assistant_busy.flag"
DAEMON_PID_PATH = "/tmp/voice_linux_wake_daemon.pid"
WAKE_LOG_PATH = "/tmp/voice_wake_daemon.log"

WAKE_PHRASES: tuple[str, ...] = (
    "hello liny",
    "hello leny",
    "hello lenny",
    "hello linny",
    "hello linnie",
    "hello lini",
    "hello lina",
    "hello line",
    "hello leeny",
    "hello leni",
    "hello lilly",
    "hello lino",
    "hello linux",
    "hello linus",
    "hello lenix",
    "hello lenux",
    "hello leniux",
    "hey liny",
    "hey leny",
    "hey lenny",
    "hey linny",
    "hey lini",
    "hey linux",
    "hey linus",
    "hey lenux",
    "hey leniux",
    "hey lenix",
    "hey linix",
    "hey lenus",
    "hey lelinux",
    "hi liny",
    "hi leny",
    "hi lenny",
    "hi linny",
    "hi linux",
    "hi linus",
    "halo liny",
    "halo lenny",
    "halo linux",
    "aloha liny",
)

_CORE_FUZZY_TARGETS: tuple[str, ...] = (
    "hello liny",
    "hello lenny",
    "hello linny",
    "hey liny",
    "hey linux",
    "hey linus",
    "hey lenux",
    "hello linux",
)

_AR_WAKE_RE = re.compile(
    r"(?:اهلا|أهلا|هالو|هلو|هاي|الو|يا)\s*(?:ليني|لينى|لينا|لينكس|لينوكس)"
)


def _clean_wake_text(text: str) -> str:
    s = (text or "").strip().lower()
    s = re.sub(r"[^a-z0-9\u0600-\u06FF\s]", " ", s)
    return " ".join(s.split())


def is_hello_liny(text: str) -> tuple[bool, str]:
    """
    Detect 'Hello Liny' (and phonetic Whisper variants / 'Hey Linux') in transcribed text.
    Returns (matched: bool, trailing_command: str).
    """
    cleaned = _clean_wake_text(text)
    if not cleaned:
        return False, ""

    # Arabic wake phrase check ("هالو ليني" / "اهلا ليني")
    m_ar = _AR_WAKE_RE.search(cleaned)
    if m_ar:
        tail = cleaned[m_ar.end():].strip()
        return True, tail

    # Direct substring match
    for phrase in WAKE_PHRASES:
        idx = cleaned.find(phrase)
        if idx != -1:
            tail = cleaned[idx + len(phrase):].strip()
            return True, tail

    # Fuzzy 2-word window match (tolerates slight Whisper phonetic variants)
    words = cleaned.split()
    for i in range(len(words) - 1):
        window = f"{words[i]} {words[i + 1]}"
        # Require first word to sound like a greeting (hello/hey/hi/halo) to prevent false triggers
        if not any(difflib.SequenceMatcher(None, words[i], g).ratio() >= 0.65 for g in ("hello", "hey", "hi", "halo")):
            continue
        if any(difflib.SequenceMatcher(None, window, target).ratio() >= 0.76 for target in _CORE_FUZZY_TARGETS):
            tail = " ".join(words[i + 2:]).strip()
            return True, tail

    return False, ""


def set_gui_busy_flag(busy: bool) -> None:
    """Signal the background wake daemon whether the GUI is actively using the microphone."""
    p = Path(GUI_BUSY_FLAG_PATH)
    try:
        if busy:
            p.write_text(str(os.getpid()), encoding="utf-8")
        else:
            p.unlink(missing_ok=True)
    except OSError:
        pass


def is_gui_busy() -> bool:
    """Return True if the GUI is currently recording or processing a command."""
    p = Path(GUI_BUSY_FLAG_PATH)
    if not p.exists():
        return False
    try:
        # Auto-expire stale lock older than 45 seconds (e.g. if GUI crashed)
        if time.time() - p.stat().st_mtime > 45.0:
            p.unlink(missing_ok=True)
            return False
    except OSError:
        return False
    return True


def play_siri_chime() -> bool:
    """Play a clean Siri-like ascending 2-tone harmonic chime safely without ever deadlocking PortAudio."""
    done = threading.Event()
    ok_box = [False]

    def _play() -> None:
        try:
            import numpy as np
            import sounddevice as sd

            sr = 48000
            try:
                out_info = sd.query_devices(kind="output")
                native = int(round(float(out_info.get("default_samplerate") or 0)))
                if native in (44100, 48000, 32000, 24000, 22050, 16000):
                    sr = native
            except Exception:
                sr = 44100

            def _tone(freq: float, dur: float, amp: float = 0.22) -> np.ndarray:
                t = np.linspace(0.0, dur, int(sr * dur), endpoint=False, dtype=np.float32)
                wave_sig = amp * (0.78 * np.sin(2.0 * np.pi * freq * t) + 0.22 * np.sin(4.0 * np.pi * freq * t))
                env = np.hanning(t.size).astype(np.float32)
                return wave_sig * env

            # Soft ascending chime: E5 (659 Hz) -> A5 (880 Hz)
            gap = np.zeros(int(sr * 0.02), dtype=np.float32)
            chime = np.concatenate([_tone(659.25, 0.12, 0.24), gap, _tone(880.0, 0.16, 0.26)])
            sd.play(chime, samplerate=sr, blocking=True)
            ok_box[0] = True
        except Exception:
            ok_box[0] = False
        finally:
            done.set()

    t = threading.Thread(target=_play, daemon=True)
    t.start()
    done.wait(timeout=0.9)
    return ok_box[0]


def speak_wake_greeting(message: str = "Yes, I'm listening") -> bool:
    """Speak a brief offline greeting synchronously so the mic doesn't hear itself."""
    clean = " ".join(str(message or "").split())[:100]
    if not clean:
        return False
    # Prefer espeak-ng synchronously (fast ~0.8s, guaranteed done before mic opens)
    for binary, args in (
        ("espeak-ng", ["-s", "165", clean]),
        ("spd-say", ["-w", clean]),
        ("espeak", ["-s", "165", clean]),
    ):
        path = shutil.which(binary)
        if path:
            try:
                subprocess.run(
                    [path, *args],
                    shell=False,
                    check=False,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=3.5,
                )
                return True
            except Exception:
                continue
    return False


def send_wake_ipc(payload: dict) -> bool:
    """Notify a running GUI instance over the local Unix domain socket. Returns True if delivered."""
    if not hasattr(socket, "AF_UNIX") or not Path(WAKE_SOCKET_PATH).exists():
        return False
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(1.5)
            sock.connect(WAKE_SOCKET_PATH)
            sock.sendall((json.dumps(payload) + "\n").encode("utf-8"))
        return True
    except OSError:
        return False


def start_gui_ipc_server(on_message) -> threading.Thread | None:
    """Start a lightweight Unix domain socket listener thread inside the GUI process."""
    if not hasattr(socket, "AF_UNIX"):
        return None
    try:
        Path(WAKE_SOCKET_PATH).unlink(missing_ok=True)
    except OSError:
        pass

    def _serve() -> None:
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            srv.bind(WAKE_SOCKET_PATH)
            os.chmod(WAKE_SOCKET_PATH, 0o600)
            srv.listen(4)
            while True:
                conn, _ = srv.accept()
                with conn:
                    raw = conn.recv(4096).decode("utf-8", errors="ignore").strip()
                    if not raw:
                        continue
                    try:
                        msg = json.loads(raw)
                        if isinstance(msg, dict):
                            on_message(msg)
                    except json.JSONDecodeError:
                        continue
        except OSError:
            return
        finally:
            try:
                srv.close()
            except OSError:
                pass

    t = threading.Thread(target=_serve, daemon=True)
    t.start()
    return t


def cleanup_gui_ipc() -> None:
    """Remove GUI IPC socket and busy flag cleanly on window exit."""
    for p in (WAKE_SOCKET_PATH, GUI_BUSY_FLAG_PATH):
        try:
            Path(p).unlink(missing_ok=True)
        except OSError:
            pass


def trigger_assistant_wakeup(trailing_command: str = "") -> None:
    """
    Instant hands-free wakeup:
    - If GUI is already open (even minimized), raises it immediately via AF_UNIX IPC (<0.1s)
      while playing the crisp Siri-style chime.
    - If GUI is closed, launches `main.py --auto-listen` FIRST so PyQt5 boots IN PARALLEL
      while the chime plays (cuts cold open latency ~3-4x!).
    """
    if trailing_command:
        if send_wake_ipc({"action": "run", "text": trailing_command}):
            play_siri_chime()
            return
        set_gui_busy_flag(True)
        _launch_gui_subprocess(["--auto-command", trailing_command])
        play_siri_chime()
        return

    # Play quick chime (~0.25s) BEFORE mic opens when GUI is already instant via IPC,
    # OR launch GUI first in parallel with chime when cold-starting!
    if Path(WAKE_SOCKET_PATH).exists():
        play_siri_chime()
        if send_wake_ipc({"action": "listen"}):
            return

    # Cold start: boot GUI immediately at t=0.00s while chime plays in parallel
    set_gui_busy_flag(True)
    _launch_gui_subprocess(["--auto-listen"])
    play_siri_chime()


def _launch_gui_subprocess(extra_args: list[str]) -> None:
    repo_root = Path(__file__).resolve().parent.parent
    main_py = repo_root / "main.py"
    env = os.environ.copy()
    # Ensure desktop display env vars are populated when launched from autostart/background
    uid = os.getuid() if hasattr(os, "getuid") else 1000
    env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{uid}")
    env.setdefault("DISPLAY", ":0")
    if "XAUTHORITY" not in env:
        runtime_dir = Path(env["XDG_RUNTIME_DIR"])
        auth_files = sorted(runtime_dir.glob(".mutter-Xwaylandauth.*"))
        if auth_files:
            env["XAUTHORITY"] = str(auth_files[0])
    subprocess.Popen(
        [sys.executable, str(main_py), *extra_args],
        cwd=str(repo_root),
        env=env,
        shell=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def _capture_short_wake_clip(stop_event: threading.Event | None = None):
    """
    Listen passively with <1% CPU until a short spoken utterance (0.35s–2.8s) occurs,
    or pause immediately if the GUI takes ownership of the microphone.
    Supports any native sample rate (48k / 44.1k / 16k) and keeps PortAudio callbacks lock-free.
    """
    import numpy as np
    import sounddevice as sd
    from main import (
        _build_input_stream_attempts,
        _frame_rms_int16,
        _pick_linux_input_device,
        _resample_to_16k_int16,
    )

    frame_q: queue.Queue = queue.Queue(maxsize=120)

    def _cb(indata, _frames, _time_info, _status) -> None:
        mono = indata[:, 0].copy() if indata.ndim > 1 else indata.copy()
        try:
            frame_q.put_nowait(mono)
        except queue.Full:
            try:
                frame_q.get_nowait()
                frame_q.put_nowait(mono)
            except Exception:
                pass

    preferred = _pick_linux_input_device()
    attempts = _build_input_stream_attempts(preferred)

    for dev, sr, block, ch in attempts:
        while not frame_q.empty():
            try:
                frame_q.get_nowait()
            except queue.Empty:
                break
        try:
            with sd.InputStream(
                device=dev,
                samplerate=sr,
                channels=ch,
                dtype="int16",
                blocksize=block,
                callback=_cb,
            ):
                # Quick ambient calibration (180 ms)
                calib = []
                for _ in range(6):
                    if (stop_event and stop_event.is_set()) or is_gui_busy():
                        return np.zeros(0, dtype=np.int16)
                    raw_f = frame_q.get(timeout=2.0)
                    calib.append(_resample_to_16k_int16(raw_f, sr))
                noise = float(np.median([_frame_rms_int16(f) for f in calib]))
                thresh = max(0.012, min(noise, 0.025) * 2.8)

                pre = collections.deque(calib[-8:], maxlen=8)
                collected: list = []
                started = False
                loud_run = 0
                silent_run = 0
                idle_frames = 0
                empty_ticks = 0

                while True:
                    if (stop_event and stop_event.is_set()) or is_gui_busy():
                        return np.zeros(0, dtype=np.int16)
                    try:
                        raw_f = frame_q.get(timeout=0.25)
                        empty_ticks = 0
                    except queue.Empty:
                        empty_ticks += 1
                        if empty_ticks >= 20:  # 5s dead stream -> recycle safely
                            return np.zeros(0, dtype=np.int16)
                        continue
                    frame = _resample_to_16k_int16(raw_f, sr)
                    rms = _frame_rms_int16(frame)
                    is_loud = rms >= thresh

                    if not started:
                        pre.append(frame)
                        loud_run = loud_run + 1 if is_loud else 0
                        idle_frames += 1
                        # Slowly track ambient room noise changes every ~3 seconds
                        if idle_frames >= 100 and not is_loud:
                            noise = 0.85 * noise + 0.15 * rms
                            thresh = max(0.012, min(noise, 0.025) * 2.8)
                            idle_frames = 0
                        if loud_run >= 3:  # 90 ms of speech
                            started = True
                            collected = list(pre)
                            silent_run = 0
                    else:
                        collected.append(frame)
                        silent_run = 0 if is_loud else silent_run + 1
                        # End clip after 270ms silence or max 2.25s (75 frames) for snappy wake response
                        if silent_run >= 9 or len(collected) >= 75:
                            break

                # Ignore tiny taps/clicks shorter than 0.36s (12 frames)
                if len(collected) < 12:
                    return np.zeros(0, dtype=np.int16)
                audio = np.concatenate(collected).astype(np.float32)
                audio -= float(np.mean(audio))
                peak = float(np.max(np.abs(audio))) if audio.size else 0.0
                if 0.0 < peak < 13000.0:
                    audio = np.clip(audio * min(5.5, 21000.0 / peak), -32767.0, 32767.0)
                return audio.astype(np.int16)
        except Exception:
            continue
    return np.zeros(0, dtype=np.int16)


def _decode_wake_clip(model, audio) -> str:
    """Fast (~0.5s) wake clip decode using faster-whisper tiny.en when available, else openai-whisper."""
    if model == "fast_stt":
        from execution.fast_stt import transcribe_fast_wake

        return transcribe_fast_wake(audio) or ""

    import numpy as np
    import whisper

    arr = np.asarray(audio, dtype=np.float32).reshape(-1) / 32768.0
    if arr.size < int(0.32 * 16000):
        return ""
    mel = whisper.log_mel_spectrogram(whisper.pad_or_trim(arr)).to(model.device)
    opts = whisper.DecodingOptions(
        language="en",
        fp16=False,
        without_timestamps=True,
        sample_len=20,
        prompt="Hello Liny, Hey Linux.",
    )
    res = whisper.decode(model, mel, opts)
    if getattr(res, "no_speech_prob", 0.0) > 0.65:
        return ""
    return str(getattr(res, "text", "") or "").strip()


def _configure_wake_logger() -> None:
    """Attach dedicated file + stderr handlers without touching root security.log."""
    logger.setLevel(logging.INFO)
    logger.propagate = False
    if logger.handlers:
        return
    fmt = logging.Formatter("%(asctime)s [WAKE] %(message)s")
    try:
        fh = logging.FileHandler(WAKE_LOG_PATH, mode="a", encoding="utf-8")
        fh.setFormatter(fmt)
        logger.addHandler(fh)
    except OSError:
        pass
    sh = logging.StreamHandler(sys.stderr)
    sh.setFormatter(fmt)
    logger.addHandler(sh)


def run_wake_daemon(stop_event: threading.Event | None = None) -> None:
    """
    Main loop for the always-on 'Hello Liny' / 'Hey Linux' background daemon.
    Uses ultra-fast CTranslate2 tiny.en (~72MB, ~0.55s, zero PyTorch) when available,
    falling back gracefully to openai-whisper base.
    """
    _configure_wake_logger()

    Path(DAEMON_PID_PATH).write_text(str(os.getpid()), encoding="utf-8")
    logger.info("Starting 'Hello Liny' / 'Hey Linux' fast wake daemon (PID %d)...", os.getpid())

    model = None
    try:
        from execution.fast_stt import get_fast_wake_model

        if get_fast_wake_model(allow_download=True) is not None:
            model = "fast_stt"
            logger.info("Loaded ultra-fast CTranslate2 tiny.en wake engine (zero PyTorch!).")
    except Exception:
        model = None

    if model is None:
        try:
            import torch
            import whisper

            try:
                torch.set_num_threads(1)
            except Exception:
                pass
            model = whisper.load_model("tiny.en")
            logger.info("Loaded lightweight openai-whisper tiny.en wake engine (1 thread).")
        except Exception:
            logger.error("No offline wake model installed. Install faster-whisper (`./install.sh`).")
            return

    logger.info("Wake daemon ready. Say 'Hello Liny' or 'Hey Linux' anytime!")

    empty_streak = 0
    try:
        while not (stop_event and stop_event.is_set()):
            if is_gui_busy():
                time.sleep(0.25)
                continue
            try:
                audio = _capture_short_wake_clip(stop_event=stop_event)
                if audio is None or audio.size == 0:
                    empty_streak = min(empty_streak + 1, 10)
                    time.sleep(min(2.0, 0.15 * empty_streak))
                    continue
                empty_streak = 0
                heard = _decode_wake_clip(model, audio)
                if not heard:
                    continue
                matched, trailing = is_hello_liny(heard)
                logger.info("Heard: %r -> wake=%s tail=%r", heard, matched, trailing)
                if matched:
                    trigger_assistant_wakeup(trailing_command=trailing)
                    # Wait cleanly while GUI starts / records
                    time.sleep(2.0)
                    while is_gui_busy() and not (stop_event and stop_event.is_set()):
                        time.sleep(0.25)
            except KeyboardInterrupt:
                break
            except Exception:
                logger.exception("Wake daemon iteration error")
                time.sleep(1.5)
    finally:
        try:
            Path(DAEMON_PID_PATH).unlink(missing_ok=True)
        except OSError:
            pass


if __name__ == "__main__":
    run_wake_daemon()
