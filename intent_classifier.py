"""Intent classifier: TF-IDF + Logistic Regression + rule-based entities (AI team).

classify_intent(text) -> dict with intent, confidence, entities, status, error_message.

* The model trains itself from ai/dataset/commands.csv the first time it is used (about a second,
  no model file to commit). Rebuild or extend the dataset with:  python ai/train_intent.py --build
* A low-confidence prediction becomes "unknown" (plan: confidence threshold).
* If scikit-learn is missing the classifier still returns "unknown" instead of crashing.
"""
import csv
import logging
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

try:
    from ai.entity_extractor import extract_entities, normalize
except ImportError:  # run from inside ai/
    from entity_extractor import extract_entities, normalize

logger = logging.getLogger(__name__)

DATASET = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dataset", "commands.csv")
CONFIDENCE_THRESHOLD = 0.20  # below this the sentence is treated as unknown

NEEDS_CONFIRMATION = {"delete_file", "move_file", "shutdown", "reboot", "lock_screen"}
REQUIRED_ENTITY = {
    "open_app": ("app_name", "application name"),
    "close_app": ("app_name", "application name"),
    "create_folder": ("folder_name", "folder name"),
    "create_file": ("file_name", "file name"),
    "open_file": ("file_name", "file name"),
    "delete_file": ("file_name", "file name"),
    "copy_file": ("file_name", "file name"),
    "move_file": ("file_name", "file name"),
}

_model = None


def _load_rows(path=DATASET):
    """Read commands.csv. Works with comma OR tab separated files (Excel and web editors often convert)."""
    with open(path, newline="", encoding="utf-8-sig") as f:
        header = f.readline()
        f.seek(0)
        delimiter = "\t" if "\t" in header else ","
        rows = []
        for r in csv.DictReader(f, delimiter=delimiter):
            text, intent = (r.get("text") or "").strip(), (r.get("intent") or "").strip()
            if text and intent:
                rows.append((normalize(text), intent))
    if not rows:
        raise ValueError("commands.csv has no rows. Expected the columns: text,intent")
    return rows


def _make_model():
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline, make_union

    # word n-grams + character n-grams: the character part tolerates Whisper spelling slips
    # such as "fire fox" or "screen shot".
    features = make_union(
        TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True),
        TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True),
    )
    return make_pipeline(features, LogisticRegression(C=50, max_iter=3000))


def get_model():
    """Train once, reuse afterwards."""
    global _model
    if _model is None:
        rows = _load_rows()
        model = _make_model()
        model.fit([t for t, _ in rows], [i for _, i in rows])
        _model = model
    return _model


def predict_intent(text: str):
    """Return (intent, confidence) for one sentence."""
    clean = normalize(text)
    if not clean:
        return "unknown", 0.0
    model = get_model()
    probabilities = model.predict_proba([clean])[0]
    best = int(probabilities.argmax())
    intent, confidence = str(model.classes_[best]), float(probabilities[best])
    if confidence < CONFIDENCE_THRESHOLD:
        return "unknown", confidence
    return intent, confidence


def classify_intent(text):
    """Main entry point used by ai/parser.py."""
    text = (text or "").strip()
    result = {"text": text, "intent": "unknown", "confidence": 0.0, "entities": {},
              "status": "failed", "error_message": "Command not recognized"}
    if not text:
        result["error_message"] = "No speech detected"
        return result
    try:
        intent, confidence = predict_intent(text)
    except Exception:
        logger.exception("classifier failed")
        return result

    result["confidence"] = round(confidence, 3)
    if intent == "unknown":
        return result

    entities = extract_entities(text, intent)
    result.update(intent=intent, entities=entities, status="pending", error_message=None)
    result["needs_confirmation"] = intent in NEEDS_CONFIRMATION

    required = REQUIRED_ENTITY.get(intent)
    if required and not entities.get(required[0]):
        result["status"] = "failed"
        result["error_message"] = f"Missing {required[1]}. Please say it again with the name."
    elif intent == "move_file" and not entities.get("destination"):
        result["status"] = "failed"
        result["error_message"] = "Missing destination folder."
    elif intent == "copy_file" and not entities.get("destination"):
        result["status"] = "failed"
        result["error_message"] = "Missing destination folder."
    elif intent == "adjust_volume" and not entities:
        result["status"] = "failed"
        result["error_message"] = "Please say a volume level, for example: set volume to 50."
    return result


def evaluate():
    """Accuracy numbers for the report: 5-fold cross-validation and the held-out sentences."""
    from sklearn.model_selection import cross_val_score

    try:
        from ai.train_intent import HELD_OUT
    except ImportError:
        from train_intent import HELD_OUT

    rows = _load_rows()
    texts, labels = [t for t, _ in rows], [i for _, i in rows]
    cv = float(cross_val_score(_make_model(), texts, labels, cv=5).mean())
    mistakes = []
    for text, expected in HELD_OUT:
        got, _ = predict_intent(text)
        if got != expected:
            mistakes.append((text, expected, got))
    total = len(HELD_OUT)
    return {"rows": len(rows), "cv_accuracy": cv, "held_out_total": total,
            "held_out_accuracy": (total - len(mistakes)) / total, "held_out_mistakes": mistakes}


if __name__ == "__main__":
    import json

    for sample in ("open firefox", "what time is it", "delete file notes.txt"):
        print(json.dumps(classify_intent(sample), indent=2))
