"""Main integration pipeline - Voice-Controlled Linux System (Linux Helwan).

    python main.py                          open the GUI (Start button = push-to-talk)
    python main.py --text "open firefox"    run one typed command in the terminal
    python main.py --voice                  terminal loop: say the wake word, then your command
    python main.py --voice --push-to-talk   terminal loop: press Enter, then speak

Pipeline:  speech -> AI parser -> security (sentence check, then intent check) -> executor -> result
"""
import argparse
import glob
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading

from ai.parser import parse_voice_command
from execution.executor import execute
from os_security.validator import CommandValidator

_validator = CommandValidator()

# Natural conversational phrasing -> canonical command text (only consulted AFTER
# security text validation passes AND only when the primary classifier returns unknown).
_FILLER_PREFIX_RE = re.compile(
    r"^(?:(?:hey|hi|hello|yo|ok|okay|assistant|linux|buddy|bro|please)\s+)*"
    r"(?:(?:can you|could you|would you|will you|do you mind|please|"
    r"i want to|i wanna|i need to|i would like to|id like to|"
    r"let me|help me|give me|go ahead and|just|try to)\s+)+",
    re.IGNORECASE,
)
_FILLER_SUFFIX_RE = re.compile(
    r"\s+(?:please|for me|right now|now|thanks|thank you|buddy|bro)$",
    re.IGNORECASE,
)

