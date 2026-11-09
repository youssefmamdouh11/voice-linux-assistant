"""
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


def _result(
    command: dict[str, Any],
    status: str,
    error_message: str | None = None,
    entities_override: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return the command in the shared JSON contract with an updated status."""
    raw_entities = command.get("entities")
    entities = dict(raw_entities) if isinstance(raw_entities, dict) else {}
    if entities_override:
        entities.update(entities_override)
    return {
        "text": command.get("text", ""),
        "intent": command.get("intent", "unknown"),
        "confidence": command.get("confidence", 0.0),
        "entities": entities,
        "status": status,
        "error_message": error_message,
    }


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

    if intent == "open_app":
        app_name = entities.get("app_name")
        executable = ALLOWED_APPS.get(app_name)
        if executable is None:
            return _result(command, "blocked_security", "Application is not in the allowed app list.")
        try:
            subprocess.Popen(
                [executable],
                shell=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except OSError as exc:
            return _result(command, "failed", str(exc))
        return _result(command, "executed", None)

    argv: list[str]
    if intent == "close_app":
        app_name = entities.get("app_name")
        process_name = ALLOWED_APPS.get(app_name)
        if process_name is None:
            return _result(command, "blocked_security", "Application is not in the allowed app list.")
        argv = ["pkill", "-f", process_name]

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
    if completed.returncode != 0:
        return _result(command, "failed", output or "Command returned an error.")

    extra_entities = {"output": output} if output else None
    return _result(command, "executed", None, extra_entities)
