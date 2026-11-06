import re
import json

def classify_intent(text):
    text = text.lower().strip()
    
    if any(k in text for k in ["open app", "launch", "start", "run", "open"]):
        if "folder" in text:
            folder_match = re.search(r'folder\s+(\w+)', text)
            folder_name = folder_match.group(1) if folder_match else "home"
            return {
                "intent": "open_folder",
                "entities": {"folder_name": folder_name},
                "status": "pending",
                "error_message": None
            }
        else:
            app_match = re.search(r'(firefox|gedit|terminal|nautilus|calculator|vlc)', text)
            app_name = app_match.group(1) if app_match else "unknown"
            return {
                "intent": "open_app",
                "entities": {"app_name": app_name},
                "status": "pending",
                "error_message": None
            }
    elif "list" in text or "show files" in text or "display files" in text:
        return {
            "intent": "list_files",
            "entities": {},
            "status": "pending",
            "error_message": None
        }
    elif "current dir" in text or "pwd" in text or "where am i" in text or "path" in text:
        return {
            "intent": "current_dir",
            "entities": {},
            "status": "pending",
            "error_message": None
        }
    elif "folder" in text and ("create" in text or "make" in text or "new" in text):
        folder_match = re.search(r'(?:folder|directory)\s+(\w+)', text)
        folder_name = folder_match.group(1) if folder_match else "new_folder"
        return {
            "intent": "create_folder",
            "entities": {"folder_name": folder_name},
            "status": "pending",
            "error_message": None
        }
    elif "file" in text and ("create" in text or "make" in text or "touch" in text):
        file_match = re.search(r'file\s+([\w\.]+)', text)
        file_name = file_match.group(1) if file_match else "new_file.txt"
        return {
            "intent": "create_file",
            "entities": {"file_name": file_name},
            "status": "pending",
            "error_message": None
        }
    elif "copy" in text or "duplicate" in text:
        file_match = re.search(r'file\s+([\w\.]+)', text)
        file_name = file_match.group(1) if file_match else "sample.txt"
        return {
            "intent": "copy_file",
            "entities": {"file_name": file_name},
            "status": "pending",
            "error_message": None
        }
    elif "move" in text or "relocate" in text or "transfer" in text:
        file_match = re.search(r'file\s+([\w\.]+)', text)
        file_name = file_match.group(1) if file_match else "sample.txt"
        return {
            "intent": "move_file",
            "entities": {"file_name": file_name},
            "status": "pending",
            "error_message": None
        }
    elif ("delete" in text or "remove" in text or "erase" in text) and "folder" not in text:
        file_match = re.search(r'file\s+([\w\.]+)', text)
        file_name = file_match.group(1) if file_match else "sample.txt"
        return {
            "intent": "delete_file",
            "entities": {"file_name": file_name},
            "status": "pending",
            "error_message": None
        }
    elif "time" in text or "clock" in text:
        return {
            "intent": "show_time",
            "entities": {},
            "status": "pending",
            "error_message": None
        }
    elif "volume up" in text or "increase volume" in text or "raise" in text:
        return {
            "intent": "volume_up",
            "entities": {},
            "status": "pending",
            "error_message": None
        }
    elif "volume down" in text or "decrease volume" in text or "lower" in text or "turn down" in text:
        return {
            "intent": "volume_down",
            "entities": {},
            "status": "pending",
            "error_message": None
        }
    elif "disk" in text or "storage" in text or "space" in text:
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
    elif "screenshot" in text or "capture" in text or "snapshot" in text:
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