# Order matters: more specific close/action intents first, then natural app/system phrases.
_CONVERSATIONAL_RULES: tuple[tuple[str, str], ...] = (
    # Close whitelisted apps naturally
    (r"\b(?:close|quit|exit|stop|kill|shut\s*(?:off|down)|turn\s*off)\b.*\b(?:firefox|browser|web|internet)\b", "close firefox"),
    (r"\b(?:close|quit|exit|stop|kill|shut\s*(?:off|down)|turn\s*off)\b.*\b(?:vlc|video|movie|media\s*player)\b", "close vlc"),
    (r"\b(?:close|quit|exit|stop|kill|shut\s*(?:off|down)|turn\s*off)\b.*\b(?:calc|calculator|math)\b", "close calculator"),
    (r"\b(?:close|quit|exit|stop|kill|shut\s*(?:off|down)|turn\s*off)\b.*\b(?:gedit|editor|notepad|notes)\b", "close gedit"),
    (r"\b(?:close|quit|exit|stop|kill|shut\s*(?:off|down)|turn\s*off)\b.*\b(?:terminal|console|shell|command\s*line|cmd)\b", "close terminal"),
    (r"\b(?:close|quit|exit|stop|kill|shut\s*(?:off|down)|turn\s*off)\b.*\b(?:nautilus|file\s*manager|file\s*explorer|files\s*app)\b", "close nautilus"),
    # Open whitelisted apps using natural everyday speech (never matches chrome!)
    (r"\b(?:browse\s+(?:the\s+)?(?:web|internet|net)|surf\s+the\s+web|go\s+online|open\s+(?:google|youtube|the\s+web|the\s+internet|a\s+website)|search\s+(?:online|the\s+web)|need\s+(?:a\s+)?browser|launch\s+(?:the\s+)?browser|bring\s+up\s+(?:the\s+)?(?:firefox|browser))\b", "open firefox"),
    (r"\b(?:do\s+some\s+math|calculate\s+something|need\s+to\s+calculate|math\s+tool|bring\s+up\s+(?:the\s+)?calc|open\s+math)\b", "open calculator"),
    (r"\b(?:write\s+(?:some\s+)?notes?|take\s+(?:some\s+)?notes?|jot\s+something\s+down|want\s+to\s+write|something\s+to\s+write|need\s+(?:a\s+)?(?:notepad|text\s*editor|editor))\b", "open gedit"),
    (r"\b(?:command\s*prompt|open\s+(?:a\s+)?shell|need\s+(?:a\s+)?(?:shell|terminal|console|cli)|give\s+me\s+(?:a\s+)?(?:shell|terminal)|bring\s+up\s+(?:the\s+)?terminal)\b", "open terminal"),
    (r"\b(?:show\s+(?:me\s+)?my\s+folders|browse\s+my\s+files|explore\s+(?:my\s+)?files|open\s+my\s+files|open\s+file\s+explorer)\b", "open nautilus"),
    (r"\b(?:watch\s+(?:a\s+)?(?:movie|video)|play\s+(?:a\s+)?(?:movie|video)|need\s+(?:a\s+)?(?:video|media)\s+player|open\s+media)\b", "open vlc"),
    # System information naturally
    (r"\b(?:how\s+full\s+is\s+(?:my\s+)?(?:disk|drive|hard\s*drive|storage)|check\s+(?:my\s+)?(?:hard\s*drive|storage)|storage\s+(?:left|status|space)|disk\s+full)\b", "check disk space"),
    (r"\b(?:how\s+much\s+(?:ram|memory)|is\s+(?:my\s+)?(?:ram|memory)\s+full|check\s+(?:my\s+)?ram|ram\s+(?:status|usage)|memory\s+status)\b", "check memory usage"),
    (r"\b(?:what(?:'s|\s+is)\s+the\s+clock|current\s+hour|tell\s+me\s+the\s+date|what\s+date\s+is\s+it|check\s+the\s+time)\b", "what time is it"),
    (r"\b(?:which\s+(?:folder|directory)\s+am\s+i\s+in|what(?:'s|\s+is)\s+my\s+(?:current\s+)?(?:path|directory|location)|working\s+directory)\b", "where am i"),
    (r"\b(?:capture\s+(?:my\s+|the\s+)?screen|snap\s+(?:my\s+|the\s+)?screen|print\s+screen|save\s+screen)\b", "take a screenshot"),
    # Volume naturally
    (r"\b(?:louder|turn\s+it\s+up|raise\s+(?:the\s+)?(?:sound|audio|volume)|boost\s+(?:the\s+)?(?:sound|volume)|crank\s+it\s+up)\b", "volume up"),
    (r"\b(?:quieter|softer|turn\s+it\s+down|lower\s+(?:the\s+)?(?:sound|audio|volume)|reduce\s+(?:the\s+)?(?:sound|volume))\b", "volume down"),
    (r"\b(?:silence\s+(?:the\s+)?(?:sound|audio|computer|pc)|turn\s+off\s+(?:the\s+)?(?:sound|audio)|no\s+sound|shut\s+up\s+audio)\b", "mute the volume"),
    (r"\b(?:bring\s+(?:the\s+)?sound\s+back|turn\s+(?:the\s+)?sound\s+back\s+on|enable\s+(?:the\s+)?(?:sound|audio)|restore\s+(?:the\s+)?(?:sound|volume))\b", "unmute the volume"),
    # Power & Session naturally (still triggers high-risk confirmation!)
    (r"\b(?:turn\s+off\s+(?:the\s+|my\s+)?(?:laptop|computer|pc|machine)|power\s+down(?:\s+my\s+(?:laptop|pc))?)\b", "shut down the computer"),
    (r"\b(?:reboot\s+(?:my\s+|the\s+)?(?:laptop|pc|computer|machine)|restart\s+(?:my\s+|the\s+)?(?:laptop|pc|machine))\b", "restart the computer"),
    (r"\b(?:secure\s+(?:my\s+|the\s+)?screen|lock\s+(?:my\s+|the\s+)?(?:laptop|pc|computer))\b", "lock the screen"),
)


