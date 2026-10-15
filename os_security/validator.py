"""Validate AI command objects before any OS command is executed."""
from pathlib import Path
from typing import Any

from os_security.command_map import ALLOWED_APPS, STATUS_COMMANDS, SYSTEM_COMMANDS

CONFIRMATION_REQUIRED = {"delete_file", "system_control"}
SUPPORTED_INTENTS = {
    "open_app", "create_folder", "delete_file", "adjust_volume",
    "system_control", "take_screenshot", "check_system_status",
}


def _result(status: str, reason: str, command: list[str] | None = None) -> dict[str, Any]:
    result: dict[str, Any] = {"status": status, "reason": reason}
    if status == "APPROVED" and command is not None:
        result["command"] = command
    return result


def _home_path(value: Any) -> Path | None:
    if not isinstance(value, str) or not value.strip():
        return None
    home = Path.home().resolve()
    candidate = Path(value).expanduser()
    if not candidate.is_absolute():
        candidate = home / candidate
    candidate = candidate.resolve()
    if candidate == home or home not in candidate.parents:
        return None
    return candidate


def validate(command: dict[str, Any], confirmed: bool = False) -> dict[str, Any]:
    """Return APPROVED, REJECTED, or NEEDS_CONFIRMATION and a safe argv list."""
    if not isinstance(command, dict):
        return _result("REJECTED", "Command must be a dictionary.")

    intent = command.get("intent")
    entities = command.get("entities", {})
    if not isinstance(entities, dict):
        return _result("REJECTED", "entities must be an object.")
    if intent not in SUPPORTED_INTENTS:
        return _result("REJECTED", "This intent is not supported by the current executor.")

    if intent in CONFIRMATION_REQUIRED and not confirmed:
        return _result("NEEDS_CONFIRMATION", f"The action '{intent}' needs explicit user confirmation.")

    if intent == "open_app":
        app = entities.get("app_name")
        if app not in ALLOWED_APPS:
            return _result("REJECTED", "Application is not on the allowlist.")
        argv = ALLOWED_APPS[app]

    elif intent == "create_folder":
        path = _home_path(entities.get("path") or entities.get("folder_name"))
        if path is None:
            return _result("REJECTED", "Folder path must be inside your home directory.")
        argv = ["mkdir", "-p", str(path)]

    elif intent == "delete_file":
        path = _home_path(entities.get("path") or entities.get("file_name"))
        if path is None:
            return _result("REJECTED", "File path must be inside your home directory.")
        if not path.exists() or not path.is_file():
            return _result("REJECTED", "Only an existing regular file can be deleted.")
        argv = ["rm", "--", str(path)]

    elif intent == "adjust_volume":
        action = entities.get("action")
        if action not in {"up", "down", "increase", "decrease"}:
            return _result("REJECTED", "Volume action must be up/down or increase/decrease.")
        amount = entities.get("value", 10)
        if not isinstance(amount, int) or isinstance(amount, bool) or not 1 <= amount <= 20:
            return _result("REJECTED", "Volume change must be an integer from 1 to 20.")
        sign = "+" if action in {"up", "increase"} else "-"
        argv = ["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{sign}{amount}%"]

    elif intent == "system_control":
        action = entities.get("action")
        if action not in SYSTEM_COMMANDS:
            return _result("REJECTED", "System action is not supported.")
        argv = SYSTEM_COMMANDS[action]

    elif intent == "take_screenshot":
        argv = ["gnome-screenshot"]

    else:  # check_system_status
        target = entities.get("target")
        if target not in STATUS_COMMANDS:
            return _result("REJECTED", "Status target must be disk, ram, or general.")
        argv = STATUS_COMMANDS[target]

    return _result("APPROVED", "Command passed validation.", argv)
