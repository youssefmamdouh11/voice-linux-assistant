# System Interfaces Documentation

## 1. Shared Command Object (AI -> Security -> Execution -> GUI)

The command object follows `ai/intents_schema.json` and `ai/schema_guide.md` and uses these agreed fields:

- `text`: original recognized speech.
- `intent`: predicted intent name.
- `confidence`: confidence from 0.0 to 1.0.
- `entities`: extracted parameters such as `app_name`, `path`, `action`, `target`, or command `output`.
- `status`: `pending`, `executed`, `blocked_security`, `failed`, or `needs_confirmation`.
- `error_message`: error or security-block explanation, otherwise `null`.
- `needs_confirmation` (optional): boolean flag indicating whether confirmation is required before execution.

## 2. Execution Interface (`execution/executor.py`)

Function: `execute(command)`

- **Input:** the shared command object above.
- **Output:** the same shared fields, with `status` and `error_message` updated to describe the execution result (and `entities["output"]` populated when a system command returns stdout text).
- **Week 2–8 Supported Intents (20+ Intents):**
  - **App Control & Web Browsing:** `open_app`, `close_app` (20+ safe Ubuntu desktop apps including `firefox`, `gedit`, `terminal`, `nautilus`, `calculator`, `vlc`, `settings`, `system-monitor`, `libreoffice`/`writer`/`calc`/`impress`, `thunderbird`, `rhythmbox`, `shotwell`, `calendar`, `disks`, `evince`, `cheese`; plus safe `https://` website & search launching in `firefox` via `shell=False`)
  - **System Info & Diagnostics:** `time` / `show_time`, `disk` / `disk_usage`, `memory` / `memory_usage`, `get_ip`, `system_uptime`, `screenshot` / `take_screenshot`, `current_dir`
  - **File System Management (strictly sandboxed in `~`):** `list_files`, `open_folder` / `open_file`, `read_file`, `close_folder`, `close_file`, `create_folder`, `create_file` (with optional `content` write / `append`), `copy_file`, `move_file`, `delete_file`
  - **Volume & Power Management:** `volume_up`, `volume_down`, `adjust_volume`, `lock_screen`, `shutdown`, `reboot`
- **Dynamic Integration with `os_security/command_map.py`:**
  - Integrates dynamically with `os_security/command_map.py` when populated to resolve OS argument lists (`argv`).
  - Falls back cleanly to safe built-in command implementations aligned with `os_security/whitelist.json` and `ai/intents_schema.json`.
- **Confirmation Gate (`needs_confirmation`):**
  - High-risk operations (`move_file`, `delete_file`, `shutdown`, `reboot`, `lock_screen`, `system_control`) or commands with `needs_confirmation: true` require explicit confirmation (`confirmed: true` in command or entities).
  - Unconfirmed commands return `status: "needs_confirmation"` and `needs_confirmation: true` without executing system commands.
- **Execution Rules:** GUI applications (`open_app`) and desktop open targets (`open_folder`, `open_file` via `xdg-open`) are launched non-blocking via `subprocess.Popen(..., shell=False)`, `close_app` filters out the assistant's own PID/parent PID before terminating whitelisted apps, and short-lived system commands use `subprocess.run(..., shell=False)`. The executor strictly avoids `shell=True`, confines all paths inside `~` (blocking `..` and escaping symlinks), and maintains the unified JSON response shape.

## 2.1 GUI Interface (`gui/app.py`) & Hands-Free Wake Daemon (`execution/wake_daemon.py`)