def resolve_conversational_command(raw_text: str) -> str | None:
    """
    Map casual, conversational English sentences to a canonical command string
    when the primary classifier does not recognize them directly.
    Never rewrites blocked keywords (e.g. 'chrome', 'sudo', 'delete everything').
    """
    clean = (raw_text or "").strip()
    if not clean:
        return None
    low = clean.lower()

    # Never rewrite requests referencing blocked apps (e.g. chrome, spotify)
    if re.search(r"\b(?:chrome|google\s+chrome|spotify)\b", low):
        return None

    # 1. Check explicit natural-language patterns
    for pattern, canonical in _CONVERSATIONAL_RULES:
        if re.search(pattern, low):
            return canonical

    # 2. Strip polite conversational fillers ("hey can you please open firefox for me" -> "open firefox")
    stripped = _FILLER_PREFIX_RE.sub("", clean).strip()
    stripped = _FILLER_SUFFIX_RE.sub("", stripped).strip()
    if stripped and stripped.lower() != low:
        return stripped
    return None


def _blocked(raw_text, message):
    return {"text": raw_text or "", "intent": "unknown", "confidence": 0.0, "entities": {},
            "status": "blocked_security", "error_message": message, "needs_confirmation": False}


def check_command(raw_text: str):
    """Everything BEFORE execution. Returns (parsed_command, verdict).

    verdict is one of:
        "blocked"  the command was refused by security     (parsed["status"] == "blocked_security")
        "failed"   not understood or something missing      (parsed["status"] == "failed")
        "ok"       approved, the executor may run it
    """
    text = (raw_text or "").strip()
    if not text:
        parsed = parse_voice_command(text)
        return parsed, "failed"

    sentence_check = _validator.validate_text(text)
    if sentence_check["status"] == "rejected":
        return _blocked(text, sentence_check["error"]), "blocked"

    parsed = parse_voice_command(text)
    if parsed.get("status") == "failed" or parsed.get("intent") == "unknown":
        canonical = resolve_conversational_command(text)
        if canonical:
            rewritten = parse_voice_command(canonical)
            if rewritten.get("status") != "failed" and rewritten.get("intent") != "unknown":
                rewritten["text"] = text
                parsed = rewritten

    if parsed.get("status") == "failed" or parsed.get("intent") == "unknown":
        return parsed, "failed"

    intent_check = _validator.validate(parsed)
    if intent_check.get("status") == "rejected":
        parsed["status"] = "blocked_security"
        parsed["error_message"] = intent_check.get("error") or "Blocked by OS security"
        return parsed, "blocked"
    return parsed, "ok"


def process_text_command(raw_text: str, confirmed: bool = False) -> dict:
    """Run a spoken/typed command through AI -> Security -> Executor and return the result JSON."""
    parsed, verdict = check_command(raw_text)
    if verdict != "ok":
        return parsed
    if confirmed:
        parsed["confirmed"] = True
    return execute(parsed)


# ------------------------------------------------------------------ voice
_WSL_WIN_PYTHON: str | None = None
_WSL_WIN_PYTHON_CHECKED: bool = False
_WSL_MIC_CACHE: tuple[int, int, int] | None = None

