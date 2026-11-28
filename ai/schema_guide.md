# Data schema guide (AI team)

Every module passes the same JSON. The machine-readable version is `ai/intents_schema.json`.

```json
{
  "text": "delete file notes.txt",
  "intent": "delete_file",
  "confidence": 0.99,
  "entities": { "file_name": "notes.txt" },
  "status": "pending",
  "needs_confirmation": true,
  "error_message": null
}
```

## Approved intents (21 + unknown)

| Group | Intents |
|---|---|
| Apps | `open_app`, `close_app` |
| Files and folders | `open_folder`, `create_folder`, `list_files`, `current_dir`, `open_file`, `create_file`, `copy_file`, `move_file`, `delete_file` |
| System info | `show_time`, `disk_usage`, `memory_usage`, `screenshot` |
| Sound | `volume_up`, `volume_down`, `adjust_volume` |
| Session | `lock_screen`, `shutdown`, `reboot` |
| Fallback | `unknown` (never executed) |

Older names (`time`, `disk`, `memory`, `calculator`, ...) are still accepted by the schema and mapped by `os_security/command_map.py`.

## Entities

| Key | Used by | Example |
|---|---|---|
| `app_name` | open_app, close_app | `firefox` |
| `folder_name` | open_folder, create_folder, list_files | `documents` |
| `file_name` | open_file, create_file, delete_file, copy_file, move_file | `notes.txt` |
| `destination` | copy_file, move_file | `downloads` |
| `action` | adjust_volume | `mute` or `unmute` |
| `value` | adjust_volume | `50` (0-100) |
| `output` | set by the executor | command output text |

## Status values

`pending` (ready) - `needs_confirmation` (waiting for the user) - `executed` - `blocked_security` - `failed`.
Intents that always ask first: `delete_file`, `move_file`, `shutdown`, `reboot`, `lock_screen`.
