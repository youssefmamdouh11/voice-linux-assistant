"""WEEK 3 - Speech & Audio: Speech-to-Text with local Whisper.

Save as:  speech/stt_whisper.py   (this is the file the other teams import)

Public API:
    transcribe(wav_path)  -> str   # text from a 16 kHz mono WAV file
    transcribe_audio(arr) -> str   # text from a numpy array (for listen_and_transcribe)

Project rules:
  * Never crash: on any failure return "" (the AI team maps "" to UNKNOWN).
  * Output is cleaned: lowercase, no punctuation, e.g. "open chrome".
  * The model is loaded ONCE and reused.

Command line (from the repo ROOT):
    python speech/stt_whisper.py transcribe some_clip.wav
    python speech/stt_whisper.py evaluate                      # WER / exact match per speaker
    WHISPER_MODEL=small python speech/stt_whisper.py evaluate  # try another model size
    python speech/stt_whisper.py selftest                      # quick tests, no model needed
    pytest speech/stt_whisper.py -v                            # same tests with pytest
"""
import argparse
import csv
import logging
import os
import re
import sys
import time
import wave
from collections import defaultdict

import numpy as np

logger = logging.getLogger(__name__)

# ---- settings (change MODEL_SIZE / USE_PROMPT after the Week 2 benchmark) -------
MODEL_SIZE = os.environ.get("WHISPER_MODEL", "base")  # tiny | base | small
LANGUAGE = "en"            # fixed: do not let Whisper guess the language
USE_PROMPT = False         # set True if the benchmark with --prompt scored better
PROMPT = "Commands: open chrome, close firefox, documents folder, set volume to 50, shut down."
SAMPLE_RATE = 16000
MIN_SECONDS = 0.3          # shorter audio is treated as silence
NO_SPEECH_THRESHOLD = 0.6  # Whisper "no speech" probability above this -> ignore
TESTSET_DIR = "data/testset"

_model = None
_model_size = None


# ================================================================ core module
def get_model(size: str = None):
    """Load the Whisper model the first time, then reuse it."""
    global _model, _model_size
    size = size or MODEL_SIZE
    if _model is None or _model_size != size:
        import whisper  # imported here so other modules / tests start fast

        logger.info("Loading Whisper model '%s' ...", size)
        _model = whisper.load_model(size)
        _model_size = size
    return _model


def clean_text(text: str) -> str:
    """Lowercase, drop punctuation, collapse spaces. Digits are kept ('set volume to 50')."""
    text = text.lower().replace("'", "")
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def load_wav(path: str) -> np.ndarray:
    """Read a 16 kHz mono int16 WAV as float32 in [-1, 1] (no ffmpeg needed)."""
    with wave.open(path, "rb") as wf:
        if wf.getframerate() != SAMPLE_RATE or wf.getnchannels() != 1:
            raise ValueError(
                f"{path}: expected 16 kHz mono, got "
                f"{wf.getframerate()} Hz / {wf.getnchannels()} ch"
            )
        frames = wf.readframes(wf.getnframes())
    return np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0


def _to_float32(audio) -> np.ndarray:
    audio = np.asarray(audio).reshape(-1)
    if audio.dtype == np.int16:
        return audio.astype(np.float32) / 32768.0
    return audio.astype(np.float32)


def transcribe_audio(audio) -> str:
    """Transcribe a 16 kHz mono array (int16 or float32). Returns cleaned text or ""."""
    try:
        audio = _to_float32(audio)
        if audio.size < MIN_SECONDS * SAMPLE_RATE:
            return ""

        result = get_model().transcribe(
            audio,
            language=LANGUAGE,
            fp16=False,                       # CPU-friendly
            condition_on_previous_text=False,
            initial_prompt=PROMPT if USE_PROMPT else None,
        )

        # On silence/noise Whisper sometimes invents text ("thank you", "you").
        segments = result.get("segments", [])
        if segments and all(s.get("no_speech_prob", 0.0) > NO_SPEECH_THRESHOLD for s in segments):
            return ""

        return clean_text(result.get("text", ""))
    except Exception:
        logger.exception("transcribe_audio failed")
        return ""


