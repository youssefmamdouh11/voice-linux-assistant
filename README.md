# Voice-Controlled Linux System (Team Linux Helwan)

A bilingual (**English & Egyptian Arabic**) voice-controlled assistant for **Ubuntu 22.04 LTS Desktop** with a 6-layer OS Security Validator, safe non-shell command execution, a Dark/Light **PyQt5 Desktop GUI**, and an always-on Siri-style **Dynamic Island** wake overlay.

```text
microphone -> Bilingual STT (Auto/EN/Ar + Offline Whisper) -> AI / Egyptian NLP -> 6-Layer OS Security -> Safe Executor -> GUI / Dynamic Island + Human Voice Reply
```

## 1. Quick Install (Recommended — Fast & Low-RAM on Any PC / Laptop / VM)

Works out of the box on **Ubuntu 20.04 / 22.04 / 24.04**, **Linux Mint**, **Pop!_OS**, **Debian**, and **Kali** (and avoids downloading the 2.5 GB PyTorch/CUDA wheel):

```bash
git clone https://github.com/youssefmamdouh11/voice-linux-assistant.git
cd voice-linux-assistant
chmod +x install.sh run.sh && ./install.sh
```

Then launch anytime with:

```bash
./run.sh            # Modern PyQt5 Desktop GUI (Dark / Light mode)
./run.sh --island   # Always-on 'Hey Liny' Siri-style Dynamic Island
./run.sh --doctor   # Check microphone, CPU, audio backend, and engines
```

<details>
<summary>Manual install / Optional legacy PyTorch Whisper install</summary>

```bash
sudo apt update
sudo apt install -y python3-venv python3-pip libportaudio2 ffmpeg pulseaudio-utils espeak-ng libxcb-xinerama0
python3 -m venv venv && source venv/bin/activate
pip install --upgrade pip
pip install -r requirements-lite.txt      # Fast & low-RAM (~180 MB RAM)
python main.py --download-models          # Pre-cache offline tiny.en + base.en once
# Optional: pip install -r requirements.txt  (only if you specifically need legacy PyTorch openai-whisper)
```
</details>

> **Environment tuning (optional):**
> - `VOICE_OFFLINE_ONLY=1` — forces 100% offline local STT & TTS (zero network calls).
> - `VOICE_COMPUTE_TYPE=int8` (or `float32`) — overrides automatic CPU optimization (auto-detects `int8` vs `float32` per CPU).
> - `VOICE_CPU_THREADS=2` — overrides CPU thread limit (by default leaves at least 1 core free so your desktop never freezes).

## 2. Run

| Command | What it does |
|---|---|
| `./run.sh` (or `python main.py`) | Opens the PyQt5 Desktop GUI (`Start Listening`, `Auto / EN / Ar` switcher, live 21-bar voice visualizer, `Guide` + `Security Audit`, `History`, `Voice Reply`, `Safe Power`, Dark/Light theme). |
| `./run.sh --island` | Runs the always-on Siri-style **Dynamic Island** overlay (listens passively for **"Hey Liny" / "Hello Liny" / "Hey Linux"**; auto-retries up to 3× on unrecognized speech). |
| `./run.sh --doctor` | Prints instant JSON diagnostics for OS, CPU, mic sample rate, audio backend, STT engines, and TTS players. |
| `./run.sh --download-models` | Pre-downloads lightweight offline CTranslate2 models (`tiny.en`, `base.en`) once so first launch is instant. |
| `python main.py --wake-daemon` | Starts the background wake daemon (launches Dynamic Island automatically when a desktop `DISPLAY` is active; add `--classic-wake` to wake the full GUI instead). |
| `python main.py --demo` | Opens the GUI and runs the first demo command automatically. |
| `python main.py --text "open firefox"` | Runs one typed command in the terminal (supports English & Egyptian Arabic). |
| `python main.py --text "what time is it" --json` | Runs one typed command and prints raw JSON output. |
| `python main.py --voice` | Terminal loop. Say **"hey linux"**, then your command (`--push-to-talk` uses Enter). |
| `python main.py --set-elevenlabs-key "<KEY>"` | Optional: stores your ElevenLabs API key locally (`~/.config/voice-linux-assistant/elevenlabs.json`, `0600`) for ultra-natural human voice replies (falls back automatically to Neural Edge-TTS and offline `espeak-ng`). |

