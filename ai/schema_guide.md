# Voice Control System - Intent & Entity JSON Schema Specification

**Author:** Nour (AI Team)  
**Project:** Voice-Controlled Linux System - Linux Helwan  
**Target Audience:** Execution Team, AI Team, GUI Team  

---

## 1. Overview
This document defines the unified JSON contract between the Speech/AI processing pipeline and the OS Execution/GUI layer. All predicted intents and extracted entities from Whisper/NLU MUST be formatted strictly according to this schema.

---

## 2. Standard Master JSON Schema Definition

```json
{
  "text": "original transcription string from Whisper",
  "intent": "intent_name",
  "confidence": 0.95,
  "entities": {
    "app_name": null,
    "folder_name": null,
    "file_name": null,
    "path": null,
    "action": null,
    "value": null,
    "target": null
  },
  "status": "pending",
  "error_message": null
}
```

### Key Field Descriptions:
* **`text`** *(string)*: Raw text output from Whisper ASR.
* **`intent`** *(string)*: Classified intent name (1 of 10 supported intents).
* **`confidence`** *(float, 0.0 to 1.0)*: Confidence score of intent classification.
* **`entities`** *(object)*: Map of extracted parameters (unsupported entities for a specific intent set to `null`).
* **`status`** *(string)*: Execution lifecycle status (`pending`, `executed`, `blocked_security`, `failed`).
* **`error_message`** *(string|null)*: Details if execution failed or was blocked by OS Security.

---

## 3. Intents & Entities Breakdown

### 1. `open_app`
* **Entities:** `app_name` (string)
* **Example JSON:**
```json
{
  "text": "open chrome browser",
  "intent": "open_app",
  "confidence": 0.98,
  "entities": {
    "app_name": "chrome"
  }
}
```

### 2. `close_app`
* **Entities:** `app_name` (string)
* **Example JSON:**
```json
{
  "text": "close terminal",
  "intent": "close_app",
  "confidence": 0.96,
  "entities": {
    "app_name": "terminal"
  }
}
```

### 3. `create_folder`
* **Entities:** `folder_name` (string), `path` (string|null)
* **Example JSON:**
```json
{
  "text": "make folder called linux_project on desktop",
  "intent": "create_folder",
  "confidence": 0.94,
  "entities": {
    "folder_name": "linux_project",
    "path": "~/Desktop"
  }
}
```

### 4. `delete_file`
* **Entities:** `file_name` (string), `path` (string|null)
* **Example JSON:**
```json
{
  "text": "remove file test.txt",
  "intent": "delete_file",
  "confidence": 0.92,
  "entities": {
    "file_name": "test.txt",
    "path": null
  }
}
```

### 5. `adjust_volume`
* **Entities:** `action` ("increase" | "decrease" | "set" | "mute" | "unmute"), `value` (integer|null)
* **Example JSON:**
```json
{
  "text": "set volume to 70 percent",
  "intent": "adjust_volume",
  "confidence": 0.97,
  "entities": {
    "action": "set",
    "value": 70
  }
}
```

### 6. `adjust_brightness`
* **Entities:** `action` ("increase" | "decrease" | "set"), `value` (integer|null)
* **Example JSON:**
```json
{
  "text": "increase brightness",
  "intent": "adjust_brightness",
  "confidence": 0.95,
  "entities": {
    "action": "increase",
    "value": null
  }
}
```

### 7. `system_control`
* **Entities:** `action` ("shutdown" | "reboot" | "lock" | "sleep" | "logout")
* **Example JSON:**
```json
{
  "text": "lock screen",
  "intent": "system_control",
  "confidence": 0.99,
  "entities": {
    "action": "lock"
  }
}
```

### 8. `take_screenshot`
* **Entities:** None
* **Example JSON:**
```json
{
  "text": "capture screen",
  "intent": "take_screenshot",
  "confidence": 0.98,
  "entities": {}
}
```

### 9. `check_system_status`
* **Entities:** `target` ("cpu" | "ram" | "battery" | "disk" | "general")
* **Example JSON:**
```json
{
  "text": "show battery percentage",
  "intent": "check_system_status",
  "confidence": 0.93,
  "entities": {
    "target": "battery"
  }
}
```

### 10. `unknown`
* **Entities:** None
* **Example JSON:**
```json
{
  "text": "what is the weather today",
  "intent": "unknown",
  "confidence": 0.30,
  "entities": {},
  "error_message": "Command not recognized"
}
```