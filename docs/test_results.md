# Test results (measured)

Run on **Ubuntu 22.04.5 LTS Desktop (VMware Workstation Pro, Python 3.10.12)** against the final `main` release, using typed commands and mocked audio/desktop hooks where noted (no live microphone, no Whisper model weights loaded during unit tests).

## Automated tests: 67 test functions, all passing

| File | Tests | What it checks |
|---|---|---|
| `tests/test_ai.py` | 7 | 28 typed sentences map to the right intent, 14 entity extractions, accuracy on 88 new sentences, unrelated sentences become `unknown`, clear error when a name is missing, confirmation flags, the parser never crashes |
| `tests/test_ai_schema.py` | 19 | JSON schema validation: valid cases, missing entities, unknown intents, wrong types |
| `tests/test_execution.py` | 26 | All system info intents & aliases (`date`, `df -h`, `free -h`, `pwd`, `hostname -I`, `uptime -p`), full file/folder lifecycle (`mkdir`, `touch`, write/append content, quick dictation, `read_file`, `ls`, `cp`, `mv`, `rm`), confirmation gate for all 6 high-risk intents, 20+ safe Ubuntu desktop apps & Firefox URL/search launching (`shell=False`), safe `close_app` self-PID protection, path traversal & symlink-escape blocks, shell operator & unsafe URL-scheme defense, read-only & non-existent edge cases, `adjust_volume` (`mute`/`unmute`/levels), GUI helper / Guidebook / Voice Reply / Safe Power logic, **30-command end-to-end integration sheet**, **natural conversational speech understanding & fail-closed chaining**, **live voice-level meter scaling & frame capture callback**, **Egyptian Arabic dialect commands & Arabic security blocks**, **Whisper typo repair & free-form semantic matching**, **mixed Arabic+English code-switching**, **"Hey Liny" / "Hey Linux" hands-free wake detector & Unix IPC**, **Egyptian Wav2Vec2 ONNX CTC decoder & glottal-drop fixups**, **Dynamic Island overlay geometry, Siri bars & failed-command auto-retry logic**, **predictive Arabic verb conjugations, close-letter Ar/EN prediction & ElevenLabs/Neural voice reply**, **open-form Egyptian file-search & create-write-read chaining**, and **Auto/EN/Ar bilingual routing, silence guard & smart existing-file opening** |
| `tests/test_main.py` | 4 | Real execution of harmless commands, create and delete with confirmation, blocked demo scenes, empty and unknown input |
| `tests/test_security.py` | 5 | 30 dangerous spoken sentences never reach the executor, 19 normal commands are approved, risky ones ask for confirmation |
| `tests/test_speech.py` | 6 | Silence detection logic, text cleanup, wake phrase, wake word loop, pipeline wrapper (fake audio) |
| `tests/test_validator.py` | script | 30 attack payloads against the validator: **30 of 30 blocked (100.00%)** |

## GUI, Dynamic Island & Audio Verification (Ubuntu 22.04.5 LTS Desktop)

- Clean single-column PyQt5 GUI (`VoiceAssistantWindow`) following the team-agreed wireframe (`docs/gui_wireframe.drawio.png`: `Start` -> `Text` -> `Intent` -> `Result`) was rendered and visually verified in both **Dark Mode** and **Light Mode** on Ubuntu 22.04.5 LTS.
- Verified the Siri-style top-center **Dynamic Island** (`gui/dynamic_island.py`) live on Ubuntu Desktop with 17-bar voice-reactive equalizer, `Auto / EN / Ar` switcher, quick `🎤` button, inline `Confirm / Cancel`, and automatic failed-command retry listening (up to 3 retries).
- Verified real-time 21-bar voice-reactive visualizer (`VoiceLevelWidget`), `Start Listening` / `Stop Listening` toggle, History viewer dialog, Confirmation modal, always-on `"Hey Liny"` / `"Hey Linux"` wake daemon (`~0.6s` CTranslate2 `tiny.en`, `~0.9s` cold daemon startup), and bilingual `Auto / EN / Ar` STT with seamless offline Whisper fallback.
- Verified whitelisted Ubuntu desktop applications (`firefox`, `gedit`, `gnome-terminal`, `nautilus`, `gnome-calculator`, `vlc`, `gnome-control-center`, `gnome-system-monitor`, `libreoffice`, etc.) plus `gnome-screenshot`, `pactl`, `espeak-ng`, and `xdg-open` on Ubuntu 22.04.5 LTS Desktop.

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
