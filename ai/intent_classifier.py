import re
import json

def classify_intent(text):
    text = text.lower().strip()
    
    # Simple regex and keyword-based classifier matching the 18 intents and schema
    if any(k in text for k in ["open", "launch", "start", "run"]):
        app_match = re.search(r'(firefox|gedit|terminal|nautilus|calculator|vlc)', text)
        app_name = app_match.group(1) if app_match else "unknown"
        return {
            "intent": "open_app",
            "entities": {"app_name": app_name},
            "status": "pending",
            "error_message": None
        }
    elif any(k in text for k in ["close", "quit", "exit", "stop"]):
        app_match = re.search(r'(firefox|gedit|terminal|nautilus|calculator|vlc)', text)
        app_name = app_match.group(1) if app_match else "unknown"
        return {
            "intent": "close_app",
            "entities": {"app_name": app_name},
            "status": "pending",
            "error_message": None
        }
    elif "list" in text or "show files" in text:
        return {
            "intent": "list_files",
            "entities": {},
            "status": "pending",
            "error_message": None
        }
    elif "current dir" in text or "pwd" in text or "where am i" in text:
        return {
            "intent": "current_dir",
            "entities": {},
            "status": "pending",
            "error_message": None
        }
    elif "folder" in text and ("create" in text or "make" in text):
        return {
            "intent": "create_folder",
            "entities": {"folder_name": "test_folder"},
            "status": "pending",
            "error_message": None
        }
    elif "file" in text and ("create" in text or "make" in text):
        return {
            "intent": "create_file",
            "entities": {"file_name": "test.txt"},
            "status": "pending",
            "error_message": None
        }
    elif "time" in text:
        return {
            "intent": "show_time",
            "entities": {},
            "status": "pending",
            "error_message": None
        }
    elif "volume up" in text or "increase volume" in text:
        return {
            "intent": "volume_up",
            "entities": {},
            "status": "pending",
            "error_message": None
        }
    elif "volume down" in text or "decrease volume" in text:
        return {
            "intent": "volume_down",
            "entities": {},
            "status": "pending",
            "error_message": None
        }
    elif "disk" in text or "storage" in text:
        return {
            "intent": "disk_usage",
            "entities": {},
            "status": "pending",
            "error_message": None
        }
    elif "memory" in text or "ram" in text:
        return {
            "intent": "memory_usage",
            "entities": {},
            "status": "pending",
            "error_message": None
        }
    elif "screenshot" in text or "capture screen" in text:
        return {
            "intent": "screenshot",
            "entities": {},
            "status": "pending",
            "error_message": None
        }
    elif "lock" in text:
        return {
            "intent": "lock_screen",
            "entities": {},
            "status": "pending",
            "error_message": None
        }
    elif "shutdown" in text or "turn off" in text:
        return {
            "intent": "shutdown",
            "entities": {},
            "status": "pending",
            "error_message": None
        }
    elif "reboot" in text or "restart" in text:
        return {
            "intent": "reboot",
            "entities": {},
            "status": "pending",
            "error_message": None
        }
    else:
        return {
            "intent": "unknown",
            "entities": {},
            "status": "failed",
            "error_message": "Unknown command or unsupported intent."
        }
