# Test results (measured)

Run on **Ubuntu 22.04 LTS (WSL2, Python 3.10.12)** against branch `feature/execution-gui-youssef`, using typed commands and mocked audio/desktop hooks where noted (no live microphone, no Whisper model weights loaded during unit tests).

## Automated tests: 53 test functions, all passing

| File | Tests | What it checks |
|---|---|---|
| `tests/test_ai.py` | 7 | 28 typed sentences map to the right intent, 14 entity extractions, accuracy on 88 new sentences, unrelated sentences become `unknown`, clear error when a name is missing, confirmation flags, the parser never crashes |
| `tests/test_ai_schema.py` | 19 | JSON schema validation: valid cases, missing entities, unknown intents, wrong types |
| `tests/test_execution.py` | 12 | All system info intents & aliases, full file/folder lifecycle (`mkdir`, `touch`, `ls`, `cp`, `mv`, `rm`), confirmation gate for all 6 high-risk intents (`delete_file`, `move_file`, `shutdown`, `reboot`, `lock_screen`, `system_control`), app whitelist & non-blocking `Popen`, safe `close_app` self-PID protection, path traversal & symlink-escape blocks, shell operator injection defense, read-only & non-existent edge cases, `adjust_volume` (`mute`/`unmute`/levels), GUI helper & Safe Power Mode logic, and a **30-command end-to-end integration sheet** |
| `tests/test_main.py` | 4 | Real execution of harmless commands, create and delete with confirmation, blocked demo scenes, empty and unknown input |
| `tests/test_security.py` | 5 | 30 dangerous spoken sentences never reach the executor, 19 normal commands are approved, risky ones ask for confirmation |
| `tests/test_speech.py` | 6 | Silence detection logic, text cleanup, wake phrase, wake word loop, pipeline wrapper (fake audio) |
| `tests/test_validator.py` | script | 30 attack payloads against the validator: **30 of 30 blocked (100.00%)** |

## GUI Verification (PyQt5 Obsidian Aurora on Ubuntu 22.04 WSLg Wayland)

- Modern PyQt5 **Obsidian Aurora** Dark / Pearl Light GUI (`VoiceAssistantWindow` with custom 60-FPS `QPainter` 3D Glowing Voice Orb + 28-bar reactive waveform) instantiated and visually verified via rendered PNG previews (Dark Mode, Listening State, Light Mode) on Ubuntu 22.04 LTS.
- Verified live rendering of executed (`date`, `free -h`, `df -h`, `open firefox`) and security-blocked (`delete everything in my home folder`) commands, live session counters, clickable Command History cards, Dark/Light theme switching, and offline Whisper + microphone bridge readiness.

## Intent classifier (TF-IDF + Logistic Regression)

| Measure | Result |
|---|---|
| Training rows (`ai/dataset/commands.csv`) | 625 (21 intents + unknown) |
| Accuracy on 88 new sentences (`python3 ai/train_intent.py`) | 100.0% |
| 5-fold cross-validation on the training data | 80.5% |

The 88 sentences were written by the team and were also used to choose the model settings, so 100% is optimistic.
The honest number comes from real Whisper output: add recorded sentences to `commands.csv` and measure again.

## Not measured yet (needs full Ubuntu Desktop hardware & team session)

- Whisper accuracy per model and per speaker (`speech/week2_testset_benchmark.py`)
- Live microphone audio capture and `"hey linux"` wake word on real spoken audio
- Launching/closing real Ubuntu Desktop GUI applications (`firefox`, `gedit`, `gnome-terminal`, `nautilus`, `gnome-calculator`, `vlc`, `gnome-screenshot`, `pactl`)
- The 100-command full-team voice test session and live demo rehearsal
