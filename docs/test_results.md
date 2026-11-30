# Test results (measured)

Run on **Ubuntu 22.04 LTS (WSL2, Python 3.10.12)** against branch `feature/execution-gui-youssef`, using typed commands and mocked audio/desktop hooks where noted (no live microphone, no Whisper model weights loaded during unit tests).

## Automated tests: 54 test functions, all passing

| File | Tests | What it checks |
|---|---|---|
| `tests/test_ai.py` | 7 | 28 typed sentences map to the right intent, 14 entity extractions, accuracy on 88 new sentences, unrelated sentences become `unknown`, clear error when a name is missing, confirmation flags, the parser never crashes |
| `tests/test_ai_schema.py` | 19 | JSON schema validation: valid cases, missing entities, unknown intents, wrong types |
| `tests/test_execution.py` | 13 | All system info intents & aliases, full file/folder lifecycle (`mkdir`, `touch`, `ls`, `cp`, `mv`, `rm`), confirmation gate for all 6 high-risk intents (`delete_file`, `move_file`, `shutdown`, `reboot`, `lock_screen`, `system_control`), app whitelist & non-blocking `Popen`, safe `close_app` self-PID protection, path traversal & symlink-escape blocks, shell operator injection defense, read-only & non-existent edge cases, `adjust_volume` (`mute`/`unmute`/levels), GUI helper & Safe Power Mode logic, **30-command end-to-end integration sheet**, and **natural conversational speech understanding** |
| `tests/test_main.py` | 4 | Real execution of harmless commands, create and delete with confirmation, blocked demo scenes, empty and unknown input |
| `tests/test_security.py` | 5 | 30 dangerous spoken sentences never reach the executor, 19 normal commands are approved, risky ones ask for confirmation |
| `tests/test_speech.py` | 6 | Silence detection logic, text cleanup, wake phrase, wake word loop, pipeline wrapper (fake audio) |
| `tests/test_validator.py` | script | 30 attack payloads against the validator: **30 of 30 blocked (100.00%)** |

## GUI Verification (PyQt5 Minimal Wireframe UI on Ubuntu 22.04 WSLg Wayland)

- Clean single-column PyQt5 GUI (`VoiceAssistantWindow`) strictly following the team-agreed wireframe (`docs/gui_wireframe.drawio.png`: `Start` -> `Text` -> `Intent` -> `Result`) was rendered and visually verified in both Dark and Light themes on Ubuntu 22.04 LTS.
- Verified live rendering of executed (`date`, `free -h`, `df -h`, `open firefox`) and security-blocked commands, History viewer dialog, Confirmation modal, and live WSL2 auto-mic selection (`Microphone Array`, 48 kHz 4-ch -> 16 kHz mono callback stream) wired into local offline Whisper `base`.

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
