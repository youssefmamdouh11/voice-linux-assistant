"""
Execution Module (Weeks 2 & 3) — Voice-Controlled Linux System (Linux Helwan).

Input and output follow the shared AI/Security/GUI JSON contract:
text, intent, confidence, entities, status, error_message
(plus optional needs_confirmation / confirmed coordination fields).

All OS commands are executed as explicit argument lists with shell=False.
Integrates dynamically with os_security/command_map.py when populated, with a
safe built-in fallback aligned with os_security/whitelist.json and ai/intents_schema.json.
"""
from pathlib import Path
import shutil
import subprocess
from typing import Any

ALLOWED_APPS: dict[str, str] = {
    "firefox": "firefox",
    "gedit": "gedit",
    "terminal": "gnome-terminal",
    "gnome-terminal": "gnome-terminal",
    "nautilus": "nautilus",
    "calculator": "gnome-calculator",
    "gnome-calculator": "gnome-calculator",
    "vlc": "vlc",
}

CONFIRMATION_REQUIRED_INTENTS: set[str] = {
    "move_file",
    "delete_file",
    "shutdown",
    "reboot",
}

SHELL_OPERATORS: tuple[str, ...] = (";", "&&", "||", "|", ">", ">>", "`", "$(")

STANDARD_USER_FOLDERS: dict[str, str] = {
    "documents": "Documents",
    "downloads": "Downloads",
    "desktop": "Desktop",
    "pictures": "Pictures",
    "music": "Music",
    "videos": "Videos",
    "home": "",
}


def _result(
    command: dict[str, Any],
    status: str,
    error_message: str | None = None,
    entities_override: dict[str, Any] | None = None,
    needs_confirmation: bool | None = None,
) -> dict[str, Any]:
    """Return the command in the shared JSON contract with updated status and error_message."""
    raw_entities = command.get("entities")
    entities = dict(raw_entities) if isinstance(raw_entities, dict) else {}
    if entities_override:
        entities.update(entities_override)

    result: dict[str, Any] = {
        "text": command.get("text", ""),
        "intent": command.get("intent", "unknown"),
        "confidence": command.get("confidence", 0.0),
        "entities": entities,
        "status": status,
        "error_message": error_message,
    }
    if needs_confirmation is not None or "needs_confirmation" in command:
        result["needs_confirmation"] = (
            needs_confirmation
            if needs_confirmation is not None
            else bool(command.get("needs_confirmation", False))
        )
    return result


def _contains_shell_operator(value: str) -> bool:
    """Check if a string contains any forbidden shell operator from blacklist.json."""
    return any(op in value for op in SHELL_OPERATORS)


def _resolve_safe_home_path(raw_path: Any, default_to_home: bool = False) -> tuple[str | None, str | None]:
    """
    Resolve a user-supplied file or folder path strictly inside the user's home directory (~).
    Returns (resolved_path_str, error_reason).
    """
    home_dir = Path.home().resolve()
    if raw_path is None or str(raw_path).strip() == "":
        if default_to_home:
            return str(home_dir), None
        return None, "Missing required file or folder path."

    raw_str = str(raw_path).strip()
    if _contains_shell_operator(raw_str):
        return None, "Security Alert: Forbidden shell operator in path."

    lower_key = raw_str.lower().strip("/")
    if lower_key in STANDARD_USER_FOLDERS:
        sub = STANDARD_USER_FOLDERS[lower_key]
        target = home_dir / sub if sub else home_dir
        return str(target.resolve()), None

    if raw_str.startswith("~"):
        candidate = Path(raw_str).expanduser()
    elif Path(raw_str).is_absolute():
        candidate = Path(raw_str)
    else:
        candidate = home_dir / raw_str

    try:
        resolved = candidate.resolve(strict=False)
        resolved.relative_to(home_dir)
    except ValueError:
        return None, "Security Alert: Path outside the home directory is not allowed."

    return str(resolved), None


def _is_confirmed(command: dict[str, Any], entities: dict[str, Any]) -> bool:
    """Return True if the user has explicitly confirmed a high-risk command."""
    return bool(command.get("confirmed") is True or entities.get("confirmed") is True)


