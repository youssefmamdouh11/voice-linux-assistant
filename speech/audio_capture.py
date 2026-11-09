import sounddevice as sd
import numpy as np
import wave

SAMPLE_RATE = 16000
CHANNELS = 1
OUTPUT_FILE = "test.wave"
DEVICE = 1

BLOCK_DURATION = 0.1
BLOCK_SIZE = int(SAMPLE_RATE * BLOCK_DURATION)

SILENCE_THRESHOLD = 500
SILENCE_DURATION = 1.0
MAX_DURATION = 10

SILENCE_BLOCKS = int(SILENCE_DURATION / BLOCK_DURATION)
MAX_BLOCKS = int(MAX_DURATION / BLOCK_DURATION)

print("Speak now!")

frames = []
speech_started = False
silence_count = 0
block_count = 0

try:
    with sd.InputStream(
        samplerate=SAMPLE_RATE,
        channels=CHANNELS,
        dtype="int16",
        device=DEVICE,
        blocksize=BLOCK_SIZE
    ) as stream:

        while block_count < MAX_BLOCKS:
            audio_block, overflowed = stream.read(BLOCK_SIZE)
            audio_block = audio_block.copy()
            frames.append(audio_block)
            block_count += 1

            volume = np.sqrt(
                np.mean(audio_block.astype(np.float32) ** 2)
            )

            if volume > SILENCE_THRESHOLD:
                speech_started = True
                silence_count = 0
            elif speech_started:
                silence_count += 1

            if speech_started and silence_count >= SILENCE_BLOCKS:
                print("Silence detected. Stopping...")
                break

except KeyboardInterrupt:
    print("\nRecording stopped manually.")

if frames:
    audio = np.concatenate(frames, axis=0)

    with wave.open(OUTPUT_FILE, "wb") as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(audio.tobytes())

    print(f"Saved as: {OUTPUT_FILE}")
else:
    print("NO audio recorded.")

