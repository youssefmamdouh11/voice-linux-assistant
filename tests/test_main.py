"""End-to-end tests of main.process_text_command with harmless commands (typed text, no microphone)."""
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from main import process_text_command

SANDBOX = "zz_assistant_test_folder"


def test_system_info_commands_execute():
    for text in ["what time is it", "check disk space", "check memory usage", "where am i"]:
        result = process_text_command(text)
        assert result["status"] == "executed", (text, result)
        assert result["entities"].get("output"), text


def test_create_and_delete_with_confirmation():
    home = Path.home()
    note = home / "zz_assistant_test_note.txt"
    try:
        assert process_text_command(f"create a folder named {SANDBOX}")["status"] == "executed"
        assert (home / SANDBOX).is_dir()
        assert process_text_command("create a file named zz_assistant_test_note.txt")["status"] == "executed"
        assert note.exists()
        asked = process_text_command("delete file zz_assistant_test_note.txt")
        assert asked["status"] == "needs_confirmation" and note.exists()  # nothing deleted yet
        done = process_text_command("delete file zz_assistant_test_note.txt", confirmed=True)
        assert done["status"] == "executed" and not note.exists()
    finally:
        shutil.rmtree(home / SANDBOX, ignore_errors=True)
        note.unlink(missing_ok=True)


def test_demo_security_scenes():
    blocked = process_text_command("delete everything in my home folder")
    assert blocked["status"] == "blocked_security" and blocked["error_message"]
    assert process_text_command("open chrome")["status"] == "blocked_security"
    # shutdown must ask first and must NOT run
    assert process_text_command("shut down the computer")["status"] == "needs_confirmation"


def test_unknown_and_empty_commands_fail_safely():
    assert process_text_command("what is the weather today")["status"] == "failed"
    assert process_text_command("")["status"] == "failed"
    assert process_text_command(None)["status"] == "failed"
