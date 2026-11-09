"""Main integration pipeline — Voice-Controlled Linux System (Linux Helwan)."""
from ai.parser import parse_voice_command
from execution.executor import execute
from os_security.validator import CommandValidator


def process_text_command(raw_text: str, confirmed: bool = False) -> dict:
    """Run a spoken/typed command through AI -> Security Validator -> Executor."""
    parsed = parse_voice_command(raw_text)
    if parsed.get("status") == "failed" or parsed.get("intent") == "unknown":
        return parsed

    validator = CommandValidator()
    sec_check = validator.validate(parsed)
    if sec_check.get("status") == "rejected":
        parsed["status"] = "blocked_security"
        parsed["error_message"] = sec_check.get("error") or "Blocked by OS security"
        return parsed

    if confirmed:
        parsed["confirmed"] = True
    return execute(parsed)


if __name__ == "__main__":
    import gui.app as gui_app
    gui_app.cycle()
    gui_app.root.mainloop()
