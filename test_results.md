# Test results (measured)

Run on a clean copy of the merged repository, Python 3.12, typed commands (no microphone, no Whisper model).

## Automated tests: 44 test functions, all passing

| File | Tests | What it checks |
|---|---|---|
| `tests/test_ai.py` | 7 | 28 typed sentences map to the right intent, 14 entity extractions, accuracy on 88 new sentences, unrelated sentences become `unknown`, clear error when a name is missing, confirmation flags, the parser never crashes |
| `tests/test_ai_schema.py` | 19 | JSON schema validation: valid cases, missing entities, unknown intents, wrong types |
| `tests/test_security.py` | 5 | 30 dangerous spoken sentences never reach the executor, 19 normal commands are approved, risky ones ask for confirmation |
| `tests/test_main.py` | 4 | real execution of harmless commands, create and delete with confirmation, blocked demo scenes, empty and unknown input |
| `tests/test_speech.py` | 6 | silence detection logic, text cleanup, wake phrase, wake word loop, pipeline wrapper (fake audio) |
| `tests/test_execution.py` | 3 | executor: system info, file lifecycle, security blocks |
| `tests/test_validator.py` | script | 30 attack payloads against the validator: 30 of 30 blocked |

## Intent classifier (TF-IDF + Logistic Regression)

| Measure | Result |
|---|---|
| Training rows (`ai/dataset/commands.csv`) | 625 (21 intents + unknown) |
| Accuracy on 88 new sentences (`python ai/train_intent.py`) | 100% |
| 5-fold cross-validation on the training data | 80.5% |

The 88 sentences were written by the team and were also used to choose the model settings, so 100% is optimistic.
The honest number comes from real Whisper output: add recorded sentences to `commands.csv` and measure again.

## Not measured yet (needs the real machine)

- Whisper accuracy per model and per speaker (`speech/week2_testset_benchmark.py`)
- Live microphone, wake word on real audio, GUI window on Ubuntu Desktop, launching real applications
- The 100-command team test
