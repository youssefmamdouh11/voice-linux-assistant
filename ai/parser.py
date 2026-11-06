import json
from intent_classifier import classify_intent

def parse_voice_command(raw_text):
    classified_data = classify_intent(raw_text)
    validated_output = validate_nlu_output(classified_data)
    return validated_output

def validate_nlu_output(nlu_json):
    required_keys = ["intent", "entities", "status", "error_message"]
    
    if not all(key in nlu_json for key in required_keys):
        return {
            "intent": "unknown",
            "entities": {},
            "status": "failed",
            "error_message": "Parser Error: Invalid JSON schema structure."
        }
        
    return nlu_json

if __name__ == "__main__":
    test_input = "please open firefox"
    final_result = parse_voice_command(test_input)
    print(json.dumps(final_result, indent=2))
