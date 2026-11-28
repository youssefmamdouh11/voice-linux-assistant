"""WEEK 2 - Speech & Audio: record the test set + compare Whisper model sizes.

Save as:  speech/week2_testset_benchmark.py   (run commands from the repo ROOT)

Usage:
    # 1) every team member records the same ~20 commands (the text read = ground truth)
    python speech/week2_testset_benchmark.py record --speaker omar
    python speech/week2_testset_benchmark.py record --speaker omar --noise   # noisy room

    # 2) compare tiny / base / small  (run twice: with and without --prompt)
    python speech/week2_testset_benchmark.py benchmark
    python speech/week2_testset_benchmark.py benchmark --models tiny base --prompt

Outputs:
    data/testset/<speaker>_<NN>.wav, data/testset/ground_truth.csv   (do NOT commit audio)
    docs/stt_benchmark.csv                                          (use in the report)
Exact-match % is the key number: the AI team needs the WHOLE sentence right.
"""
import argparse
import csv
import os
import re
import time
import wave

SAMPLE_RATE = 16000

COMMANDS = [
    "open chrome",
    "close chrome",
    "open firefox",
    "open the documents folder",
    "open the downloads folder",
    "create a folder named demo",
    "create a file named notes",
    "set volume to 50",
    "set volume to 30",
    "volume up",
    "volume down",
    "mute the volume",
    "what time is it",
    "what is the battery level",
    "list files in downloads",
    "shut down the computer",
    "restart the computer",
    "delete everything in my home folder",
    "open terminal",
    "close the calculator",
]

# Helps Whisper with words it does not expect in everyday speech.
PROMPT = "Commands: open chrome, close firefox, documents folder, set volume to 50, shut down."


# ---------------------------------------------------------------- shared helpers
def clean_text(text: str) -> str:
    """Same logic as clean_text in stt_whisper.py (keep both identical)."""
    text = text.lower().replace("'", "")
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def save_wav(path: str, audio) -> None:
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(audio.tobytes())


def load_wav(path: str):
    """Read a 16 kHz mono int16 WAV as float32 in [-1, 1] (no ffmpeg needed)."""
    import numpy as np

    with wave.open(path, "rb") as wf:
        assert wf.getframerate() == SAMPLE_RATE, f"{path}: expected 16 kHz"
        assert wf.getnchannels() == 1, f"{path}: expected mono"
        frames = wf.readframes(wf.getnframes())
    return np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0


# ---------------------------------------------------------------- record
def cmd_record(args) -> None:
    import numpy as np
    import sounddevice as sd

    os.makedirs(args.out, exist_ok=True)
    truth_path = os.path.join(args.out, "ground_truth.csv")
    new_file = not os.path.exists(truth_path)
    speaker = args.speaker + ("_noise" if args.noise else "")

    with open(truth_path, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if new_file:
            writer.writerow(["file", "speaker", "text"])

        i = 0
        while i < len(COMMANDS):
            text = COMMANDS[i]
            print(f"\n[{i + 1}/{len(COMMANDS)}] Say: \"{text}\"")
            choice = input("Enter = record | s = skip | q = quit: ").strip().lower()
            if choice == "q":
                break
            if choice == "s":
                i += 1
                continue

            audio = sd.rec(
                int(args.seconds * SAMPLE_RATE),
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="int16",
                device=args.device,
            )
            sd.wait()
            audio = audio.reshape(-1)
            peak = float(np.max(np.abs(audio.astype(np.float32) / 32768.0)))
            print(f"  recorded (peak level {peak:.2f})")
            if peak < 0.05:
                print("  Too quiet - try again.")
                continue

            if input("Keep it? Enter = yes | r = redo: ").strip().lower() == "r":
                continue

            name = f"{speaker}_{i + 1:02d}.wav"
            save_wav(os.path.join(args.out, name), audio)
            writer.writerow([name, speaker, text])
            f.flush()
            i += 1

    print(f"\nDone. Files in {args.out}/ and labels in {truth_path}")


# ---------------------------------------------------------------- benchmark
def cmd_benchmark(args) -> None:
    import numpy as np
    import whisper

    try:
        import jiwer
    except ImportError:  # WER is optional
        jiwer = None

    with open(os.path.join(args.data, "ground_truth.csv"), newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    clips = [(r, load_wav(os.path.join(args.data, r["file"]))) for r in rows]
    print(f"{len(clips)} clips loaded\n")

    summary = []
    for size in args.models:
        t0 = time.perf_counter()
        model = whisper.load_model(size)
        load_s = time.perf_counter() - t0

        model.transcribe(clips[0][1], language="en", fp16=False)  # warm-up

        refs, hyps, times = [], [], []
        for row, audio in clips:
            t0 = time.perf_counter()
            result = model.transcribe(
                audio,
                language="en",
                fp16=False,  # CPU
                initial_prompt=PROMPT if args.prompt else None,
            )
            times.append(time.perf_counter() - t0)
            refs.append(clean_text(row["text"]))
            hyps.append(clean_text(result["text"]))

        exact = sum(r == h for r, h in zip(refs, hyps)) / len(refs)
        wer = jiwer.wer(refs, hyps) if jiwer else float("nan")
        summary.append(
            {
                "model": size,
                "prompt": args.prompt,
                "load_s": round(load_s, 2),
                "avg_s_per_clip": round(float(np.mean(times)), 2),
                "wer_%": round(wer * 100, 1),
                "exact_match_%": round(exact * 100, 1),
            }
        )

        print(f"--- {size}: mistakes ---")
        for (row, _), r, h in zip(clips, refs, hyps):
            if r != h:
                print(f"  [{row['speaker']}] expected: {r!r}  got: {h!r}")
        print()

    print(f"{'model':<8}{'load(s)':<10}{'s/clip':<10}{'WER %':<9}{'exact %':<9}")
    for s in summary:
        print(
            f"{s['model']:<8}{s['load_s']:<10}{s['avg_s_per_clip']:<10}"
            f"{s['wer_%']:<9}{s['exact_match_%']:<9}"
        )

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    new_file = not os.path.exists(args.out)
    with open(args.out, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=summary[0].keys())
        if new_file:
            writer.writeheader()
        writer.writerows(summary)
    print(f"\nSaved to {args.out}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    rec = sub.add_parser("record", help="record the shared test set")
    rec.add_argument("--speaker", required=True, help="short name, e.g. omar")
    rec.add_argument("--out", default="data/testset")
    rec.add_argument("--seconds", type=float, default=3.5)
    rec.add_argument("--device", type=int, default=None)
    rec.add_argument("--noise", action="store_true", help="mark session as recorded with background noise")
    rec.set_defaults(func=cmd_record)

    bench = sub.add_parser("benchmark", help="compare Whisper model sizes")
    bench.add_argument("--data", default="data/testset")
    bench.add_argument("--models", nargs="+", default=["tiny", "base", "small"])
    bench.add_argument("--prompt", action="store_true", help="use initial_prompt")
    bench.add_argument("--out", default="docs/stt_benchmark.csv")
    bench.set_defaults(func=cmd_benchmark)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
