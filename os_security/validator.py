import json
import os
import re
from pathlib import Path

PENDING = "pending"
NEEDS_CONFIRMATION = "needs_confirmation"
BLOCKED = "blocked_security"
FAILED = "failed"

_DIR = Path(__file__).resolve().parent


def _load(name):
    with open(_DIR / name, encoding="utf-8") as f:
        return json.load(f)


_WHITELIST = _load("whitelist.json")
_BLACKLIST = _load("blacklist.json")

_INTENTS = _WHITELIST["intents"]
_APPS = set(_WHITELIST["allowed_apps"])
_NAME_RE = re.compile(_WHITELIST["name_rule"]["regex"])
_BLOCKED_WORDS = set(_BLACKLIST["blocked_words"])
_BLOCKED_CHARS = _BLACKLIST["blocked_chars"]
_BLOCKED_SEQS = _BLACKLIST["blocked_sequences"]
_TOKEN_RE = re.compile(r"[a-z0-9_.+-]+")
_PATH_KEYS = ("folder_name", "file_name", "destination")


def _result(output, status, message=""):
    result = dict(output) if isinstance(output, dict) else {}
    result["status"] = status
    result["error_message"] = message
    return result


def _blacklist_reason(value):
    """Return a reason string if the text contains anything blacklisted, else None."""
    lower = value.lower()
    for ch in _BLOCKED_CHARS:
        if ch in value:
            return "forbidden character found"
    for seq in _BLOCKED_SEQS:
        if seq in lower:
            return "forbidden sequence found: " + seq
    for token in _TOKEN_RE.findall(lower):
        word = token.strip(".-+_")
        if word in _BLOCKED_WORDS:
            return "forbidden word found: " + word
    return None


def _check_entity(key, value, rule):
    """Return an error message for a bad entity, or None if it is fine."""
    if not isinstance(value, str) or not value.strip():
        return "missing entity: " + key
    value = value.strip()
    if rule == "app":
        if value.lower() not in _APPS:
            return "app not allowed: " + value
    elif rule == "name":
        if ".." in value or not _NAME_RE.match(value):
            return "invalid name for " + key
    elif isinstance(rule, list):
        if value.lower() not in rule:
            return "invalid value for " + key
    return None


_CONFIRM_TEXT = {
    "delete_file": "Delete the file {file_name}?",
    "move_file": "Move {file_name} to {destination}?",
    "shutdown": "Shut down the computer?",
    "reboot": "Restart the computer?",
}


def _confirmation_message(intent, entities):
    template = _CONFIRM_TEXT.get(intent, "Are you sure you want to " + intent.replace("_", " ") + "?")
    return template.format(**{k: str(v).strip() for k, v in entities.items()})


def validate(output, home=None):
    """Validate one output dict. `home` is only for tests; the default is the user's home."""
    if not isinstance(output, dict):
        return _result({}, BLOCKED, "output is not a JSON object")

    intent = output.get("intent")
    entities = output.get("entities") if output.get("entities") is not None else {}
    text = output.get("text", "")

    if not isinstance(intent, str) or not isinstance(entities, dict):
        return _result(output, BLOCKED, "malformed output")

    # 1. blacklist: original text and every entity value (and intent name itself)
    to_scan = [intent]
    if isinstance(text, str):
        to_scan.append(text)
    for value in entities.values():
        if not isinstance(value, str):
            return _result(output, BLOCKED, "entity values must be strings")
        to_scan.append(value)
    for item in to_scan:
        reason = _blacklist_reason(item)
        if reason:
            return _result(output, BLOCKED, reason)

    # 2. unknown intent is never executed
    if intent == "unknown":
        return _result(output, FAILED, "command not understood")

    # 3. whitelist
    spec = _INTENTS.get(intent)
    if spec is None:
        return _result(output, BLOCKED, "intent not in whitelist: " + intent)

    # 4. entities
    for key, rule in spec["entities"].items():
        problem = _check_entity(key, entities.get(key), rule)
        if problem:
            return _result(output, BLOCKED, problem)

    # 5. paths must stay inside home (realpath also resolves symlinks)
    home_real = os.path.realpath(home or os.path.expanduser("~"))
    for key in _PATH_KEYS:
        if key in spec["entities"]:
            real = os.path.realpath(os.path.join(home_real, entities[key].strip()))
            if os.path.commonpath([home_real, real]) != home_real or real == home_real:
                return _result(output, BLOCKED, "path is outside the home folder")

    # 6. confirmation
    if spec["confirm"]:
        result = _result(output, NEEDS_CONFIRMATION)
        result["confirmation_message"] = _confirmation_message(intent, entities)
        return result

    return _result(output, PENDING)
