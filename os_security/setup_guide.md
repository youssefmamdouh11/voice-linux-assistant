# Setup Guide & Environment Preparation

Target environment: Ubuntu 22.04, Python 3.10 or newer.

## 1. System packages

```bash
sudo apt update
sudo apt install -y python3-pip python3-venv portaudio19-dev
```

## 2. Create and activate a virtual environment

Run these commands from the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

## 3. Install the current project dependencies

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

The current requirements cover the Week 2 microphone-capture foundation. Whisper, wake-word detection, machine-learning, and GUI dependencies should be added when their modules are implemented.

## 4. Run tests

```bash
python -m pytest -q
```

Use the default microphone unless a device is explicitly configured. Do not run real shutdown, reboot, or file-deletion commands as tests.
