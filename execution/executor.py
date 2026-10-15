"""Week 2 executor for the six agreed basic intents.

Input/output use the shared AI/GUI JSON fields:
text, intent, confidence, entities, status, error_message.
All subprocess calls use argument lists and shell=False.
"""
import subprocess
from typing import Any

ALLOWED_APPS = {
    "firefox": "firefox",
    "gedit": "gedit",
    "terminal": "gnome-terminal",
    "nautilus": "nautilus",
    "calculator": "gnome-calculator",
    "vlc": "vlc",
}


def _result(command: dict[str, Any], status: str, error_message: str | None = None) -> dict[str, Any]:
    """Return the command in the shared JSON contract with an updated status."""
    result = {
        "text": command.get("text", ""),
        "intent": command.get("intent", "unknown"),
        "confidence": command.get("confidence", 0.0),
        "entities": command.get("entities", {}),
        "status": status,
        "error_message": error_message,
    }
    return result


def execute(command: dict[str, Any]) -> dict[str, Any]:
    """Execute one of the six Week 2 intents and return the shared JSON shape."""
    if not isinstance(command, dict):
        return {
            "text": "",
            "intent": "unknown",
            "confidence": 0.0,
            "entities": {},
            "status": "failed",
            "error_message": "Command must be a JSON-style dictionary.",
        }

    intent = command.get("intent")
    entities = command.get("entities")
    if not isinstance(entities, dict):
        return _result(command, "failed", "The entities field must be an object.")

    argv: list[str]
    if intent == "open_app":
        app_name = entities.get("app_name")
        executable = ALLOWED_APPS.get(app_name)
        if executable is None:
            return _result(command, "blocked_security", "Application is not in the allowed app list.")
        argv = [executable]

    elif intent == "close_app":
        app_name = entities.get("app_name")
        process_name = ALLOWED_APPS.get(app_name)
        if process_name is None:
            return _result(command, "blocked_security", "Application is not in the allowed app list.")
        argv = ["pkill", "-x", process_name]

    elif intent == "time":
        argv = ["date"]

    elif intent == "disk":
        argv = ["df", "-h"]

    elif intent == "memory":
        argv = ["free", "-h"]

    elif intent == "screenshot":
        argv = ["gnome-screenshot"]

    else:
        return _result(command, "failed", f"Unsupported Week 2 intent: {intent!r}")

    try:
        completed = subprocess.run(
            argv,
            shell=False,
            check=False,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return _result(command, "failed", str(exc))

    output = (completed.stdout or completed.stderr or "").strip()
    result = _result(
        command,
        "executed" if completed.returncode == 0 else "failed",
        None if completed.returncode == 0 else (output or "Command returned an error."),
    )
    # The GUI can display output via the agreed error_message field only for errors;
    # successful commands keep error_message null as specified by the shared schema.
    return result