- `VoiceAssistantWindow` (built with `PyQt5`, approved by the project spec `"Tkinter or PyQt5"`): Clean, intuitive Dark/Light single-column interface matching the team-agreed wireframe (`docs/gui_wireframe.drawio.png`): `Voice Linux Assistant` header with live status, `? Guide` button (searchable **Commands Guide** covering both Egyptian Arabic & English with one-click `Try` buttons + live **Security Audit Log** tab reading `security.log`), `Light / Dark` mode toggle, `Start Listening` / `Stop Listening` control with real-time 21-bar microphone loudness visualizer (`VoiceLevelWidget`) and `Auto / EN / Ar` speech language selector, compact 4-stage `Voice → AI → Security → OS Exec` latency strip, `TEXT` / `INTENT` / `RESULT` cards, `History` dialog, `Demo` cycler, offline bilingual `Voice Reply` TTS switch, `Safe Power` switch, and modal `Confirmation` dialog.
- **Egyptian Arabic & Mixed Code-Switching NLU (`execution/egyptian_nlp.py`):** Full natural Egyptian Arabic + mixed Arabic/English dialect support across all apps, Firefox websites/search, file create/write/append/read/delete/move, system diagnostics, volume, power confirmation, chaining, and Arabic OS security threat interception routed straight through `CommandValidator`.
- **Siri-Style Dynamic Island (`gui/dynamic_island.py`), Hands-Free Wake Daemon (`execution/wake_daemon.py`), HD/Offline Bilingual STT (`execution/fast_stt.py`), & Human Voice Reply (`execution/voice_reply.py`):** Background service (`python main.py --wake-daemon` / `--island`, auto-started via `~/.config/autostart/voice-linux-wake.desktop`) uses lightweight CTranslate2 `tiny.en` (`~0.6s`, zero PyTorch) to detect **`"Hello Liny"` / `"Hey Liny"` / `"Hey Linux"`**, plays a synthesized Siri chime, and drops smoothly into a voice-reactive obsidian top-center **Dynamic Island** pill with live 17-bar Siri equalizer, `Auto / EN / Ar` switcher, quick `🎤` tap-to-speak button, `🔊` voice-reply toggle, inline `Confirm / Cancel`, and **continuous retry-listening on `failed`** (stays open and re-listens automatically up to 3 times so the user can rephrase without re-waking). Pass `--classic-wake` to wake the full PyQt5 GUI instead over Unix Domain Socket (`/tmp/voice_linux_assistant_wake.sock`, `0600`). `Auto / EN / Ar` speech recognition supports high-accuracy bilingual `ar-EG` / `en-US` with automatic local offline fallback (`faster-whisper base.en` + cached Whisper `small`, or `VOICE_OFFLINE_ONLY=1`). Voice replies support **ElevenLabs** (`--set-elevenlabs-key`), Neural Egyptian/English TTS, and offline `espeak-ng` with local audio caching.
- `launch(start_handler=None, text_handler=None, voice_available=None, demo_first=False, auto_listen=False, auto_command=None)`: Entry point used by `main.py` (`python main.py`, `python main.py --demo`, `python main.py --wake-daemon`, `python main.py --auto-listen`). Auto-selects `QT_QPA_PLATFORM=wayland` under WSLg and never instantiates `QApplication` on module import so headless `pytest` stays clean.

## 3. Security & Validation Module Interface (`os_security/validator.py`)

- Validates incoming command JSON against security rules (`whitelist.json` and `blacklist.json`).
- Prevents forbidden shell operators (`;&|><$` and backticks) and path traversal outside user home directory.
- Returns `status: "blocked_security"` when security violations are detected.

## Final update: voice, parser and security (Linux Helwan)

**Voice entry points**
- `speech.listen_and_transcribe(device=None) -> str`: records until silence, transcribes with Whisper, returns cleaned lowercase text or `""`.
- `speech.wake_word.wait_for_wake_word()` waits for "hey linux". `speech.wake_word.push_to_talk()` is the fallback (press Enter).

**AI**
- `ai.parser.parse_voice_command(text) -> dict` always returns the shared fields (text, intent, confidence, entities, status, error_message, needs_confirmation).
- The approved intents, entity keys and status values are listed in `ai/schema_guide.md` and `ai/intents_schema.json`.
- Low confidence (below 0.20) becomes `unknown`.

**Security (`os_security/validator.py`)**
- `CommandValidator.validate_text(text)` checks the raw sentence (bulk delete, sudo, chmod, shell characters ...). Result: `approved` or `rejected`.
- `CommandValidator.validate(parsed)` checks the intent, entities, app list and paths. Result: `approved` or `rejected` with an `error`.
- Blacklist words match whole words only, so names such as `results.txt` and `address` are allowed.

**Pipeline (`main.py`)**
1. `check_command(text)` -> (parsed, verdict): sentence check, classifier, intent check.
2. `process_text_command(text, confirmed=False)` runs `execute()` only when the verdict is `ok`.
3. A `rejected` result becomes `status: "blocked_security"` with the reason in `error_message`.
