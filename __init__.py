"""Speech & Audio package.

Public function used by main.py (Speech & Audio -> AI):
    from speech import listen_and_transcribe
    text = listen_and_transcribe()      # e.g. "open chrome"

Rule from the project plan: it never crashes. On any problem it returns "".
"""
import logging

logger = logging.getLogger(__name__)


def listen_and_transcribe(device=None) -> str:
    """Record one command (stops on silence), run local Whisper, return clean text."""
    try:
        # imported here so `import speech` stays light for the other teams' tests
        from .audio_capture import record_until_silence
        from .stt_whisper import transcribe_audio

        audio = record_until_silence(device=device)
        if audio.size == 0:
            return ""
        return transcribe_audio(audio)
    except Exception:
        logger.exception("listen_and_transcribe failed")
        return ""