_WSL_CAPTURE_SNIPPET = r"""
import collections, queue, sys, wave, numpy as np, sounddevice as sd

wav_out = sys.argv[1]
cached_args = sys.argv[2:5]
TARGET_SR = 16000


def to_mono(chunk):
    arr = chunk.astype(np.float32)
    return arr.mean(axis=1) if arr.ndim > 1 and arr.shape[1] > 1 else arr.reshape(-1)


def resample_to_16k(mono_f32, sr):
    if sr == TARGET_SR or mono_f32.size == 0:
        return mono_f32
    if sr % TARGET_SR == 0:
        step = sr // TARGET_SR
        n = (mono_f32.size // step) * step
        return mono_f32[:n].reshape(-1, step).mean(axis=1)
    out_len = max(1, int(round(mono_f32.size * TARGET_SR / sr)))
    x_old = np.linspace(0.0, 1.0, mono_f32.size, endpoint=False)
    x_new = np.linspace(0.0, 1.0, out_len, endpoint=False)
    return np.interp(x_new, x_old, mono_f32).astype(np.float32)


def rms(x):
    return float(np.sqrt(np.mean((x / 32768.0) ** 2))) if x.size else 0.0


def pick_live_input_device():
    devices = sd.query_devices()
    order = []
    try:
        default_in = sd.default.device[0]
        if isinstance(default_in, int) and default_in >= 0:
            order.append(default_in)
    except Exception:
        pass

    for idx, d in enumerate(devices):
        if d["max_input_channels"] <= 0 or idx in order:
            continue
        name = d["name"].lower()
        if "stereo mix" in name or "pc speaker" in name or "loopback" in name:
            continue
        if "array" in name:
            order.insert(1 if order else 0, idx)
        else:
            order.append(idx)

    best = None
    best_peak = -1.0
    for idx in order:
        d = devices[idx]
        sr = int(d["default_samplerate"] or 16000)
        ch = min(int(d["max_input_channels"]), 4)
        try:
            probe = sd.rec(int(0.14 * sr), samplerate=sr, channels=ch, dtype="int16", device=idx)
            sd.wait()
            m = to_mono(probe)
            peak = float(np.max(np.abs(m))) if m.size else 0.0
            if peak > 15.0:
                return idx, sr, ch, d["name"]
            if peak > best_peak:
                best_peak = peak
                best = (idx, sr, ch, d["name"])
        except Exception:
            continue
    return best


if len(cached_args) == 3 and all(a.isdigit() for a in cached_args):
    dev_idx, dev_sr, dev_ch = int(cached_args[0]), int(cached_args[1]), int(cached_args[2])
    dev_name = "cached"
else:
    picked = pick_live_input_device()
    if picked is None:
        sys.stderr.write("No working input microphone found.\n")
        sys.exit(2)
    dev_idx, dev_sr, dev_ch, dev_name = picked

sys.stderr.write(f"MIC_CACHE={dev_idx},{dev_sr},{dev_ch}\n")

FRAME_MS = 30
FRAME_N = max(1, dev_sr * FRAME_MS // 1000)
calib_n, start_n, end_n, pre_n = 4, 2, 18, 10
max_frames = int(6.0 * 1000 / FRAME_MS)
timeout_frames = int(4.5 * 1000 / FRAME_MS)

q = queue.Queue()

def _cb(indata, frames, time_info, status):
    q.put(indata.copy())

collected = []
all_fallback = []
with sd.InputStream(device=dev_idx, samplerate=dev_sr, channels=dev_ch, dtype="int16", blocksize=FRAME_N, callback=_cb):
    calib = [to_mono(q.get(timeout=3.0)) for _ in range(calib_n)]
    noise = float(np.median([rms(f) for f in calib]))
    thresh = max(0.0025, min(noise, 0.015) * 2.0)
    pre = collections.deque(maxlen=pre_n)
    loud = silent = waited = 0
    started = False
    while True:
        frame = to_mono(q.get(timeout=3.0))
        if len(all_fallback) < int(3.5 * 1000 / FRAME_MS):
            all_fallback.append(frame)
        is_loud = rms(frame) >= thresh
        if not started:
            pre.append(frame)
            waited += 1
            loud = loud + 1 if is_loud else 0
            if loud >= start_n:
                started = True
                collected.extend(pre)
            elif waited >= timeout_frames:
                break
        else:
            collected.append(frame)
            silent = 0 if is_loud else silent + 1
            if silent >= end_n or len(collected) >= max_frames:
                if silent >= end_n and len(collected) > end_n:
                    collected = collected[:-end_n]
                break

if not collected and all_fallback:
    raw_fb = np.concatenate(all_fallback)
    if rms(raw_fb) >= 0.0012:
        collected = all_fallback

if collected:
    mono_native = np.concatenate(collected)
    mono_16k = resample_to_16k(mono_native, dev_sr)
    peak = float(np.max(np.abs(mono_16k)))
    if 0.0 < peak < 14000.0:
        gain = min(10.0, 22000.0 / peak)
        mono_16k = np.clip(mono_16k * gain, -32767.0, 32767.0)
    audio = mono_16k.astype(np.int16)
else:
    audio = np.zeros(0, dtype=np.int16)

sys.stderr.write(f"[MIC] noise={noise:.5f} thresh={thresh:.5f} samples16k={audio.size}\n")
with wave.open(wav_out, "wb") as wf:
    wf.setnchannels(1)
    wf.setsampwidth(2)
    wf.setframerate(TARGET_SR)
    wf.writeframes(audio.tobytes())
"""


