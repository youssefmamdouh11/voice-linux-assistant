"""AI parser (owner: Nour El-Din Mohamed): classifier output -> the agreed JSON.

parse_voice_command(text)            -> dict   used by main.py:  text -> intent + entities
parse_and_validate(data, schema)     -> dict   checks a JSON against ai/intents_schema.json
Both always return a valid dict, even on bad input (the project rule: never crash).
"""
import json
import os

try:
    from ai.intent_classifier import classify_intent, NEEDS_CONFIRMATION
except ImportError:  # run from inside ai/
    from intent_classifier import classify_intent, NEEDS_CONFIRMATION

SCHEMA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "intents_schema.json")

# Intents that must ask the user before running (one list, shared with the classifier).
CONFIRMATION_INTENTS = NEEDS_CONFIRMATION

_TYPES = {"string": str, "number": (int, float), "integer": int, "object": dict, "boolean": bool, "null": type(None)}


def _type_ok(value, allowed):
    allowed = allowed if isinstance(allowed, list) else [allowed]
    for name in allowed:
        expected = _TYPES[name]
        if isinstance(value, bool) and name in ("number", "integer"):
            continue
        if isinstance(value, expected):
            return True
    return False


def _failed(text, message, intent="unknown"):
    return {"text": text or "", "intent": intent, "confidence": 0.0, "entities": {},
            "status": "failed", "error_message": message, "needs_confirmation": False}


def _load_schema(path):
    with open(path or SCHEMA_PATH, encoding="utf-8") as f:
        return json.load(f)


def parse_and_validate(data, schema_path=None):
    """Validate `data` against the JSON schema (no extra libraries needed) and add the flags."""
    try:
        schema = _load_schema(schema_path)
    except (OSError, ValueError):
        schema = _load_schema(None)

    if not isinstance(data, dict):
        return _failed("", "Parser Error: input must be a JSON object.")
    text = data.get("text", "") if isinstance(data.get("text"), str) else ""

    for key in schema.get("required", []):
        if key not in data:
            return _failed(text, f"Parser Error: missing required key '{key}'.")

    props = schema["properties"]
    for key, rule in props.items():
        if key in data and key != "entities":
            if not _type_ok(data[key], rule["type"]):
                return _failed(text, f"Parser Error: '{key}' has the wrong type.")
    intent = data["intent"]
    if intent not in props["intent"]["enum"]:
        return _failed(text, f"Parser Error: intent '{intent}' is not in the approved list.")
    conf_rule = props["confidence"]
    if not conf_rule["minimum"] <= data["confidence"] <= conf_rule["maximum"]:
        return _failed(text, "Parser Error: confidence must be between 0 and 1.", intent)
    if "status" in data and data["status"] not in props["status"]["enum"]:
        return _failed(text, "Parser Error: invalid status value.", intent)

    entities = data["entities"]
    if not isinstance(entities, dict):
        return _failed(text, "Parser Error: entities must be an object.", intent)
    entity_props = props["entities"]["properties"]
    for key, value in entities.items():
        if key not in entity_props:
            return _failed(text, f"Parser Error: unknown entity '{key}'.", intent)
        if not _type_ok(value, entity_props[key]["type"]):
            return _failed(text, f"Parser Error: entity '{key}' has the wrong type.", intent)

    result = dict(data)
    result.setdefault("status", "pending")
    result.setdefault("error_message", None)
    result["needs_confirmation"] = intent in CONFIRMATION_INTENTS
    if intent == "unknown":
        result["status"] = "failed"
        result["error_message"] = result.get("error_message") or "Command not recognized"
    return result


def validate_nlu_output(nlu_json, raw_text=""):
    """Keep the old name: makes sure the classifier output has all the shared fields."""
    required = ["intent", "entities", "status", "error_message"]
    if not isinstance(nlu_json, dict) or not all(k in nlu_json for k in required):
        return _failed(raw_text, "Parser Error: Invalid JSON schema structure.")
    if not isinstance(nlu_json["entities"], dict):
        return _failed(raw_text, "Parser Error: entities must be an object.")
    nlu_json.setdefault("text", raw_text or "")
    nlu_json.setdefault("confidence", 0.0)
    nlu_json.setdefault("needs_confirmation", False)
    return nlu_json


def parse_voice_command(raw_text):
    """Spoken or typed sentence -> the shared JSON (never raises)."""
    try:
        classified = classify_intent(raw_text)
    except Exception:
        return _failed(raw_text, "Parser Error: classifier failed.")
    return validate_nlu_output(classified, raw_text)


if __name__ == "__main__":
    print(json.dumps(parse_voice_command("please open firefox"), indent=2))
