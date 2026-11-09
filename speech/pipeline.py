mport os
import subprocess
import sys

from stt_whisper import transcribe_audio

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
AUDIO_FILE = os.path.join(BASE_DIR, "test.wave")


def run_pipeline():
    if os.path.exists(AUDIO_FILE):
        os.remove(AUDIO_FILE)

    subprocess.run([sys.executable, "audio_capture.py"], cwd=BASE_DIR)

    if not os.path.exists(AUDIO_FILE):
        return {"status": "no speech", "text": ""}

    text = transcribe_audio(AUDIO_FILE).lower()

    if text.strip(" .!?") in ("you", "thank you", "thanks"):
        text = ""

    return {"status": "ok" if text else "empty_text", "text": text}



if __name__ == "__main__":
    print(run_pipeline())
