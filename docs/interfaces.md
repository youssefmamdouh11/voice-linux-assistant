# Project Interfaces

## Shared command object (AI -> Execution -> GUI)

The command object follows `ai/intents_schema.json` and `ai/schema_guide.md` and uses these agreed fields:

- `text`: original recognized speech.
- `intent`: predicted intent name.
- `confidence`: confidence from 0.0 to 1.0.
- `entities`: extracted parameters such as `app_name`, `path`, `action`, or `target`.
- `status`: `pending`, `executed`, `blocked_security`, or `failed`.
- `error_message`: error or security-block explanation, otherwise `null`.

## Execution interface

Function: `execute(command)`

Input: the shared command object above.

Output: the same fields, with `status` and `error_message` updated to describe the execution result.

Week 2 executor intents: `open_app`, `close_app`, `time`, `disk`, `memory`, and `screenshot`.

The executor uses explicit argument lists and `subprocess.run(..., shell=False)`. The GUI must display the returned status and error message; the executor must not invent a separate response shape.

## Scope boundary

Security validation and `command_map.py` integration are handled separately according to the agreed weekly plan. The executor supports only the six Week 2 intents until the Week 3 expansion.
