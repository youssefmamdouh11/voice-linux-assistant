"""Unit tests for execution/executor.py (Weeks 2 & 3)."""
from pathlib import Path
import shutil
from execution.executor import execute


def test_system_info_intents() -> None:
    for intent_name in ("time", "show_time", "disk", "disk_usage", "memory", "memory_usage", "current_dir"):
        res = execute({"text": f"check {intent_name}", "intent": intent_name, "confidence": 0.99, "entities": {}})
        assert res["status"] == "executed"
        assert res["error_message"] is None
        assert res["entities"].get("output")


def test_file_and_folder_lifecycle_in_home() -> None:
    sandbox_dir = Path.home() / "voice_linux_test_tmp"
    shutil.rmtree(sandbox_dir, ignore_errors=True)

    try:
        res_mkdir = execute({
            "text": "create folder voice_linux_test_tmp",
            "intent": "create_folder",
            "confidence": 0.96,
            "entities": {"folder_name": "voice_linux_test_tmp"},
        })
        assert res_mkdir["status"] == "executed"
        assert sandbox_dir.is_dir()

        res_touch = execute({
            "text": "create file demo.txt",
            "intent": "create_file",
            "confidence": 0.95,
            "entities": {"path": "voice_linux_test_tmp/demo.txt"},
        })
        assert res_touch["status"] == "executed"
        assert (sandbox_dir / "demo.txt").is_file()

        res_ls = execute({
            "text": "list files",
            "intent": "list_files",
            "confidence": 0.97,
            "entities": {"path": "voice_linux_test_tmp"},
        })
        assert res_ls["status"] == "executed"
        assert "demo.txt" in res_ls["entities"].get("output", "")

        res_del_unconfirmed = execute({
            "text": "delete demo.txt",
            "intent": "delete_file",
            "confidence": 0.92,
            "entities": {"path": "voice_linux_test_tmp/demo.txt"},
        })
        assert res_del_unconfirmed["status"] == "needs_confirmation"
        assert res_del_unconfirmed["needs_confirmation"] is True
        assert (sandbox_dir / "demo.txt").exists()

        res_del_confirmed = execute({
            "text": "delete demo.txt",
            "intent": "delete_file",
            "confidence": 0.92,
            "confirmed": True,
            "entities": {"path": "voice_linux_test_tmp/demo.txt"},
        })
        assert res_del_confirmed["status"] == "executed"
        assert not (sandbox_dir / "demo.txt").exists()
    finally:
        shutil.rmtree(sandbox_dir, ignore_errors=True)


def test_security_blocks_unlisted_app_and_outside_home() -> None:
    res_chrome = execute({
        "text": "open chrome",
        "intent": "open_app",
        "confidence": 0.95,
        "entities": {"app_name": "chrome"},
    })
    assert res_chrome["status"] == "blocked_security"

    res_outside = execute({
        "text": "create file outside home",
        "intent": "create_file",
        "confidence": 0.90,
        "entities": {"path": "/tmp/outside_home_file.txt"},
    })
    assert res_outside["status"] == "blocked_security"