def _is_wsl() -> bool:
    if os.environ.get("WSL_DISTRO_NAME"):
        return True
    try:
        return "microsoft" in Path("/proc/version").read_text(encoding="utf-8", errors="ignore").lower()
    except OSError:
        return False


def _linux_sounddevice_ok() -> bool:
    if importlib.util.find_spec("sounddevice") is None:
        return False
    try:
        import sounddevice  # noqa: F401
        return True
    except Exception:
        return False


def _find_windows_mic_python() -> str | None:
    """Locate a Windows host python.exe with sounddevice when running inside WSL2."""
    global _WSL_WIN_PYTHON, _WSL_WIN_PYTHON_CHECKED
    if _WSL_WIN_PYTHON_CHECKED:
        return _WSL_WIN_PYTHON
    _WSL_WIN_PYTHON_CHECKED = True
    if not _is_wsl():
        return None

    candidates: list[str] = []
    for pattern in (
        "/mnt/c/Users/*/AppData/Local/Python/*/python.exe",
        "/mnt/c/Users/*/AppData/Local/Programs/Python/Python*/python.exe",
        "/mnt/c/Python*/python.exe",
    ):
        candidates.extend(sorted(glob.glob(pattern), reverse=True))
    py_in_path = shutil.which("python.exe")
    if py_in_path and py_in_path not in candidates:
        candidates.append(py_in_path)

    for exe in candidates:
        if not Path(exe).is_file():
            continue
        try:
            probe = subprocess.run(
                [exe, "-c", "import sounddevice, numpy; print('OK')"],
                shell=False,
                check=False,
                capture_output=True,
                text=True,
                timeout=8,
            )
            if probe.returncode == 0 and "OK" in probe.stdout:
                _WSL_WIN_PYTHON = exe
                return exe
        except Exception:
            continue
    return None


