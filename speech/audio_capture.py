"""WEEK 4 - Speech & Audio: record from the microphone and stop automatically on silence.

Save as:  speech/audio_capture.py

Main function:
    record_until_silence() -> np.ndarray   # int16, 16 kHz, mono; empty array if nobody spoke

How it works (simple energy-based detection, no extra libraries):
  1. Calibration: the first 0.3 s is used to measure the background noise level.
     -> The user should start speaking AFTER the listening beep / GUI "Listening" status.
  2. Start: speech begins after 3 consecutive loud frames (90 ms). A little audio
     before that (pre-roll, 300 ms) is kept so the first word is not cut.
  3. Stop: recording ends after 0.8 s of silence, or after MAX 8 s.
  4. If nobody speaks for 6 s -> returns an empty array (the caller treats it as "".)

Command line (from the repo ROOT):
    python speech/audio_capture.py                    # record one command -> last_utterance.wav
    python speech/audio_capture.py --transcribe       # ...and print the Whisper text
    python speech/audio_capture.py --threshold 0.03   # force a threshold if auto fails
    pytest speech/audio_capture.py -v                 # tests with fake audio, no mic needed
"""
import argparse
import logging
import wave
from collections import deque

import numpy as np

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16000
FRAME_MS = 30
FRAME_SAMPLES = SAMPLE_RATE * FRAME_MS // 1000  # 480 samples

MIN_THRESHOLD = 0.01   # RMS (0..1): never go below this, even in a silent room
NOISE_FACTOR = 3.0     # speech must be this many times louder than the background


def frame_rms(frame: np.ndarray) -> float:
    """Loudness of one frame, 0..1."""
    x = frame.astype(np.float32) / 32768.0
    return float(np.sqrt(np.mean(x ** 2))) if x.size else 0.0


def _empty() -> np.ndarray:
    return np.zeros(0, dtype=np.int16)


