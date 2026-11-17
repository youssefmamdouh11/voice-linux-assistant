# Final AI & Data Standards Documentation (Linux Helwan)
**Author:** Nour (AI Team)  
**Project:** Voice-Controlled Linux System - Linux Helwan  
**Target Audience:** Execution Team, AI Team, GUI Team  

---

## 1. Overview & Architecture
The AI layer serves as the core bridge between Whisper ASR (Speech-to-Text) and the OS Execution & Security layer. The data pipeline flows as follows:
1. **Classification & Entity Extraction (`intent_classifier.py`):** Analyzes the raw audio text to extract the `intent`, `confidence` score, and associated `entities`.
2. **Validation & Processing (`parser.py`):** Validates classifier outputs against the master JSON Schema (`intents_schema.json` - Draft-07).
3. **Security & Confirmation (`needs_confirmation`):** Automatically flags sensitive or dangerous commands to trigger a user confirmation dialog on the GUI before execution.

---

## 2. Approved Master JSON Schema Structure (19 Intents)
The system officially standardizes **19 Intents** to prevent any naming conflicts across teams:

| Category | Supported Intents | Requires Confirmation (`needs_confirmation`) |
| :--- | :--- | :---: |
| **App & System Management** | `open_app`, `close_app`, `firefox`, `chrome`, `gedit`, `terminal`, `nautilus`, `calculator`, `vlc` | `false` |
| **File & Folder Operations** | `open_file`, `close_file`, `open_folder`, `close_folder` | `false` |
| **System Info & Utilities** | `time`, `disk`, `memory`, `screenshot` | `false` |
| **Sensitive / Dangerous Commands** | `delete_file`, `lock_screen` | `true` |

---

## 3. Standard JSON Payload Example (With 19 Intents Support)
```json
{
  "text": "delete test file",
  "intent": "delete_file",
  "confidence": 0.96,
  "entities": {
    "app_name": null,
    "folder_name": null,
    "file_name": "test.txt",
    "path": null,
    "action": null,
    "value": null,
    "target": null
  },
  "status": "pending",
  "needs_confirmation": true,
  "error_message": null
}
