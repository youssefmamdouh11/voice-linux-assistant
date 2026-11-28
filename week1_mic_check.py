"""WEEK 1 - Speech & Audio: project setup + microphone check.

Save as:  speech/week1_mic_check.py   (run commands from the repo ROOT)

Usage:
    python speech/week1_mic_check.py setup                 # folders, empty files, .gitignore
    python speech/week1_mic_check.py mic                   # list devices, record 4 s, check level
    python speech/week1_mic_check.py mic --device 2        # use a specific input device

Install commands (Ubuntu 22.04) - printed again by 'setup':
    sudo apt update && sudo apt install -y python3-venv python3-pip libportaudio2 ffmpeg
    python3 -m venv venv && source venv/bin/activate
    pip install --upgrade pip
    pip install openai-whisper sounddevice numpy jiwer pytest
"""
import argparse
import os
import wave

SAMPLE_RATE = 16000  # Whisper expects 16 kHz mono

FOLDERS = ["speech", "tests", "docs", "data/testset"]
EMPTY_FILES = [
    "speech/__init__.py",
    "speech/audio_capture.py",
    "speech/wake_word.py",
]
GITIGNORE_LINES = ["data/", "*.wav", "venv/", "__pycache__/"]

INSTALL_HELP = """
Now install the dependencies:
  sudo apt update && sudo apt install -y python3-venv python3-pip libportaudio2 ffmpeg
  python3 -m venv venv && source venv/bin/activate
  pip install --upgrade pip
  pip install openai-whisper sounddevice numpy jiwer pytest
"""


# ---------------------------------------------------------------- setup
def cmd_setup(_args) -> None:
    for folder in FOLDERS:
        os.makedirs(folder, exist_ok=True)
    for path in EMPTY_FILES:
        open(path, "a").close()  # create if missing, never overwrite

    existing = []
    if os.path.exists(".gitignore"):
        with open(".gitignore", encoding="utf-8") as f:
            existing = [line.strip() for line in f]
    with open(".gitignore", "a", encoding="utf-8") as f:
        for line in GITIGNORE_LINES:
            if line not in existing:
                f.write(line + "\n")

    print("Folders and empty files are ready; .gitignore updated.")
    print(INSTALL_HELP)


# ---------------------------------------------------------------- mic check
def save_wav(path: str, audio, sample_rate: int = SAMPLE_RATE) -> None:
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)  # int16
        wf.setframerate(sample_rate)
        wf.writeframes(audio.tobytes())


def cmd_mic(args) -> None:
    import numpy as np
    import sounddevice as sd

    print("Available audio devices:\n")
    print(sd.query_devices())
    print(f"\nRecording {args.seconds:.0f} s - say: 'open the documents folder' ...")

    audio = sd.rec(
        int(args.seconds * SAMPLE_RATE),
        samplerate=SAMPLE_RATE,
        channels=1,
        dtype="int16",
        device=args.device,
    )
    sd.wait()
    audio = audio.reshape(-1)
    save_wav(args.out, audio)

    x = audio.astype(np.float32) / 32768.0
    rms = float(np.sqrt(np.mean(x ** 2)))
    peak = float(np.max(np.abs(x)))
    print(f"Saved: {args.out}")
    print(f"RMS level: {rms:.4f} | Peak: {peak:.3f}")

    if peak < 0.05:
        print("WARNING: very quiet or silent. Check the input device / mic volume.")
    elif peak > 0.99:
        print("WARNING: clipping. Lower the mic gain.")
    else:
        print("Level looks OK. Play the file back and make sure the voice is clear.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("setup", help="create folders, empty files, .gitignore").set_defaults(func=cmd_setup)

    mic = sub.add_parser("mic", help="test the microphone")
    mic.add_argument("--device", type=int, default=None, help="input device index")
    mic.add_argument("--seconds", type=float, default=4.0)
    mic.add_argument("--out", default="mic_test.wav")
    mic.set_defaults(func=cmd_mic)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
