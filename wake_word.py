"""Wake word ("hey linux") and the push-to-talk fallback (Speech & Audio team).

wait_for_wake_word()  blocks until the wake phrase is heard, then returns True.
push_to_talk()        waits for Enter (the fallback the plan allows if the wake word is unreliable).
is_wake_phrase(text)  True if the text sounds like the wake phrase (tolerates Whisper spelling slips).

How it works (offline, no extra library): record a short clip, transcribe it with the local Whisper
model, and look for the phrase. It is slower than a dedicated detector such as openWakeWord, but it
needs nothing else installed. Use push-to-talk in a noisy room.
"""
import difflib
import logging
import re

logger = logging.getLogger(__name__)

WAKE_PHRASES = ("hey linux", "hi linux", "hey linex", "hey linus", "hey lenox", "hey linnux", "a linux")
SIMILARITY = 0.80


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", (text or "").lower())).strip()


def is_wake_phrase(text: str) -> bool:
    text = _clean(text)
    if not text:
        return False
    for phrase in WAKE_PHRASES:
        if phrase in text:
            return True
    words = text.split()
    for size in (2, 3):
        for i in range(len(words) - size + 1):
            window = " ".join(words[i:i + size])
            if any(difflib.SequenceMatcher(None, window, p).ratio() >= SIMILARITY for p in WAKE_PHRASES):
                return True
    return False


def wait_for_wake_word(listen=None, transcribe=None, max_attempts=None, device=None) -> bool:
    """Loop: record a short clip -> transcribe -> look for the wake phrase.

    `listen` and `transcribe` can be replaced in tests. Returns False only when max_attempts runs out.
    """
    if listen is None:
        from .audio_capture import record_until_silence

        def listen():
            return record_until_silence(device=device, max_seconds=3.0, no_speech_timeout=30.0)

    if transcribe is None:
        from .stt_whisper import transcribe_audio as transcribe

    attempts = 0
    while max_attempts is None or attempts < max_attempts:
        attempts += 1
        try:
            audio = listen()
            if audio is None or len(audio) == 0:
                continue
            heard = transcribe(audio)
            logger.info("wake word check heard: %r", heard)
            if is_wake_phrase(heard):
                return True
        except Exception:
            logger.exception("wake word loop error")
    return False


def push_to_talk(prompt: str = "Press Enter, then speak ... ") -> None:
    input(prompt)
