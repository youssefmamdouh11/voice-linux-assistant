"""Main integration pipeline - Voice-Controlled Linux System (Linux Helwan).

    python main.py                          open the GUI (Start button = push-to-talk)
    python main.py --text "open firefox"    run one typed command in the terminal
    python main.py --voice                  terminal loop: say the wake word, then your command
    python main.py --voice --push-to-talk   terminal loop: press Enter, then speak

Pipeline:  speech -> AI parser -> security (sentence check, then intent check) -> executor -> result
"""
import argparse
import importlib.util
import json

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
def is_voice_ready() -> bool:
    """Return True if local audio capture (sounddevice) and Whisper are installed."""
    return (
        importlib.util.find_spec("sounddevice") is not None
        and importlib.util.find_spec("whisper") is not None
    )


def listen_once() -> str:
    """Record one command and return the text ('' when nothing was heard)."""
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
