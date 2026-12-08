#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$REPO_DIR"

echo "============================================================"
echo " Voice-Controlled Linux System — Universal Fast Installer"
echo "============================================================"

# 1. Install essential system libraries (PortAudio, FFmpeg, PulseAudio, Qt xcb, espeak-ng)
if command -v apt-get >/dev/null 2>&1; then
  echo "[1/4] Installing required Ubuntu/Debian system packages..."
  sudo apt-get update -qq
  # Core packages guaranteed on Ubuntu 20.04 / 22.04 / 24.04 / Mint / Debian / Kali
  sudo apt-get install -y -qq \
    python3-venv python3-pip libportaudio2 ffmpeg pulseaudio-utils espeak-ng \
    libxcb-xinerama0 libgl1 || true
  # Optional packages (names vary across Ubuntu 22.04 vs 24.04)
  for opt_pkg in libxcb-cursor0 gnome-screenshot mpg123; do
    sudo apt-get install -y -qq "$opt_pkg" >/dev/null 2>&1 || true
  done
else
  echo "[1/4] Non-Debian distro detected — ensure python3, portaudio, ffmpeg, and espeak-ng are installed."
fi

# 2. Create virtual environment & install lightweight dependencies (zero 2.5GB CUDA bloat!)
echo "[2/4] Creating Python venv & installing fast low-RAM dependencies..."
if [ ! -d "$REPO_DIR/venv" ]; then
  python3 -m venv "$REPO_DIR/venv"
fi
"$REPO_DIR/venv/bin/pip" install --upgrade pip -q
"$REPO_DIR/venv/bin/pip" install -r "$REPO_DIR/requirements-lite.txt"

# 3. Pre-download compact offline CTranslate2 models once so first launch is instant (<1s)
echo "[3/4] Pre-caching lightweight offline speech models (tiny.en + base.en)..."
"$REPO_DIR/venv/bin/python" "$REPO_DIR/main.py" --download-models || \
  echo "  (Skipped model pre-download — online HD STT still works and models will cache later.)"

# 4. Run built-in hardware/audio/GUI health check
echo "[4/4] Running system diagnostics (--doctor)..."
"$REPO_DIR/venv/bin/python" "$REPO_DIR/main.py" --doctor

chmod +x "$REPO_DIR/run.sh" 2>/dev/null || true

echo ""
echo "============================================================"
echo " Setup Complete! Launch anytime with:"
echo "   ./run.sh            -> Modern PyQt5 Desktop GUI"
echo "   ./run.sh --island   -> Always-on 'Hey Liny' Dynamic Island"
echo "   ./run.sh --doctor   -> Re-check mic, CPU, and engines"
echo "============================================================"
