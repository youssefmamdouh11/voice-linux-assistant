# Voice-Controlled Linux System (Team Linux Helwan)

An offline voice assistant for Ubuntu 22.04. You speak a command, the system turns it into text, understands it,
checks that it is safe, runs it on Linux, and shows the result in a GUI.

```
microphone -> Whisper (speech to text) -> AI parser -> security check -> executor -> GUI / terminal
```

## 1. Install (Ubuntu 22.04)

```bash
sudo apt update
sudo apt install -y python3-venv python3-pip python3-tk libportaudio2 ffmpeg gnome-screenshot pulseaudio-utils
git clone https://github.com/youssefmamdouh11/voice-linux-assistant.git
cd voice-linux-assistant
python3 -m venv venv && source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
pip install PyQt5
```
The first run downloads the Whisper model once (about 150 MB for `base`). After that everything works offline.

## 2. Run

| Command | What it does |
|---|---|
| `python main.py` | Opens the modern PyQt5 **Obsidian Aurora** Dark/Light GUI (animated 3D Glowing Voice Orb + Waveform, Spotlight Command Bar, Quick Pills, 4-stage Pipeline Inspector, History Log). |
| `python main.py --demo` | Opens the GUI and runs the first demo command automatically. |
| `python main.py --text "open firefox"` | Runs one typed command in the terminal (no microphone). |
| `python main.py --text "what time is it" --json` | Runs one typed command and prints raw JSON output. |
| `python main.py --voice` | Terminal loop. Say **"hey linux"**, then your command. |
| `python main.py --voice --push-to-talk` | Terminal loop. Press Enter, then speak. |

Examples to say or type: *open firefox*, *close vlc*, *open the documents folder*, *create a folder named demo*,
*what time is it*, *check disk space*, *set volume to 50*, *mute the volume*, *unmute the volume*,
*take a screenshot*, *delete file notes.txt* (asks for confirmation), *shut down the computer* (asks for confirmation),
*delete everything in my home folder* (blocked).

> **Optional Offline Voice Feedback (TTS):** Install `speech-dispatcher` or `espeak-ng` (`sudo apt install -y espeak-ng`) and toggle **TTS: On** in the GUI header for spoken confirmations.

## 3. Tests

```bash
python -m pytest tests -q
python ai/train_intent.py          # classifier accuracy on new sentences
python speech/week1_mic_check.py mic   # microphone check (needs a microphone)
```

## 4. Folders

| Folder | Team | Purpose |
|---|---|---|
| `speech/` | Speech & Audio | microphone recording, silence detection, wake word, Whisper |
| `ai/` | AI | dataset, classifier, entity extraction, parser, JSON schema |
| `os_security/` | OS & Security | validator, whitelist, blacklist, command map |
| `execution/` | Execution | runs approved commands (no shell) |
| `gui/` | GUI | Tkinter window |
| `tests/` | all | automated tests |
| `docs/` | all | interfaces, test results, report |

## 5. Safety rules

* Commands run as argument lists, never with `shell=True`.
* Only the 6 allowed apps open: firefox, gedit, terminal, nautilus, calculator, vlc.
* Files and folders stay inside the home folder. Delete, move, shutdown, reboot and lock ask the user first.
* Dangerous sentences (sudo, rm -rf, "delete everything", chmod, ssh ...) are blocked before any command is chosen.

## 6. Team Linux Helwan

| Team | Members | Scope |
|---|---|---|
| Speech & Audio | Mazen Sameh (M&C), Omar Ashraf (S&C) | `speech/` (audio capture, silence detection, wake word, offline Whisper STT) |
| AI | Youssef Mohamed (M&C), Nour El-Din Mohamed (M&C) | `ai/` (dataset, TF-IDF + Logistic Regression classifier, entity extraction, JSON schema & parser) |
| OS & Security | Riad Farag Abdelaziz (S&C), Youssef Mahmoud (S&C — Team Leader) | `os_security/`, `requirements.txt` (validator, whitelist/blacklist, command map, setup guide) |
| Execution & GUI | Youssef Mamdouh (S&C), Zeyad Ibrahim (S&C) | `execution/`, `gui/`, `main.py`, `tests/test_execution.py`, `docs/interfaces.md` |

See `docs/interfaces.md` for the data formats and `docs/test_results.md` for the measured results.