def collect_utterance(
    frames,
    threshold: float = None,
    silence_ms: int = 800,
    no_speech_timeout: float = 6.0,
    max_seconds: float = 8.0,
    pre_roll_ms: int = 300,
    calibration_ms: int = 300,
    start_ms: int = 90,
) -> np.ndarray:
    """Core logic: consume an iterator of int16 frames (FRAME_MS each) and return one utterance.
    Separated from the microphone so it can be tested with fake audio."""
    calib_n = max(1, calibration_ms // FRAME_MS)
    start_n = max(1, start_ms // FRAME_MS)
    end_n = max(1, silence_ms // FRAME_MS)
    pre_n = max(pre_roll_ms // FRAME_MS, start_n)
    max_frames = int(max_seconds * 1000 / FRAME_MS)
    timeout_frames = int(no_speech_timeout * 1000 / FRAME_MS)

    it = iter(frames)

    # 1) calibration: measure background noise
    calib = []
    for _ in range(calib_n):
        f = next(it, None)
        if f is None:
            return _empty()
        calib.append(f)
    noise = float(np.median([frame_rms(f) for f in calib]))
    if threshold is None:
        threshold = max(MIN_THRESHOLD, noise * NOISE_FACTOR)
    logger.info("noise floor %.4f -> speech threshold %.4f", noise, threshold)

    # 2) wait for speech, then record until silence
    pre = deque(calib[-pre_n:], maxlen=pre_n)
    collected = []
    started = False
    loud_run = 0
    waited = 0
    silence_run = 0

    for f in it:
        loud = frame_rms(f) > threshold
        if not started:
            waited += 1
            pre.append(f)
            loud_run = loud_run + 1 if loud else 0
            if loud_run >= start_n:
                started = True
                collected = list(pre)
            elif waited >= timeout_frames:
                return _empty()
        else:
            collected.append(f)
            silence_run = 0 if loud else silence_run + 1
            if silence_run >= end_n or len(collected) >= max_frames:
                break

    if not started:
        return _empty()

    # 3) trim the trailing silence (keep a short 200 ms tail)
    extra = silence_run - 200 // FRAME_MS
    if extra > 0:
        collected = collected[:-extra]
    return np.concatenate(collected)


def mic_frames(device=None):
    """Endless generator of int16 frames from the microphone."""
    import sounddevice as sd

    with sd.InputStream(
        samplerate=SAMPLE_RATE,
        channels=1,
        dtype="int16",
        blocksize=FRAME_SAMPLES,
        device=device,
    ) as stream:
        while True:
            data, _overflowed = stream.read(FRAME_SAMPLES)
            yield data.reshape(-1)


def record_until_silence(device=None, **kwargs) -> np.ndarray:
    """Record one spoken command from the microphone. Returns int16 audio (empty if nobody spoke)."""
    frames = mic_frames(device)
    try:
        return collect_utterance(frames, **kwargs)
    finally:
        frames.close()  # releases the microphone


def save_wav(path: str, audio: np.ndarray) -> None:
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(audio.astype(np.int16).tobytes())


# ================================================================ tests (no microphone needed)
def _to_frames(samples: np.ndarray):
    n = len(samples) // FRAME_SAMPLES
    return [samples[i * FRAME_SAMPLES:(i + 1) * FRAME_SAMPLES] for i in range(n)]


def _silence(sec: float, noise: float = 0.002):
    rng = np.random.default_rng(0)
    x = rng.normal(0, noise, int(sec * SAMPLE_RATE))
    return (x * 32768).astype(np.int16)


def _speech(sec: float, amp: float = 0.3):
    t = np.arange(int(sec * SAMPLE_RATE)) / SAMPLE_RATE
    return (amp * np.sin(2 * np.pi * 220 * t) * 32768).astype(np.int16)


def test_stops_after_silence_and_trims():
    stream = np.concatenate([_silence(0.6), _speech(1.0), _silence(3.0)])
    frames = _to_frames(stream)
    consumed = []

    def gen():
        for f in frames:
            consumed.append(1)
            yield f

    audio = collect_utterance(gen())
    seconds = len(audio) / SAMPLE_RATE
    assert 1.0 <= seconds <= 1.8, seconds            # speech + pre-roll + short tail
    assert len(consumed) < len(frames) - 30          # stopped early, did not read all 3 s


def test_no_speech_returns_empty():
    audio = collect_utterance(_to_frames(_silence(4.0)), no_speech_timeout=2.0)
    assert audio.size == 0


def test_background_noise_is_not_speech():
    audio = collect_utterance(_to_frames(_silence(4.0, noise=0.006)), no_speech_timeout=2.0)
    assert audio.size == 0


def test_max_duration_is_respected():
    stream = np.concatenate([_silence(0.5), _speech(20.0)])
    audio = collect_utterance(_to_frames(stream), max_seconds=3.0)
    assert len(audio) / SAMPLE_RATE <= 3.1


# ================================================================ command line
def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--device", type=int, default=None)
    parser.add_argument("--threshold", type=float, default=None, help="force speech threshold (RMS 0..1)")
    parser.add_argument("--out", default="last_utterance.wav")
    parser.add_argument("--transcribe", action="store_true", help="also run Whisper on the recording")
    args = parser.parse_args()

    print("Calibrating... then speak your command (stops by itself when you stop talking).")
    audio = record_until_silence(device=args.device, threshold=args.threshold)
    if audio.size == 0:
        print("No speech detected. Try --threshold 0.01 or check the microphone.")
        return

    save_wav(args.out, audio)
    print(f"Recorded {len(audio) / SAMPLE_RATE:.2f} s -> {args.out}")

    if args.transcribe:
        from stt_whisper import transcribe_audio  # works when run as: python speech/audio_capture.py

        print("Text:", repr(transcribe_audio(audio)))


if __name__ == "__main__":
    main()