def transcribe(wav_path: str) -> str:
    """Transcribe a WAV file. Returns cleaned text or "" on any problem."""
    try:
        return transcribe_audio(load_wav(wav_path))
    except Exception:
        logger.exception("transcribe failed for %s", wav_path)
        return ""


# ================================================================ tests (no model needed)
def test_clean_text():
    cases = {
        "Open Chrome.": "open chrome",
        "  Set volume to 50!  ": "set volume to 50",
        "What's the time?": "whats the time",
        "Create a folder named   demo,": "create a folder named demo",
        "": "",
        "...": "",
    }
    for raw, expected in cases.items():
        assert clean_text(raw) == expected, (raw, expected)


def test_missing_file_returns_empty_string():
    assert transcribe("does_not_exist.wav") == ""


def test_too_short_audio_returns_empty_string():
    audio = np.zeros(int(0.1 * SAMPLE_RATE), dtype=np.int16)
    assert transcribe_audio(audio) == ""


def test_empty_array_returns_empty_string():
    assert transcribe_audio(np.array([], dtype=np.int16)) == ""


def cmd_selftest(_args) -> None:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print(f"PASS  {t.__name__}")
    print(f"\n{len(tests)} tests passed.")


# ================================================================ evaluation
def cmd_evaluate(args) -> None:
    try:
        import jiwer
    except ImportError:
        jiwer = None

    with open(os.path.join(args.data, "ground_truth.csv"), newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    get_model()  # load once, outside the timing
    per_speaker = defaultdict(lambda: {"refs": [], "hyps": []})
    mistakes, times = [], []

    for row in rows:
        t0 = time.perf_counter()
        hyp = transcribe(os.path.join(args.data, row["file"]))
        times.append(time.perf_counter() - t0)
        ref = clean_text(row["text"])
        per_speaker[row["speaker"]]["refs"].append(ref)
        per_speaker[row["speaker"]]["hyps"].append(hyp)
        if ref != hyp:
            mistakes.append((row["speaker"], ref, hyp))

    def stats(refs, hyps):
        exact = 100 * sum(r == h for r, h in zip(refs, hyps)) / len(refs)
        wer = 100 * jiwer.wer(refs, hyps) if jiwer else float("nan")
        return wer, exact

    print(f"Model: {MODEL_SIZE} | avg {sum(times) / len(times):.2f} s/clip\n")
    print(f"{'speaker':<14}{'clips':<8}{'WER %':<9}{'exact %':<9}")
    all_refs, all_hyps = [], []
    for speaker, d in sorted(per_speaker.items()):
        wer, exact = stats(d["refs"], d["hyps"])
        print(f"{speaker:<14}{len(d['refs']):<8}{wer:<9.1f}{exact:<9.1f}")
        all_refs += d["refs"]
        all_hyps += d["hyps"]
    wer, exact = stats(all_refs, all_hyps)
    print(f"{'ALL':<14}{len(all_refs):<8}{wer:<9.1f}{exact:<9.1f}\n")

    if mistakes:
        print("Mistakes:")
        for speaker, ref, hyp in mistakes:
            print(f"  [{speaker}] expected {ref!r} -> got {hyp!r}")


# ================================================================ command line
def main() -> None:
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    tr = sub.add_parser("transcribe", help="transcribe one WAV file")
    tr.add_argument("wav")
    tr.set_defaults(func=lambda a: print(repr(transcribe(a.wav))))

    ev = sub.add_parser("evaluate", help="accuracy on the recorded test set")
    ev.add_argument("--data", default=TESTSET_DIR)
    ev.set_defaults(func=cmd_evaluate)

    sub.add_parser("selftest", help="run quick tests (no model needed)").set_defaults(func=cmd_selftest)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