def _listen_via_wsl_host_mic() -> str:
    """Capture 16 kHz mono audio via Windows host mic (WSL2) and transcribe offline with local Whisper."""
    global _WSL_MIC_CACHE
    win_py = _find_windows_mic_python()
    if not win_py or not shutil.which("wslpath"):
        return ""
    from speech.stt_whisper import load_wav, transcribe_audio

    fd, tmp_linux = tempfile.mkstemp(prefix="voice_wsl_", suffix=".wav")
    os.close(fd)
    try:
        wp = subprocess.run(["wslpath", "-w", tmp_linux], shell=False, capture_output=True, text=True, timeout=5)
        tmp_win = (wp.stdout or "").strip()
        if not tmp_win:
            return ""
        cmd = [win_py, "-c", _WSL_CAPTURE_SNIPPET, tmp_win]
        if _WSL_MIC_CACHE is not None:
            cmd.extend([str(v) for v in _WSL_MIC_CACHE])
        rec = subprocess.run(
            cmd,
            shell=False,
            check=False,
            capture_output=True,
            text=True,
            timeout=16,
        )
        m = re.search(r"MIC_CACHE=(\d+),(\d+),(\d+)", rec.stderr or "")
        if m:
            _WSL_MIC_CACHE = (int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if rec.returncode != 0 or not Path(tmp_linux).exists() or Path(tmp_linux).stat().st_size <= 44:
            return ""
        audio = load_wav(tmp_linux)
        if audio.size == 0:
            return ""
        return transcribe_audio(audio)
    except Exception:
        return ""
    finally:
        try:
            Path(tmp_linux).unlink(missing_ok=True)
        except OSError:
            pass


def warm_up_pipeline_async() -> None:
    """Pre-load the AI classifier and local Whisper model in the background so the first voice click is snappy."""
    def _warm() -> None:
        try:
            from ai.intent_classifier import get_model as get_ai_model
            get_ai_model()
        except Exception:
            pass
        try:
            if importlib.util.find_spec("whisper") is not None:
                from speech.stt_whisper import get_model as get_whisper_model
                get_whisper_model()
        except Exception:
            pass

    threading.Thread(target=_warm, daemon=True).start()


def is_voice_ready() -> bool:
    """Return True if local Whisper plus either native Linux or WSL2 host audio capture is available."""
    if importlib.util.find_spec("whisper") is None:
        return False
    return _linux_sounddevice_ok() or (_find_windows_mic_python() is not None)


def listen_once() -> str:
    """Record one command and return the text ('' when nothing was heard)."""
    if _linux_sounddevice_ok():
        from speech import listen_and_transcribe

        return listen_and_transcribe()
    if _is_wsl() and importlib.util.find_spec("whisper") is not None:
        return _listen_via_wsl_host_mic()
    from speech import listen_and_transcribe

    return listen_and_transcribe()


def voice_command_for_gui() -> dict:
    """Used by the GUI Start button: listen, then run the pipeline."""
    text = listen_once()
    if not text:
        return {"text": "", "intent": "unknown", "confidence": 0.0, "entities": {},
                "status": "failed", "error_message": "No speech detected"}
    return process_text_command(text)


# ------------------------------------------------------------------ terminal modes
def _print_result(result: dict) -> None:
    entities = dict(result.get("entities") or {})
    output = entities.pop("output", None)
    print(f"  text      : {result.get('text')}")
    print(f"  intent    : {result.get('intent')} ({result.get('confidence')})")
    print(f"  entities  : {entities}")
    print(f"  status    : {result.get('status')}")
    if result.get("error_message"):
        print(f"  message   : {result['error_message']}")
    if output:
        print("  output    :\n    " + str(output).replace("\n", "\n    "))


def run_text(text: str) -> dict:
    result = process_text_command(text)
    if result.get("status") == "needs_confirmation":
        print(f"Confirmation needed for: {result.get('text')}")
        if input("Type yes to confirm: ").strip().lower() in ("y", "yes"):
            result = process_text_command(text, confirmed=True)
        else:
            result["status"] = "failed"
            result["error_message"] = "Cancelled by user"
    _print_result(result)
    return result


def run_voice_loop(push_to_talk: bool = False) -> None:
    from speech.wake_word import wait_for_wake_word, push_to_talk as press_enter

    print("Voice mode. Press Ctrl+C to stop.")
    while True:
        try:
            if push_to_talk:
                press_enter()
            else:
                print("Waiting for the wake word 'hey linux' ...")
                wait_for_wake_word()
            print("Listening ...")
            text = listen_once()
            if not text:
                print("  (nothing heard)")
                continue
            run_text(text)
        except KeyboardInterrupt:
            print("\nStopped.")
            return


def run_gui(demo_first: bool = False) -> None:
    import gui.app as gui_app

    warm_up_pipeline_async()
    gui_app.launch(
        start_handler=voice_command_for_gui,
        text_handler=process_text_command,
        voice_available=is_voice_ready(),
        demo_first=demo_first,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Voice-Controlled Linux System")
    parser.add_argument("--text", help="run one typed command instead of using the microphone")
    parser.add_argument("--voice", action="store_true", help="terminal voice loop (wake word)")
    parser.add_argument("--push-to-talk", action="store_true", help="with --voice: press Enter instead of the wake word")
    parser.add_argument("--json", action="store_true", help="with --text: print the raw JSON result")
    parser.add_argument("--demo", action="store_true", help="launch the GUI and run the first demo command")
    args = parser.parse_args()

    if args.text:
        if args.json:
            print(json.dumps(process_text_command(args.text), indent=2))
        else:
            run_text(args.text)
    elif args.voice:
        run_voice_loop(push_to_talk=args.push_to_talk)
    else:
        run_gui(demo_first=args.demo)


if __name__ == "__main__":
    main()
