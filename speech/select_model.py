"""WEEK 4 - Speech & Audio: choose the final Whisper model from the benchmark results.

Save as:  speech/select_model.py

Input:  docs/stt_benchmark.csv  (written by: python speech/week2_testset_benchmark.py benchmark)
Rule:   1) drop models slower than --max-seconds per command (default 3.0 s)
        2) among the rest, keep those within --tolerance points of the best exact-match (default 2.0)
        3) pick the FASTEST of those
If a model/prompt combination was benchmarked several times, the LAST row is used.

Usage (from the repo ROOT):
    python speech/select_model.py
    python speech/select_model.py --max-seconds 2 --tolerance 3
    pytest speech/select_model.py -v
"""
import argparse
import csv


def load_rows(path: str):
    latest = {}
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            row = {
                "model": r["model"],
                "prompt": r["prompt"].strip().lower() == "true",
                "load_s": float(r["load_s"]),
                "sec": float(r["avg_s_per_clip"]),
                "wer": float(r["wer_%"]),
                "exact": float(r["exact_match_%"]),
            }
            latest[(row["model"], row["prompt"])] = row  # later rows overwrite earlier ones
    return list(latest.values())


def choose(rows, max_seconds: float = 3.0, tolerance: float = 2.0):
    """Returns (best_row, warning_or_None)."""
    fast_enough = [r for r in rows if r["sec"] <= max_seconds]
    if not fast_enough:
        fastest = min(rows, key=lambda r: r["sec"])
        return fastest, f"No model is under {max_seconds} s per command; showing the fastest one."
    top = max(r["exact"] for r in fast_enough)
    close = [r for r in fast_enough if r["exact"] >= top - tolerance]
    return min(close, key=lambda r: r["sec"]), None


# ---------------------------------------------------------------- tests
def _rows():
    return [
        {"model": "tiny", "prompt": False, "load_s": 1, "sec": 0.6, "wer": 20.0, "exact": 70.0},
        {"model": "base", "prompt": False, "load_s": 2, "sec": 1.4, "wer": 9.0, "exact": 88.0},
        {"model": "base", "prompt": True, "load_s": 2, "sec": 1.5, "wer": 7.0, "exact": 91.0},
        {"model": "small", "prompt": False, "load_s": 5, "sec": 5.0, "wer": 5.0, "exact": 94.0},
    ]


def test_picks_fastest_close_to_best_under_time_limit():
    best, warn = choose(_rows(), max_seconds=3.0, tolerance=2.0)
    assert (best["model"], best["prompt"]) == ("base", True)  # small is too slow
    assert warn is None


def test_falls_back_to_fastest_when_all_too_slow():
    best, warn = choose(_rows(), max_seconds=0.1)
    assert best["model"] == "tiny" and warn


# ---------------------------------------------------------------- command line
def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--file", default="docs/stt_benchmark.csv")
    parser.add_argument("--max-seconds", type=float, default=3.0)
    parser.add_argument("--tolerance", type=float, default=2.0)
    args = parser.parse_args()

    rows = load_rows(args.file)
    best, warning = choose(rows, args.max_seconds, args.tolerance)

    print(f"{'model':<8}{'prompt':<9}{'s/clip':<9}{'WER %':<8}{'exact %':<9}")
    for r in sorted(rows, key=lambda r: -r["exact"]):
        mark = "  <== chosen" if r is best else ""
        print(f"{r['model']:<8}{str(r['prompt']):<9}{r['sec']:<9}{r['wer']:<8}{r['exact']:<9}{mark}")

    if warning:
        print("\nWARNING:", warning)
    print("\nSet in speech/stt_whisper.py:")
    print(f'    MODEL_SIZE = "{best["model"]}"')
    print(f"    USE_PROMPT = {best['prompt']}")
    print("\nThe timing is from THIS laptop. Re-run the benchmark on the demo laptop in Week 6.")


if __name__ == "__main__":
    main()
