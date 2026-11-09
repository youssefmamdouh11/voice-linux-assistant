"""
Command Mapping Module (os_security/command_map.py) — Linux Helwan.
Maps validated intents and entities to safe Linux argument lists (shell=False)
based on os_security/whitelist.json.
"""
import json
import os
from typing import Any

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WHITELIST_PATH = os.path.join(BASE_DIR, "whitelist.json")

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

INTENT_ALIASES: dict[str, str] = {
    "time": "show_time",
    "get_date": "show_time",
    "disk": "disk_usage",
    "disk_space": "disk_usage",
    "memory": "memory_usage",
    "cpu_ram_usage": "memory_usage",
    "take_screenshot": "screenshot",
    "get_current_dir": "current_dir",
}


def load_whitelist() -> dict[str, Any]:
    if os.path.exists(WHITELIST_PATH):
        with open(WHITELIST_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def get_command(intent: str, entities: dict[str, Any] | None = None) -> list[str] | None:
    """Return a safe argument list for subprocess (shell=False) or None if unmapped."""
    entities = entities or {}
    canonical = INTENT_ALIASES.get(intent, intent)

    if canonical == "open_app":
        app = str(entities.get("app_name") or entities.get("target") or "").strip().lower()
        exe = ALLOWED_APPS.get(app)
        return [exe] if exe else None

    if canonical == "close_app":
        app = str(entities.get("app_name") or entities.get("target") or "").strip().lower()
        exe = ALLOWED_APPS.get(app)
        return ["pkill", "-f", exe] if exe else None

    if canonical == "show_time":
        return ["date"]
    if canonical == "disk_usage":
        return ["df", "-h"]
    if canonical == "memory_usage":
        return ["free", "-h"]
    if canonical == "screenshot":
        return ["gnome-screenshot"]
    if canonical == "current_dir":
        return ["pwd"]
    if canonical == "volume_up":
        return ["pactl", "set-sink-volume", "@DEFAULT_SINK@", "+10%"]
    if canonical == "volume_down":
        return ["pactl", "set-sink-volume", "@DEFAULT_SINK@", "-10%"]
    if canonical == "lock_screen":
        return ["loginctl", "lock-session"]
    if canonical == "shutdown":
        return ["systemctl", "poweroff"]
    if canonical == "reboot":
        return ["systemctl", "reboot"]
    if canonical == "system_control":
        action = str(entities.get("action") or "").strip().lower()
        if action == "shutdown":
            return ["systemctl", "poweroff"]
        if action == "reboot":
            return ["systemctl", "reboot"]
        if action == "lock":
            return ["loginctl", "lock-session"]
    return None


def map_command(command: dict[str, Any]) -> list[str] | None:
    """Map a shared command dictionary to an argv list."""
    if not isinstance(command, dict):
        return None
    intent = str(command.get("intent") or "")
    entities = command.get("entities")
    if not isinstance(entities, dict):
        entities = {}
    return get_command(intent, entities)

