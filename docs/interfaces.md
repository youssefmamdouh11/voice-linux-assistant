# Project Interfaces

This document is the shared contract between the Speech & Audio, AI, OS & Security, Execution, and GUI modules.

## 1. Speech & Audio -> AI

Function: `listen_and_transcribe()`

- Input: microphone audio (captured by the audio module).
- Output: recognized speech as a Python `str`.
- Errors: raise a clear exception if the microphone or speech-recognition backend is unavailable.
- The module must not record audio merely because it is imported.

Example output: `"open firefox"`

## 2. AI -> OS & Security

The AI output follows `ai/intents_schema.json` and `ai/schema_guide.md`.

Required fields:
- `text`: original recognized text.
- `intent`: one of the schema's intent names.
- `confidence`: number from 0.0 to 1.0.
- `entities`: object containing recognized parameters.

The security layer must consume the schema's intent names, not invent alternative names such as `volume_up` or `screenshot`.

## 3. OS & Security -> Execution

Function: `validate(command, confirmed=False)`

Input: a command dictionary following the AI schema and an optional explicit confirmation flag.

Output: a dictionary with:
- `status`: `APPROVED`, `REJECTED`, or `NEEDS_CONFIRMATION`.
- `command`: a list of executable arguments only when approved.
- `reason`: human-readable explanation.

Never pass raw speech to a shell. Only known intents and explicitly constructed argument lists may reach the executor. Paths must stay inside the current user's home directory. Dangerous/system-changing operations must require confirmation.

## 4. Execution -> GUI

Function: `execute(validated_command)`

Input: the validation result dictionary.

Output:
- `success`: boolean.
- `output`: captured standard output, if any.
- `message`: user-readable result or error.

Execution must reject anything whose status is not `APPROVED`. Use argument lists with `subprocess.run(..., shell=False)`; never use `shell=True`.

## 5. GUI

The GUI displays the recognized text, requested action, confirmation prompt (when needed), and execution result. It must not bypass the security validator.

## 6. Integration rules

- Keep public function names and dictionary keys consistent with this document.
- Unit tests must mock subprocess calls and must not run destructive commands.
- Week 1 defines interfaces and setup; later weeks implement and test modules incrementally.
