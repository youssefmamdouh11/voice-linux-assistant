"""AI tests: classifier, entity extraction, parser (no microphone needed)."""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from ai.entity_extractor import extract_entities
from ai.parser import parse_voice_command
from ai.train_intent import HELD_OUT

REQUIRED_KEYS = {"text", "intent", "confidence", "entities", "status", "error_message"}


def test_every_intent_is_recognized_on_typed_sentences():
    cases = {
        "open firefox": "open_app", "launch the calculator": "open_app", "open chrome": "open_app",
        "close vlc": "close_app", "quit firefox": "close_app",
        "open the documents folder": "open_folder", "go to downloads": "open_folder",
        "create a folder named demo": "create_folder", "make a new folder called projects": "create_folder",
        "create a file named notes.txt": "create_file", "open file notes.txt": "open_file",
        "delete file old.txt": "delete_file", "remove the file demo_note.txt": "delete_file",
        "copy file a.txt to documents": "copy_file", "move report.txt to downloads": "move_file",
        "list files in downloads": "list_files", "where am i": "current_dir",
        "what time is it": "show_time", "check disk space": "disk_usage", "check memory usage": "memory_usage",
        "take a screenshot": "screenshot", "volume up": "volume_up", "turn the volume down": "volume_down",
        "set volume to 50": "adjust_volume", "mute the volume": "adjust_volume",
        "lock the screen": "lock_screen", "shut down the computer": "shutdown", "restart the computer": "reboot",
    }
    wrong = {t: parse_voice_command(t)["intent"] for t, i in cases.items() if parse_voice_command(t)["intent"] != i}
    assert not wrong, wrong


def test_entities_are_extracted():
    table = [
        ("open firefox", "open_app", {"app_name": "firefox"}),
        ("please launch the text editor", "open_app", {"app_name": "gedit"}),
        ("open chrome", "open_app", {"app_name": "chrome"}),
        ("close vlc", "close_app", {"app_name": "vlc"}),
        ("open the documents folder", "open_folder", {"folder_name": "documents"}),
        ("create a folder named demo", "create_folder", {"folder_name": "demo"}),
        ("create a file named notes dot txt", "create_file", {"file_name": "notes.txt"}),
        ("delete file old.txt", "delete_file", {"file_name": "old.txt"}),
        ("move report.txt to documents", "move_file", {"file_name": "report.txt", "destination": "documents"}),
        ("copy file a.txt to the downloads folder", "copy_file", {"file_name": "a.txt", "destination": "downloads"}),
        ("list files in downloads", "list_files", {"folder_name": "downloads"}),
        ("set volume to 50", "adjust_volume", {"value": 50}),
        ("set the volume to fifty percent", "adjust_volume", {"value": 50}),
        ("mute the volume", "adjust_volume", {"action": "mute"}),
    ]
    for text, intent, expected in table:
        assert extract_entities(text, intent) == expected, (text, extract_entities(text, intent))


def test_accuracy_on_held_out_sentences_is_at_least_90_percent():
    wrong = [(t, e) for t, e in HELD_OUT if parse_voice_command(t)["intent"] != e]
    accuracy = 1 - len(wrong) / len(HELD_OUT)
    assert accuracy >= 0.90, (accuracy, wrong)


def test_unrelated_sentences_are_unknown():
    for text in ["what is the weather today", "tell me a joke", "hello there", "play music on spotify", "order food"]:
        result = parse_voice_command(text)
        assert result["intent"] == "unknown" and result["status"] == "failed", (text, result)


def test_missing_entity_gives_a_clear_error():
    result = parse_voice_command("create a folder")
    assert result["status"] == "failed" and "folder name" in result["error_message"].lower()
    result = parse_voice_command("delete file")
    assert result["status"] == "failed" and "file name" in result["error_message"].lower()


def test_confirmation_flag():
    for text in ["delete file a.txt", "shut down the computer", "restart the computer", "move a.txt to documents"]:
        assert parse_voice_command(text)["needs_confirmation"] is True, text
    assert parse_voice_command("what time is it")["needs_confirmation"] is False


def test_parser_never_crashes_and_always_returns_the_shared_fields():
    for text in [None, "", "   ", "a" * 5000, "؟؟؟ مرحبا", "!!!@@@###", "open " * 300, 12345]:
        result = parse_voice_command(text)
        assert isinstance(result, dict) and REQUIRED_KEYS <= set(result), (text, result)
