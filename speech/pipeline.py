"""Compatibility wrapper (Speech & Audio team).

run_pipeline() records one command, transcribes it with Whisper and returns
    {"status": "ok" | "no_speech", "text": "<cleaned lowercase text>"}
The real work is done by speech.listen_and_transcribe() (audio_capture.py + stt_whisper.py).
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))


def run_pipeline(device=None) -> dict:
    from speech import listen_and_transcribe

    text = listen_and_transcribe(device)
    if not text:
        return {"status": "no_speech", "text": ""}
    return {"status": "ok", "text": text}


if __name__ == "__main__":
    print("Speak now ...")
    print(run_pipeline())
