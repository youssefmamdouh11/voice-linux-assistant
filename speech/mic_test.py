mport numpy as np 
import sounddevice as sd

SAMPLE_RATE = 16000
DEVICE = 1
BLOCK = int(SAMPLE_RATE * 0.1)


def measure(seconds):
    values = []
    with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="int16",
                        device=DEVICE, blocksize=BLOCK) as s:
         for _ in range(int(seconds / 0.1)):
             data, _ = s.read(BLOCK)
             values.append(np.sqrt(np.mean(data.astype(np.float32) ** 2)))
    return values


input("Stay silent for 3 seconde. Press Enter...")
noise = measure(3)
input("Speak normally for 3 seconds. Press Enter...")
speech = measure(3)


print("Noise mean", int(np.mean(noise)), "max", int(max(noise)))
print("Speech: mean", int(np.mean(speech)), "max", int(max(speech)))
print("Suggested threshild:", int(max(noise) * 1.5))