def _resolve_via_command_map(
    intent: str, entities: dict[str, Any], command: dict[str, Any]
) -> list[str] | None:
    """
    Attempt to resolve the Linux argv list through os_security/command_map.py (Week 3 integration).
    Falls back cleanly to None if os_security/command_map.py is still empty or unimplemented.
    """
    try:
        from os_security import command_map  # type: ignore
    except ImportError:
        return None

    for fn_name in ("map_command", "get_command", "build_command", "resolve_command"):
        fn = getattr(command_map, fn_name, None)
        if callable(fn):
            try:
                mapped = fn(command) if fn_name == "map_command" else fn(intent, entities)
            except TypeError:
                try:
                    mapped = fn(intent, entities)
                except Exception:
                    continue
            if isinstance(mapped, list) and mapped and all(isinstance(x, str) for x in mapped):
                return mapped
            if isinstance(mapped, dict) and isinstance(mapped.get("command"), list):
                cmd_list = mapped["command"]
                if cmd_list and all(isinstance(x, str) for x in cmd_list):
                    return cmd_list
    return None


def execute(command: dict[str, Any]) -> dict[str, Any]:
    """
    Execute an approved command across Week 2 & Week 3 intents and return the shared JSON contract.
    """
    if not isinstance(command, dict):
        return {
            "text": "",
            "intent": "unknown",
            "confidence": 0.0,
            "entities": {},
            "status": "failed",
            "error_message": "Command must be a JSON-style dictionary.",
        }

    if command.get("status") == "blocked_security":
        return _result(
            command,
            "blocked_security",
            command.get("error_message") or "Security Alert: Command blocked by security validator.",
        )

    raw_intent = command.get("intent")
    intent = str(raw_intent).strip() if isinstance(raw_intent, str) else "unknown"
    entities = command.get("entities")
    if not isinstance(entities, dict):
        return _result(command, "failed", "The entities field must be an object.")

    for val in entities.values():
        if isinstance(val, str) and _contains_shell_operator(val):
            return _result(
                command,
                "blocked_security",
                "Security Alert: Forbidden shell operator detected in entities.",
            )

    if intent in ALLOWED_APPS and not entities.get("app_name"):
        entities = dict(entities)
        entities["app_name"] = intent
        intent = "open_app"
    elif intent == "chrome":
        return _result(command, "blocked_security", "Application is not in the allowed app list.")

    if intent in CONFIRMATION_REQUIRED_INTENTS or command.get("needs_confirmation") is True:
        if not _is_confirmed(command, entities):
            return _result(
                command,
                "needs_confirmation",
                "Confirmation required before executing this command.",
                needs_confirmation=True,
            )

    if intent == "unknown":
        return _result(
            command,
            "failed",
            command.get("error_message") or "Command not recognized or unsupported intent.",
        )

    if intent == "open_app":
        app_name = str(entities.get("app_name") or entities.get("target") or "").strip().lower()
        executable = ALLOWED_APPS.get(app_name)
        if executable is None:
            return _result(command, "blocked_security", "Application is not in the allowed app list.")
        if shutil.which(executable) is None:
            return _result(command, "failed", f"Application '{executable}' is not installed on this system.")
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
        return _result(command, "executed", None, {"output": f"Opened {app_name}"}, needs_confirmation=False)

    mapped_argv = _resolve_via_command_map(intent, entities, command)
    argv: list[str]

    if mapped_argv is not None:
        argv = mapped_argv
    elif intent == "close_app":
        app_name = str(entities.get("app_name") or entities.get("target") or "").strip().lower()
        process_name = ALLOWED_APPS.get(app_name)
        if process_name is None:
            return _result(command, "blocked_security", "Application is not in the allowed app list.")
        argv = ["pkill", "-f", process_name]

    elif intent in ("time", "show_time"):
        argv = ["date"]

    elif intent in ("disk", "disk_usage"):
        argv = ["df", "-h"]

    elif intent in ("memory", "memory_usage"):
        argv = ["free", "-h"]

    elif intent in ("screenshot", "take_screenshot"):
        argv = ["gnome-screenshot"]

    elif intent == "current_dir":
        argv = ["pwd"]

    elif intent == "list_files":
        raw_target = entities.get("path") or entities.get("folder_name") or entities.get("target")
        safe_path, err = _resolve_safe_home_path(raw_target, default_to_home=True)
        if safe_path is None:
            return _result(command, "blocked_security", err)
        argv = ["ls", safe_path]

    elif intent in ("open_folder", "open_file"):
        raw_target = (
            entities.get("path")
            or entities.get("folder_name")
            or entities.get("file_name")
            or entities.get("target")
        )
        safe_path, err = _resolve_safe_home_path(raw_target, default_to_home=(intent == "open_folder"))
        if safe_path is None:
            status_code = "blocked_security" if (err and "Security Alert" in err) else "failed"
            return _result(command, status_code, err)
        argv = ["xdg-open", safe_path]

    elif intent == "close_folder":
        argv = ["pkill", "-f", "nautilus"]

    elif intent == "close_file":
        argv = ["pkill", "-f", "gedit"]

    elif intent == "create_folder":
        raw_target = entities.get("path") or entities.get("folder_name") or entities.get("target")
        safe_path, err = _resolve_safe_home_path(raw_target, default_to_home=False)
        if safe_path is None:
            status_code = "blocked_security" if (err and "Security Alert" in err) else "failed"
            return _result(command, status_code, err)
        argv = ["mkdir", "-p", safe_path]

    elif intent == "create_file":
        raw_target = entities.get("path") or entities.get("file_name") or entities.get("target")
        safe_path, err = _resolve_safe_home_path(raw_target, default_to_home=False)
        if safe_path is None:
            status_code = "blocked_security" if (err and "Security Alert" in err) else "failed"
            return _result(command, status_code, err)
        argv = ["touch", safe_path]

    elif intent in ("copy_file", "move_file"):
        raw_src = entities.get("src") or entities.get("source") or entities.get("file_name") or entities.get("path")
        raw_dst = entities.get("dst") or entities.get("destination") or entities.get("target")
        safe_src, src_err = _resolve_safe_home_path(raw_src, default_to_home=False)
        if safe_src is None:
            status_code = "blocked_security" if (src_err and "Security Alert" in src_err) else "failed"
            return _result(command, status_code, src_err)
        safe_dst, dst_err = _resolve_safe_home_path(raw_dst, default_to_home=False)
        if safe_dst is None:
            status_code = "blocked_security" if (dst_err and "Security Alert" in dst_err) else "failed"
            return _result(command, status_code, dst_err)
        binary = "cp" if intent == "copy_file" else "mv"
        argv = [binary, safe_src, safe_dst]

    elif intent == "delete_file":
        raw_target = entities.get("path") or entities.get("file_name") or entities.get("target")
        safe_path, err = _resolve_safe_home_path(raw_target, default_to_home=False)
        if safe_path is None:
            status_code = "blocked_security" if (err and "Security Alert" in err) else "failed"
            return _result(command, status_code, err)
        if Path(safe_path) == Path.home().resolve():
            return _result(command, "blocked_security", "Security Alert: Deleting the home directory is forbidden.")
        argv = ["rm", safe_path]

    elif intent == "volume_up":
        argv = ["pactl", "set-sink-volume", "@DEFAULT_SINK@", "+10%"]

    elif intent == "volume_down":
        argv = ["pactl", "set-sink-volume", "@DEFAULT_SINK@", "-10%"]

    elif intent == "adjust_volume":
        action = str(entities.get("action") or "").strip().lower()
        val = entities.get("value")
        if action == "mute":
            argv = ["pactl", "set-sink-mute", "@DEFAULT_SINK@", "toggle"]
        elif action == "down":
            argv = ["pactl", "set-sink-volume", "@DEFAULT_SINK@", "-10%"]
        elif action == "up":
            argv = ["pactl", "set-sink-volume", "@DEFAULT_SINK@", "+10%"]
        elif val is not None and str(val).strip().lstrip("-").isdigit():
            level = max(0, min(100, int(str(val).strip())))
            argv = ["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{level}%"]
        else:
            argv = ["pactl", "set-sink-volume", "@DEFAULT_SINK@", "+10%"]

    elif intent == "lock_screen":
        argv = ["loginctl", "lock-session"]

    elif intent == "shutdown":
        argv = ["systemctl", "poweroff"]

    elif intent == "reboot":
        argv = ["systemctl", "reboot"]

    else:
        return _result(command, "failed", f"Unsupported intent: {intent!r}")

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
    return _result(command, "executed", None, extra_entities, needs_confirmation=False)
