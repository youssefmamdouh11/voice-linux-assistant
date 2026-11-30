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
import shutil
import subprocess
import tempfile

from ai.parser import parse_voice_command
from execution.executor import execute
from os_security.validator import CommandValidator

_validator = CommandValidator()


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

_WSL_CAPTURE_SNIPPET = r"""
import collections, sys, wave, numpy as np, sounddevice as sd
wav_out = sys.argv[1]
SR, FRAME_MS = 16000, 30
FRAME_N = SR * FRAME_MS // 1000
calib_n, start_n, end_n, pre_n = 10, 3, 26, 10
max_frames, timeout_frames = int(8.0 * 1000 / FRAME_MS), int(6.0 * 1000 / FRAME_MS)

def rms(f):
    x = f.astype(np.float32) / 32768.0
    return float(np.sqrt(np.mean(x * x))) if x.size else 0.0

collected = []
with sd.InputStream(samplerate=SR, channels=1, dtype="int16", blocksize=FRAME_N) as stream:
    calib = [stream.read(FRAME_N)[0].reshape(-1) for _ in range(calib_n)]
    noise = float(np.median([rms(f) for f in calib]))
    thresh = max(0.01, noise * 3.0)
    pre = collections.deque(maxlen=pre_n)
    loud = silent = waited = 0
    started = False
    while True:
        frame = stream.read(FRAME_N)[0].reshape(-1)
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

audio = np.concatenate(collected) if collected else np.zeros(0, dtype=np.int16)
with wave.open(wav_out, "wb") as wf:
    wf.setnchannels(1)
    wf.setsampwidth(2)
    wf.setframerate(SR)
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
        rec = subprocess.run(
            [win_py, "-c", _WSL_CAPTURE_SNIPPET, tmp_win],
            shell=False,
            check=False,
            capture_output=True,
            text=True,
            timeout=20,
        )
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
