"""Microphone recording helper. Importing this module never starts recording."""
from pathlib import Path
import wave

SAMPLE_RATE = 16_000
CHANNELS = 1
DEFAULT_DURATION = 5
DEFAULT_OUTPUT_FILE = "test.wav"


def record_audio(
    output_file: str = DEFAULT_OUTPUT_FILE,
    duration: int = DEFAULT_DURATION,
    device: int | None = None,
) -> str:
    """Record audio on demand and return the output WAV path.

    Pass device=None to let sounddevice choose the system's default input device.
    """
    if duration <= 0:
        raise ValueError("duration must be greater than zero")

    try:
        import sounddevice as sd
    except ImportError as exc:
        raise RuntimeError(
            "Audio recording requires sounddevice. Install requirements.txt first."
        ) from exc

    audio = sd.rec(
        int(duration * SAMPLE_RATE),
        samplerate=SAMPLE_RATE,
        channels=CHANNELS,
        dtype="int16",
        device=device,
    )
    sd.wait()

    path = Path(output_file).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wav_file:
        wav_file.setnchannels(CHANNELS)
        wav_file.setsampwidth(2)
        wav_file.setframerate(SAMPLE_RATE)
        wav_file.writeframes(audio.tobytes())
    return str(path)
