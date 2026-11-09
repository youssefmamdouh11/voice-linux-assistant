import json
try:
    from ai.intent_classifier import classify_intent
except ImportError:
    from intent_classifier import classify_intent


def parse_voice_command(raw_text):
    classified_data = classify_intent(raw_text)
    if isinstance(classified_data, dict):
        classified_data.setdefault("text", raw_text or "")
        classified_data.setdefault("confidence", 0.90 if classified_data.get("intent") != "unknown" else 0.0)
    validated_output = validate_nlu_output(classified_data, raw_text)
    return validated_output


def validate_nlu_output(nlu_json, raw_text=""):
    required_keys = ["intent", "entities", "status", "error_message"]

    if not isinstance(nlu_json, dict) or not all(key in nlu_json for key in required_keys):
        return {
            "text": raw_text or "",
            "intent": "unknown",
            "confidence": 0.0,
            "entities": {},
            "status": "failed",
            "error_message": "Parser Error: Invalid JSON schema structure."
        }

    return nlu_json


if __name__ == "__main__":
    test_input = "please open firefox"
    final_result = parse_voice_command(test_input)
    print(json.dumps(final_result, indent=2))
