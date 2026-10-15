# Voice-Controlled Linux System

A team Operating Systems project that aims to let users control a Linux desktop using voice commands, with an explicit security-validation layer between AI interpretation and OS execution.

## Architecture

Speech & Audio -> AI intent parsing -> OS & Security validation -> Execution -> GUI

The shared module contract is documented in [docs/interfaces.md](docs/interfaces.md). Week 2 implementation scope and remaining work are tracked in [docs/week2_status.md](docs/week2_status.md).

## Development environment

Target environment: Ubuntu 22.04 and Python 3.10+.

```bash
sudo apt update
sudo apt install -y python3-pip python3-venv portaudio19-dev
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

## Run tests

From the repository root, with the virtual environment activated:

```bash
python -m pytest -q
```

The tests mock OS subprocess calls and should not run destructive commands. The project is still under development; the full voice-to-GUI pipeline is not yet implemented.

## Team workflow

- `main`: stable work only.
- `develop`: shared integration branch.
- `feature/*` or task-specific branches: individual changes.
- Open pull requests into `develop`; review and test before merging.