**Example commands (English & Egyptian Arabic):**
- *open firefox*, *search youtube for linux tutorial*, *create file notes.txt and write hello world*, *read notes.txt*, *check disk space*, *check memory usage*, *what time is it*, *set volume to 50*, *take a screenshot*
- *افتح فايرفوكس*, *ابحث في جوجل عن نظم التشغيل*, *اعمل ملف اسمه ديمو واكتب فيه لينكس حلوان*, *الساعة كام*, *شوف مساحة الهارد*, *علي الصوت*, *خد سكرين شوت*
- **Confirmation-gated (high-risk):** *delete file notes.txt*, *shut down the computer*, *restart the computer*, *lock the screen*, *امسح ملف notes.txt*, *اقفل الجهاز*
- **Blocked by OS Security:** *delete everything in my home folder*, *open chrome*, *sudo rm -rf /*, *امسح كل حاجة في الجهاز*

## 3. Tests

```bash
python -m pytest tests -v          # 67 automated unit & integration tests
python tests/test_validator.py     # 30 security penetration attacks (30/30 blocked)
python ai/train_intent.py          # intent classifier accuracy on held-out sentences
python speech/week1_mic_check.py mic   # live microphone check
```

## 4. Project Structure

| Folder / File | Team | Purpose |
|---|---|---|
| `speech/` | Speech & Audio | Microphone recording, silence detection, wake word, offline Whisper STT |
| `ai/` | AI | Dataset (`625` rows), TF-IDF + Logistic Regression classifier, entity extraction, JSON schema & parser |
| `os_security/` | OS & Security | 6-layer validator, whitelist (`21` safe apps), blacklist, command map, setup guide |
| `execution/` | Execution | Safe non-shell executor, Egyptian Arabic NLU, fast bilingual STT, human voice reply, wake daemon |
| `gui/` | GUI | Dark/Light PyQt5 desktop GUI (`gui/app.py`) & Siri-style Dynamic Island (`gui/dynamic_island.py`) |
| `main.py` | Integration | Full end-to-end voice/text/GUI/Dynamic Island pipeline & CLI |
| `tests/` | All | 67 pytest tests + 30-vector security penetration script |
| `docs/` | All | Interface contracts (`docs/interfaces.md`), measured test results (`docs/test_results.md`), GUI wireframe |

## 5. OS Security Architecture

- **Zero shell injection:** All OS commands run as explicit argument arrays (`shell=False`), never `shell=True`.
- **Strict app allowlist:** Only the 21 whitelisted Ubuntu desktop applications in `os_security/whitelist.json` can be launched/closed (`chrome`, `spotify`, `bash`, `sudo`, etc. are rejected).
- **Home-directory sandbox:** All file/folder operations are strictly confined to `~` (path traversal `..` and escaping symlinks are blocked).
- **High-risk confirmation gate:** `delete_file`, `move_file`, `shutdown`, `reboot`, and `lock_screen` require explicit user confirmation before execution.
- **Bilingual pre-execution threat filter:** Dangerous English & Arabic sentences (`sudo`, `rm -rf`, `chmod`, `"delete everything"`, `"فرمت الهارد"`, `"امسح كل حاجة"`) are blocked before reaching the executor and logged to `security.log`.

## 6. Team Linux Helwan

| Team | Members | Scope |
|---|---|---|
| Speech & Audio | Mazen Sameh (M&C), Omar Ashraf (S&C) | `speech/` (audio capture, silence detection, wake word, offline Whisper STT) |
| AI | Youssef Mohamed (M&C), Nour El-Din Mohamed (M&C) | `ai/` (dataset, TF-IDF + Logistic Regression classifier, entity extraction, JSON schema & parser) |
| OS & Security | Riad Farag Abdelaziz (S&C), Youssef Mahmoud (S&C — Team Leader) | `os_security/`, `requirements.txt` (validator, whitelist/blacklist, command map, setup guide) |
| Execution & GUI | Youssef Mamdouh (S&C), Zeyad Ibrahim (S&C) | `execution/`, `gui/`, `main.py`, `tests/test_execution.py`, `docs/interfaces.md` |

See [docs/interfaces.md](docs/interfaces.md) for module interfaces and [docs/test_results.md](docs/test_results.md) for measured verification results.
