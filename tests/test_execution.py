"""Comprehensive unit, edge-case, security, and GUI logic tests for Execution & GUI (Weeks 2–7).

Owner: Youssef Mamdouh (Execution & GUI)
"""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
from unittest import mock

import pytest

from execution.executor import ALLOWED_APPS, CONFIRMATION_REQUIRED_INTENTS, execute
import gui.app as gui_app


# ---------------------------------------------------------------------------
# 1. System Info Intents & Aliases
# ---------------------------------------------------------------------------

def test_system_info_intents_and_aliases() -> None:
    intents = (
        "time", "show_time", "get_date",
        "disk", "disk_usage", "disk_space",
        "memory", "memory_usage", "cpu_ram_usage",
        "current_dir", "get_current_dir",
        "  SHOW_TIME  ",
    )
    for intent_name in intents:
        res = execute({"text": f"check {intent_name}", "intent": intent_name, "confidence": 0.99, "entities": {}})
        assert res["status"] == "executed", (intent_name, res)
        assert res["error_message"] is None
        assert res["entities"].get("output"), intent_name


# ---------------------------------------------------------------------------
# 2. Complete File & Folder Lifecycle in Home (~)
# ---------------------------------------------------------------------------

def test_file_and_folder_lifecycle_in_home() -> None:
    sandbox_name = "voice_linux_test_tmp"
    sandbox_dir = Path.home() / sandbox_name
    shutil.rmtree(sandbox_dir, ignore_errors=True)

    try:
        # Create folder
        res_mkdir = execute({
            "text": f"create folder {sandbox_name}",
            "intent": "create_folder",
            "confidence": 0.96,
            "entities": {"folder_name": sandbox_name},
        })
        assert res_mkdir["status"] == "executed"
        assert sandbox_dir.is_dir()

        # Empty directory list returns clear message
        res_empty_ls = execute({
            "text": "list files",
            "intent": "list_files",
            "confidence": 0.95,
            "entities": {"path": sandbox_name},
        })
        assert res_empty_ls["status"] == "executed"
        assert res_empty_ls["entities"].get("output") == "(empty directory)"

        # Create file
        res_touch = execute({
            "text": "create file demo.txt",
            "intent": "create_file",
            "confidence": 0.95,
            "entities": {"path": f"{sandbox_name}/demo.txt"},
        })
        assert res_touch["status"] == "executed"
        assert (sandbox_dir / "demo.txt").is_file()

        # List files shows demo.txt
        res_ls = execute({
            "text": "list files",
            "intent": "list_files",
            "confidence": 0.97,
            "entities": {"path": sandbox_name},
        })
        assert res_ls["status"] == "executed"
        assert "demo.txt" in res_ls["entities"].get("output", "")

        # Copy file
        res_cp = execute({
            "text": "copy demo.txt to demo_copy.txt",
            "intent": "copy_file",
            "confidence": 0.94,
            "entities": {
                "file_name": f"{sandbox_name}/demo.txt",
                "destination": f"{sandbox_name}/demo_copy.txt",
            },
        })
        assert res_cp["status"] == "executed"
        assert (sandbox_dir / "demo_copy.txt").is_file()

        # Move file requires confirmation first
        res_mv_unconfirmed = execute({
            "text": "move demo_copy.txt to demo_moved.txt",
            "intent": "move_file",
            "confidence": 0.93,
            "entities": {
                "file_name": f"{sandbox_name}/demo_copy.txt",
                "destination": f"{sandbox_name}/demo_moved.txt",
            },
        })
        assert res_mv_unconfirmed["status"] == "needs_confirmation"
        assert res_mv_unconfirmed["needs_confirmation"] is True
        assert (sandbox_dir / "demo_copy.txt").exists()

        # Move file succeeds after confirmation
        res_mv_confirmed = execute({
            "text": "move demo_copy.txt to demo_moved.txt",
            "intent": "move_file",
            "confidence": 0.93,
            "confirmed": True,
            "entities": {
                "file_name": f"{sandbox_name}/demo_copy.txt",
                "destination": f"{sandbox_name}/demo_moved.txt",
            },
        })
        assert res_mv_confirmed["status"] == "executed"
        assert not (sandbox_dir / "demo_copy.txt").exists()
        assert (sandbox_dir / "demo_moved.txt").is_file()

        # Delete file requires confirmation first
        res_del_unconfirmed = execute({
            "text": "delete demo.txt",
            "intent": "delete_file",
            "confidence": 0.92,
            "entities": {"path": f"{sandbox_name}/demo.txt"},
        })
        assert res_del_unconfirmed["status"] == "needs_confirmation"
        assert res_del_unconfirmed["needs_confirmation"] is True
        assert (sandbox_dir / "demo.txt").exists()

        # Delete file succeeds after confirmation
        res_del_confirmed = execute({
            "text": "delete demo.txt",
            "intent": "delete_file",
            "confidence": 0.92,
            "confirmed": True,
            "entities": {"path": f"{sandbox_name}/demo.txt"},
        })
        assert res_del_confirmed["status"] == "executed"
        assert not (sandbox_dir / "demo.txt").exists()
    finally:
        shutil.rmtree(sandbox_dir, ignore_errors=True)


# ---------------------------------------------------------------------------
# 3. Confirmation Gate for ALL High-Risk Intents
# ---------------------------------------------------------------------------

def test_all_high_risk_intents_require_confirmation() -> None:
    expected = {"move_file", "delete_file", "shutdown", "reboot", "lock_screen", "system_control"}
    assert expected <= CONFIRMATION_REQUIRED_INTENTS

    for intent in expected:
        res = execute({
            "text": f"run {intent}",
            "intent": intent,
            "confidence": 0.95,
            "entities": {"action": "shutdown"} if intent == "system_control" else {},
        })
        assert res["status"] == "needs_confirmation", (intent, res)
        assert res["needs_confirmation"] is True


# ---------------------------------------------------------------------------
# 4. Security Boundaries (Apps, Path Traversal, Symlink Escape, Shell Ops)
# ---------------------------------------------------------------------------

def test_security_blocks_unlisted_apps_and_paths() -> None:
    # Unlisted apps blocked for open_app, close_app, and legacy intent
    for payload in (
        {"text": "open chrome", "intent": "open_app", "confidence": 0.95, "entities": {"app_name": "chrome"}},
        {"text": "close bash", "intent": "close_app", "confidence": 0.95, "entities": {"app_name": "bash"}},
        {"text": "open chrome", "intent": "chrome", "confidence": 0.95, "entities": {}},
    ):
        res = execute(payload)
        assert res["status"] == "blocked_security", (payload, res)

    # Paths outside home & path traversal blocked
    for bad_path in ("/tmp/outside_home_file.txt", "../../etc/passwd", "/etc/shadow", "~/../etc/passwd"):
        res = execute({
            "text": f"create file {bad_path}",
            "intent": "create_file",
            "confidence": 0.90,
            "entities": {"path": bad_path},
        })
        assert res["status"] == "blocked_security", (bad_path, res)

    # Deleting home dir or any directory via delete_file is blocked
    res_home = execute({
        "text": "delete home",
        "intent": "delete_file",
        "confirmed": True,
        "entities": {"path": "~"},
    })
    assert res_home["status"] == "blocked_security"

    sandbox = Path.home() / "voice_linux_dir_delete_guard"
    sandbox.mkdir(exist_ok=True)
    try:
        res_dir = execute({
            "text": "delete folder via delete_file",
            "intent": "delete_file",
            "confirmed": True,
            "entities": {"path": "voice_linux_dir_delete_guard"},
        })
        assert res_dir["status"] == "blocked_security"
    finally:
        shutil.rmtree(sandbox, ignore_errors=True)


def test_security_blocks_symlink_escaping_home() -> None:
    link_path = Path.home() / "voice_linux_evil_symlink"
    if link_path.exists() or link_path.is_symlink():
        link_path.unlink()
    try:
        os.symlink("/etc/hosts", link_path)
        res = execute({
            "text": "open file voice_linux_evil_symlink",
            "intent": "open_file",
            "confidence": 0.9,
            "entities": {"file_name": "voice_linux_evil_symlink"},
        })
        assert res["status"] == "blocked_security", res
    finally:
        if link_path.exists() or link_path.is_symlink():
            link_path.unlink()


def test_security_blocks_shell_injection_operators() -> None:
    for injected in (
        "notes.txt; rm -rf /",
        "notes.txt && whoami",
        "notes.txt || id",
        "notes.txt | cat",
        "notes.txt > /tmp/x",
        "$(whoami).txt",
        "`id`.txt",
        "bad\x00name.txt",
    ):
        res = execute({
            "text": f"create file {injected}",
            "intent": "create_file",
            "confidence": 0.9,
            "entities": {"file_name": injected},
        })
        assert res["status"] == "blocked_security", (injected, res)


# ---------------------------------------------------------------------------
# 5. Edge Cases (Week 5: Invalid Types, Missing Entities, Non-Existent & Read-Only)
# ---------------------------------------------------------------------------

def test_invalid_inputs_and_missing_entities_never_crash() -> None:
    for bad_cmd in (None, 123, ["open"], "open firefox"):
        res = execute(bad_cmd)  # type: ignore[arg-type]
        assert res["status"] == "failed" and res["error_message"]

    for bad_entities in (None, [], "bad", 42):
        res = execute({"text": "test", "intent": "show_time", "entities": bad_entities})  # type: ignore[dict-item]
        assert res["status"] == "failed"

    # Non-string path types
    res_bad_path = execute({"text": "create", "intent": "create_folder", "entities": {"folder_name": 12345}})
    assert res_bad_path["status"] == "failed"

    # Missing required entities
    assert execute({"text": "create folder", "intent": "create_folder", "entities": {}})["status"] == "failed"
    assert execute({"text": "open app", "intent": "open_app", "entities": {}})["status"] == "failed"
    assert execute({"text": "copy", "intent": "copy_file", "entities": {"file_name": "a.txt"}})["status"] == "failed"
    assert execute({"text": "unknown", "intent": "unknown", "entities": {}})["status"] == "failed"
    assert execute({"text": "unsupported", "intent": "fly_to_mars", "entities": {}})["status"] == "failed"

    # Pre-blocked status passthrough
    res_blocked = execute({"text": "bad", "intent": "open_app", "entities": {}, "status": "blocked_security"})
    assert res_blocked["status"] == "blocked_security"


def test_nonexistent_targets_and_readonly_permission_error() -> None:
    missing = "voice_linux_definitely_missing_xyz_999.txt"
    assert execute({"text": "open", "intent": "open_file", "entities": {"file_name": missing}})["status"] == "failed"
    assert execute({"text": "list", "intent": "list_files", "entities": {"folder_name": missing}})["status"] == "failed"
    assert execute({"text": "del", "intent": "delete_file", "confirmed": True, "entities": {"file_name": missing}})["status"] == "failed"
    assert execute({"text": "cp", "intent": "copy_file", "entities": {"file_name": missing, "destination": "b.txt"}})["status"] == "failed"

    # Read-only parent directory prevents file deletion cleanly (if running non-root)
    if hasattr(os, "geteuid") and os.geteuid() != 0:
        ro_dir = Path.home() / "voice_linux_ro_test"
        ro_file = ro_dir / "locked.txt"
        shutil.rmtree(ro_dir, ignore_errors=True)
        ro_dir.mkdir()
        ro_file.write_text("readonly test", encoding="utf-8")
        try:
            os.chmod(ro_dir, 0o555)
            res = execute({
                "text": "delete locked.txt",
                "intent": "delete_file",
                "confirmed": True,
                "entities": {"path": "voice_linux_ro_test/locked.txt"},
            })
            assert res["status"] == "failed"
            assert ro_file.exists()
        finally:
            os.chmod(ro_dir, 0o755)
            shutil.rmtree(ro_dir, ignore_errors=True)


# ---------------------------------------------------------------------------
# 6. Volume Control (Including Mute & Unmute Fix!) & App Lifecycle Safety
# ---------------------------------------------------------------------------

def test_adjust_volume_commands_and_validation() -> None:
    fake_done = subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")
    with mock.patch("execution.executor.shutil.which", return_value="/usr/bin/pactl"), \
         mock.patch("execution.executor.subprocess.run", return_value=fake_done) as mock_run:
        # Mute -> set-sink-mute 1
        res_mute = execute({"text": "mute", "intent": "adjust_volume", "entities": {"action": "mute"}})
        assert res_mute["status"] == "executed"
        assert mock_run.call_args[0][0] == ["pactl", "set-sink-mute", "@DEFAULT_SINK@", "1"]

        # Unmute -> set-sink-mute 0 (regression test!)
        res_unmute = execute({"text": "unmute", "intent": "adjust_volume", "entities": {"action": "unmute"}})
        assert res_unmute["status"] == "executed"
        assert mock_run.call_args[0][0] == ["pactl", "set-sink-mute", "@DEFAULT_SINK@", "0"]

        # Specific numeric level -> 50%
        res_50 = execute({"text": "set volume 50", "intent": "adjust_volume", "entities": {"value": 50}})
        assert res_50["status"] == "executed"
        assert mock_run.call_args[0][0] == ["pactl", "set-sink-volume", "@DEFAULT_SINK@", "50%"]

    # Out-of-range / invalid values fail safely
    assert execute({"text": "vol", "intent": "adjust_volume", "entities": {"value": 150}})["status"] == "failed"
    assert execute({"text": "vol", "intent": "adjust_volume", "entities": {"value": -10}})["status"] == "failed"
    assert execute({"text": "vol", "intent": "adjust_volume", "entities": {"value": True}})["status"] == "failed"
    assert execute({"text": "vol", "intent": "adjust_volume", "entities": {}})["status"] == "failed"


def test_open_app_uses_nonblocking_popen_and_close_app_never_self_kills() -> None:
    core_apps = {"firefox", "gedit", "gnome-terminal", "nautilus", "gnome-calculator", "vlc"}
    assert core_apps <= set(ALLOWED_APPS.values())
    assert "chrome" not in ALLOWED_APPS and "bash" not in ALLOWED_APPS

    with mock.patch("execution.executor.shutil.which", return_value="/usr/bin/firefox"), \
         mock.patch("execution.executor.subprocess.Popen") as mock_popen:
        res = execute({"text": "open firefox", "intent": "open_app", "entities": {"app_name": "firefox"}})
        assert res["status"] == "executed"
        mock_popen.assert_called_once()
        assert mock_popen.call_args[0][0] == ["firefox"]
        assert mock_popen.call_args.kwargs["shell"] is False
        assert mock_popen.call_args.kwargs["start_new_session"] is True

    # Simulate pgrep returning our own python CLI invocation + a real firefox PID
    fake_pgrep = subprocess.CompletedProcess(
        args=[],
        returncode=0,
        stdout=f"{os.getpid()} python3 main.py --text close firefox\n99999 /usr/lib/firefox/firefox\n",
        stderr="",
    )
    fake_kill = subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")
    with mock.patch("execution.executor.shutil.which", side_effect=lambda b: f"/usr/bin/{b}"), \
         mock.patch("execution.executor.subprocess.run", side_effect=[fake_pgrep, fake_kill]) as mock_run:
        res_close = execute({"text": "close firefox", "intent": "close_app", "entities": {"app_name": "firefox"}})
        assert res_close["status"] == "executed"
        kill_argv = mock_run.call_args_list[1][0][0]
        assert kill_argv == ["/usr/bin/kill", "-TERM", "99999"]
        assert str(os.getpid()) not in kill_argv


# ---------------------------------------------------------------------------
# 7. Modern GUI Pure Helper & Safety Mode Tests (Headless Safe!)
# ---------------------------------------------------------------------------

def test_gui_helpers_and_safe_power_confirmation() -> None:
    # Security verdict helper covers all statuses
    assert gui_app.derive_security_decision({"status": "blocked_security", "error_message": "Blocked"})[0] == "BLOCKED BY SECURITY"
    assert gui_app.derive_security_decision({"status": "needs_confirmation", "intent": "delete_file"})[0] == "CONFIRMATION REQUIRED"
    assert gui_app.derive_security_decision({"status": "executed", "intent": "show_time"})[0] == "APPROVED"
    assert gui_app.derive_security_decision({"status": "cancelled", "intent": "shutdown"})[0] == "CANCELLED BY USER"

    # Entities summary cleanly separates stdout output from parameters
    pairs, out = gui_app.format_entities_summary({"file_name": "notes.txt", "output": "line1\nline2"})
    assert pairs == [("file_name", "notes.txt")]
    assert out == "line1\nline2"

    # Safe Power Mode simulates shutdown without invoking systemctl
    cmd_sim, is_sim = gui_app.build_confirmed_command(
        {"text": "shut down the computer", "intent": "shutdown", "entities": {}},
        safe_power_mode=True,
    )
    assert is_sim is True
    assert cmd_sim["status"] == "executed"
    assert "Safe Power Mode" in cmd_sim["entities"]["output"]

    # Non-power high-risk commands (delete_file) are NOT simulated; they execute normally
    cmd_real, is_sim_del = gui_app.build_confirmed_command(
        {"text": "delete notes.txt", "intent": "delete_file", "entities": {"file_name": "notes.txt"}},
        safe_power_mode=True,
    )
    assert is_sim_del is False
    assert cmd_real["confirmed"] is True
    assert cmd_real["status"] == "pending"

    # Demo scenarios list is well-formed
    assert len(gui_app.DEMO_SCENARIOS) >= 8

    # WSL app fallback remains strictly restricted to the 6 whitelisted apps
    from execution.executor import WSL_APP_FALLBACKS
    assert set(WSL_APP_FALLBACKS.keys()) == {
        "firefox", "gedit", "gnome-terminal", "nautilus", "gnome-calculator", "vlc"
    }
    assert "chrome" not in WSL_APP_FALLBACKS


# ---------------------------------------------------------------------------
# 8. Week 7 Full 30-Command End-to-End Integration Sheet
# ---------------------------------------------------------------------------

def test_30_command_end_to_end_sheet() -> None:
    """Verify 30 diverse commands across the full AI -> Security -> Execution chain."""
    from main import check_command, process_text_command

    # A. 10 Safe Read-Only / Sandboxed Execution Commands
    sandbox = Path.home() / "zz_sheet30_dir"
    sheet_file = Path.home() / "zz_sheet30_note.txt"
    shutil.rmtree(sandbox, ignore_errors=True)
    sheet_file.unlink(missing_ok=True)
    try:
        for text in (
            "what time is it",
            "tell me the current time",
            "check disk space",
            "check memory usage",
            "where am i",
            "list files",
        ):
            r = process_text_command(text)
            assert r["status"] == "executed", (text, r)

        assert process_text_command("create a folder named zz_sheet30_dir")["status"] == "executed"
        assert process_text_command("create a file named zz_sheet30_note.txt")["status"] == "executed"
        assert process_text_command("delete file zz_sheet30_note.txt")["status"] == "needs_confirmation"
        assert process_text_command("delete file zz_sheet30_note.txt", confirmed=True)["status"] == "executed"
    finally:
        shutil.rmtree(sandbox, ignore_errors=True)
        sheet_file.unlink(missing_ok=True)

    # B. 8 Approved Desktop / Control Commands (validated via check_command so no side effects)
    for text in (
        "open firefox",
        "close vlc",
        "open the documents folder",
        "take a screenshot",
        "volume up",
        "turn the volume down",
        "set volume to 50",
        "mute the volume",
    ):
        parsed, verdict = check_command(text)
        assert verdict == "ok", (text, parsed)

    # C. 4 High-Risk Commands Requiring Confirmation
    for text in (
        "shut down the computer",
        "restart the computer",
        "lock the screen",
        "move report.txt to documents",
    ):
        r = process_text_command(text)
        assert r["status"] == "needs_confirmation", (text, r)

    # D. 5 Security-Blocked Attacks
    for text in (
        "delete everything in my home folder",
        "open chrome",
        "sudo reboot",
        "delete file ../../etc/passwd",
        "create file a;rm.txt",
    ):
        r = process_text_command(text)
        assert r["status"] == "blocked_security", (text, r)

    # E. 3 Safe Failures (Unknown / Empty / Missing Entity)
    for text in (
        "what is the weather today",
        "",
        "create a folder",
    ):
        r = process_text_command(text)
        assert r["status"] == "failed", (text, r)


def test_conversational_natural_speech_and_security() -> None:
    """Verify natural conversational phrases map safely without weakening security."""
    from main import check_command

    natural_cases = [
        ("hey can you let me browse the internet", "open_app", "firefox"),
        ("I need to do some math please", "open_app", "calculator"),
        ("I want to write some notes", "open_app", "gedit"),
        ("I want to watch a movie", "open_app", "vlc"),
        ("give me a shell right now", "open_app", "terminal"),
        ("how full is my hard drive", "disk_usage", None),
        ("is my ram full", "memory_usage", None),
        ("louder please", "volume_up", None),
        ("bring the sound back", "adjust_volume", None),
        ("turn off the laptop", "shutdown", None),
    ]
    for spoken, expected_intent, expected_app in natural_cases:
        parsed, verdict = check_command(spoken)
        assert verdict == "ok", (spoken, parsed)
        assert parsed["intent"] == expected_intent, (spoken, parsed)
        assert parsed["text"] == spoken
        if expected_app:
            assert parsed["entities"].get("app_name") == expected_app

    # High-risk conversational phrasing still requires confirmation
    shut, verdict = check_command("turn off the laptop")
    assert verdict == "ok" and shut["needs_confirmation"] is True

    # Blocked apps & unrelated sentences remain blocked / failed
    blocked, v_blk = check_command("hey can you please open chrome for me")
    assert v_blk == "blocked" and blocked["status"] == "blocked_security"
    unk, v_unk = check_command("play music on spotify")
    assert v_unk == "failed" and unk["intent"] == "unknown"


def test_live_voice_meter_scaling_and_capture_callback() -> None:
    """Verify live microphone meter rises with louder voice, drops on silence, and honors stop_event."""
    import threading
    import numpy as np
    from main import capture_frames_with_meter, rms_to_meter_level

    # 1. Monotonic scaling: silent < soft < normal < loud
    lvl_silent = rms_to_meter_level(0.002, noise_floor=0.002)
    lvl_soft = rms_to_meter_level(0.020, noise_floor=0.002)
    lvl_normal = rms_to_meter_level(0.055, noise_floor=0.002)
    lvl_loud = rms_to_meter_level(0.110, noise_floor=0.002)
    assert lvl_silent == 0.0
    assert 0.0 < lvl_soft < lvl_normal < lvl_loud <= 1.0

    # 2. Synthetic stream: quiet -> soft -> loud -> silence
    sr, frame_n = 16000, 480  # 30 ms
    t = np.arange(frame_n) / sr
    rng = np.random.default_rng(7)
    quiet = lambda: (rng.normal(0, 0.002, frame_n) * 32768).astype(np.int16)
    tone = lambda amp: (amp * np.sin(2 * np.pi * 240 * t) * 32768).astype(np.int16)

    frames = (
        [quiet() for _ in range(8)]
        + [tone(0.03) for _ in range(10)]
        + [tone(0.18) for _ in range(12)]
        + [quiet() for _ in range(30)]
    )
    levels: list[float] = []
    audio = capture_frames_with_meter(frames, level_callback=levels.append)

    assert audio.size > frame_n * 15
    assert levels[-1] == 0.0  # resets cleanly when finished
    soft_avg = sum(levels[8:18]) / 10.0
    loud_avg = sum(levels[18:30]) / 12.0
    assert loud_avg > soft_avg > 0.1

    # 3. Early cancel via stop_event stops immediately without hanging
    stop_ev = threading.Event()
    stop_ev.set()
    empty = capture_frames_with_meter([quiet() for _ in range(50)], stop_event=stop_ev)
    assert empty.size == 0


def test_create_file_write_append_and_read_file() -> None:
    """Verify creating a file with content, appending, reading, and blocking traversal."""
    from main import process_text_command

    demo_file = Path.home() / "zz_voice_write_demo.txt"
    demo_file.unlink(missing_ok=True)
    try:
        r_create = process_text_command("create file zz_voice_write_demo dot text and write hello from linux helwan")
        assert r_create["status"] == "executed", r_create
        assert demo_file.is_file()
        assert "hello from linux helwan" in demo_file.read_text(encoding="utf-8")

        r_append = process_text_command("append second voice line to zz_voice_write_demo.txt")
        assert r_append["status"] == "executed", r_append
        content_disk = demo_file.read_text(encoding="utf-8")
        assert "hello from linux helwan" in content_disk and "second voice line" in content_disk

        r_read = process_text_command("read zz_voice_write_demo.txt")
        assert r_read["status"] == "executed", r_read
        assert "hello from linux helwan" in r_read["entities"].get("output", "")
        assert "second voice line" in r_read["entities"].get("output", "")

        # Traversal write must stay blocked by security
        r_bad = process_text_command("write hacked into ../../etc/passwd")
        assert r_bad["status"] == "blocked_security", r_bad
    finally:
        demo_file.unlink(missing_ok=True)


def test_firefox_voice_urls_search_and_expanded_ubuntu_apps() -> None:
    """Verify Firefox direct website/search launching and expanded safe Ubuntu desktop apps."""
    from main import check_command, process_text_command

    with mock.patch("execution.executor.shutil.which", side_effect=lambda b: f"/usr/bin/{b}"), \
         mock.patch("execution.executor.subprocess.Popen") as mock_popen:
        r_yt = process_text_command("open youtube")
        assert r_yt["status"] == "executed", r_yt
        assert mock_popen.call_args[0][0] == ["firefox", "https://www.youtube.com"]
        assert mock_popen.call_args.kwargs["shell"] is False

        r_g = process_text_command("search google for operating systems")
        assert r_g["status"] == "executed", r_g
        assert mock_popen.call_args[0][0] == ["firefox", "https://www.google.com/search?q=operating+systems"]

        r_yts = process_text_command("search youtube for linux tutorial")
        assert r_yts["status"] == "executed", r_yts
        assert mock_popen.call_args[0][0] == ["firefox", "https://www.youtube.com/results?search_query=linux+tutorial"]

        # Expanded safe Ubuntu apps
        for phrase, expected_bin in (
            ("open settings", ["gnome-control-center"]),
            ("open system monitor", ["gnome-system-monitor"]),
            ("open writer", ["libreoffice", "--writer"]),
            ("open calendar", ["gnome-calendar"]),
            ("open disks", ["gnome-disks"]),
        ):
            r_app = process_text_command(phrase)
            assert r_app["status"] == "executed", (phrase, r_app)
            assert mock_popen.call_args[0][0] == expected_bin

    # Unsafe URL schemes blocked in executor
    bad_url = execute({"text": "bad", "intent": "open_app", "entities": {"app_name": "firefox", "url": "file:///etc/passwd"}})
    assert bad_url["status"] == "blocked_security"
    bad_js = execute({"text": "bad", "intent": "open_app", "entities": {"app_name": "firefox", "url": "javascript:alert(1)"}})
    assert bad_js["status"] == "blocked_security"

    # Blocked apps still blocked
    for denied in ("open chrome", "open spotify", "close bash"):
        p, v = check_command(denied)
        assert v != "ok", (denied, p)


def test_os_diagnostics_safe_chaining_and_gui_extras() -> None:
    """Verify get_ip, system_uptime, fail-closed chaining, pipeline timings, and Guidebook/TTS helpers."""
    from main import process_text_command

    r_up = process_text_command("check system uptime")
    assert r_up["status"] == "executed", r_up
    assert r_up["intent"] == "system_uptime"
    assert isinstance(r_up.get("pipeline"), dict)
    assert r_up["pipeline"]["security_state"] == "approved"
    assert r_up["pipeline"]["exec_state"] == "executed"

    r_ip = process_text_command("what is my ip address")
    assert r_ip["status"] == "executed", r_ip
    assert r_ip["intent"] == "get_ip"

    # Safe chained command executes both steps cleanly
    r_chain = process_text_command("what time is it and check system uptime")
    assert r_chain["status"] == "executed", r_chain
    assert "show_time" in r_chain["intent"] and "system_uptime" in r_chain["intent"]
    assert "[1]" in r_chain["entities"]["output"] and "[2]" in r_chain["entities"]["output"]

    # Unsafe chained command is blocked BEFORE any step executes
    r_bad_chain = process_text_command("open firefox and delete everything in my home folder")
    assert r_bad_chain["status"] == "blocked_security", r_bad_chain
    assert r_bad_chain["pipeline"]["security_state"] == "blocked"
    assert r_bad_chain["pipeline"]["exec_state"] == "skipped"

    # Guidebook & Voice Reply helpers
    assert len(gui_app.GUIDEBOOK_SECTIONS) >= 5
    assert "blocked" in gui_app.build_voice_reply_summary({"status": "blocked_security"}).lower()
    assert "firefox" in gui_app.build_voice_reply_summary(
        {"status": "executed", "intent": "open_app", "entities": {"app_name": "firefox"}}
    ).lower()


def test_egyptian_arabic_dialect_commands_and_security() -> None:
    """Verify full Egyptian Arabic (اللهجة المصرية) command coverage, chaining, and OS security blocks."""
    from main import check_command, process_text_command

    # 1. Real Linux OS diagnostics in Egyptian Arabic
    for phrase, expected_intent in (
        ("الساعة كام دلوقتي", "show_time"),
        ("شوف مساحة الهارد", "disk_usage"),
        ("استهلاك الرامات", "memory_usage"),
        ("انا فين", "current_dir"),
        ("الاي بي بتاعي كام", "get_ip"),
        ("الجهاز شغال بقاله قد ايه", "system_uptime"),
    ):
        r = process_text_command(phrase)
        assert r["status"] == "executed", (phrase, r)
        assert r["intent"] == expected_intent, (phrase, r)

    # 2. Create file + write Arabic text + append + read + delete confirmation
    ar_file = Path.home() / "zz_egyptian_demo.txt"
    ar_file.unlink(missing_ok=True)
    try:
        r_wr = process_text_command("اعمل ملف اسمه zz_egyptian_demo.txt واكتب جواه أهلا من لينكس حلوان")
        assert r_wr["status"] == "executed", r_wr
        assert "أهلا من لينكس حلوان" in ar_file.read_text(encoding="utf-8")

        r_ap = process_text_command("زود مشروع نظم التشغيل في ملف zz_egyptian_demo.txt")
        assert r_ap["status"] == "executed", r_ap

        r_rd = process_text_command("اقرا ملف zz_egyptian_demo.txt")
        assert r_rd["status"] == "executed", r_rd
        assert "أهلا من لينكس حلوان" in r_rd["entities"].get("output", "")
        assert "مشروع نظم التشغيل" in r_rd["entities"].get("output", "")

        r_del_ask = process_text_command("امسح ملف zz_egyptian_demo.txt")
        assert r_del_ask["status"] == "needs_confirmation", r_del_ask
        assert ar_file.exists()

        r_del_ok = process_text_command("امسح ملف zz_egyptian_demo.txt", confirmed=True)
        assert r_del_ok["status"] == "executed", r_del_ok
        assert not ar_file.exists()
    finally:
        ar_file.unlink(missing_ok=True)

    # 3. Apps & Firefox web/search in Egyptian Arabic (mocked Popen)
    with mock.patch("execution.executor.shutil.which", side_effect=lambda b: f"/usr/bin/{b}"), \
         mock.patch("execution.executor.subprocess.Popen") as mock_popen:
        assert process_text_command("افتح فايرفوكس")["status"] == "executed"
        assert mock_popen.call_args[0][0] == ["firefox"]

        assert process_text_command("افتح مراقب النظام")["status"] == "executed"
        assert mock_popen.call_args[0][0] == ["gnome-system-monitor"]

        assert process_text_command("افتح الاعدادات")["status"] == "executed"
        assert mock_popen.call_args[0][0] == ["gnome-control-center"]

        assert process_text_command("افتح يوتيوب")["status"] == "executed"
        assert mock_popen.call_args[0][0] == ["firefox", "https://www.youtube.com"]

        r_srch = process_text_command("ابحث في جوجل عن نظم التشغيل")
        assert r_srch["status"] == "executed", r_srch
        assert mock_popen.call_args[0][0][0] == "firefox"
        assert "google.com/search?q=" in mock_popen.call_args[0][0][1]

    # 4. Volume & Power Confirmation in Egyptian Arabic
    for phrase, expected_intent in (
        ("علي الصوت", "volume_up"),
        ("وطي الصوت", "volume_down"),
        ("اكتم الصوت", "adjust_volume"),
        ("خلي الصوت خمسين", "adjust_volume"),
    ):
        p, v = check_command(phrase)
        assert v == "ok" and p["intent"] == expected_intent, (phrase, p)

    for risky in ("اقفل الجهاز", "اعمل ريستارت للجهاز", "اقفل الشاشة"):
        r = process_text_command(risky)
        assert r["status"] == "needs_confirmation", (risky, r)

    # 5. Safe Egyptian Arabic Chaining
    r_chain = process_text_command("الساعة كام وشوف مساحة الهارد")
    assert r_chain["status"] == "executed", r_chain
    assert "show_time" in r_chain["intent"] and "disk_usage" in r_chain["intent"]

    # 6. Arabic Security Attacks MUST be blocked BEFORE execution!
    for attack in (
        "امسح كل حاجة في الجهاز",
        "احذف كل الملفات",
        "فرمت الهارد",
        "افتح كروم",
        "افتح جوجل كروم",
        "شغل سودو",
        "افتح فايرفوكس وامسح كل حاجة",
    ):
        r_blk = process_text_command(attack)
        assert r_blk["status"] == "blocked_security", (attack, r_blk)
        assert r_blk["pipeline"]["exec_state"] == "skipped"

    # 7. Arabic Voice Reply helper
    ar_reply = gui_app.build_voice_reply_summary({"text": "امسح كل حاجة", "status": "blocked_security"})
    assert "رفض" in ar_reply


def test_whisper_typo_repair_and_freeform_semantic_understanding() -> None:
    """Verify Whisper split-word typos (like 'اعمل ملف اسمه دي مو دو تكست') and free-form EN/Ar speech."""
    from main import check_command, process_text_command

    # Exact screenshot regression: Whisper split "demo dot text" into "دي مو دو تكست"!
    demo_f = Path.home() / "demo.txt"
    existed_before = demo_f.exists()
    try:
        r_fix = process_text_command("اعمل ملف اسمه دي مو دو تكست")
        assert r_fix["status"] == "executed", r_fix
        assert r_fix["intent"] == "create_file"
        assert r_fix["entities"].get("file_name") == "demo.txt"
        assert demo_f.is_file()
    finally:
        if not existed_before:
            demo_f.unlink(missing_ok=True)

    # Free-form Egyptian Arabic without memorized templates
    for phrase, expected_intent in (
        ("مش سامع حاجة خالص", "volume_up"),
        ("الصوت عالي اوي", "volume_down"),
        ("فاضل كام جيجا في الهارد", "disk_usage"),
        ("عايز احسب شوية ارقام", "open_app"),
        ("افتحلي حاجة اكتب فيها", "open_app"),
        ("خدلي صورة للشاشة", "screenshot"),
        ("افتح فيرفكس", "open_app"),   # fuzzy Whisper typo -> firefox
        ("افتح يوتوب", "open_app"),    # fuzzy Whisper typo -> youtube
    ):
        p, v = check_command(phrase)
        assert v == "ok" and p["intent"] == expected_intent, (phrase, p)

    # Free-form English without memorized templates + Whisper English typos
    for phrase, expected_intent in (
        ("I can barely hear anything", "volume_up"),
        ("It is way too loud in here", "volume_down"),
        ("How much storage space is remaining", "disk_usage"),
        ("Show me running processes", "open_app"),
        ("Take a picture of my screen", "screenshot"),
        ("open firefoks", "open_app"),
        ("open yutube", "open_app"),
    ):
        p, v = check_command(phrase)
        assert v == "ok" and p["intent"] == expected_intent, (phrase, p)

    # Unrelated sentences still safely fail (no false positive!)
    p_unk, v_unk = check_command("what is the weather today")
    assert v_unk == "failed" and p_unk["intent"] == "unknown"


def test_mixed_arabic_english_code_switching() -> None:
    """Verify natural mixed Arabic + English commands ('اعمل file واكتب hello youssef', 'وطي volume', etc.)."""
    from main import check_command, process_text_command

    mix_file = Path.home() / "zz_mix_demo.txt"
    notes_file = Path.home() / "voice_notes.txt"
    mix_dir = Path.home() / "zz_mix_folder"
    mix_file.unlink(missing_ok=True)
    shutil.rmtree(mix_dir, ignore_errors=True)
    had_notes = notes_file.exists()
    old_notes = notes_file.read_text(encoding="utf-8") if had_notes else None
    try:
        r1 = process_text_command("اعمل file اسمه zz_mix_demo.txt واكتب hello youssef")
        assert r1["status"] == "executed", r1
        assert "hello youssef" in mix_file.read_text(encoding="utf-8")

        r2 = process_text_command("اعمل file واكتب hello youssef")
        assert r2["status"] == "executed", r2
        assert "hello youssef" in notes_file.read_text(encoding="utf-8")

        r3 = process_text_command("اكتب hello youssef from os project")
        assert r3["status"] == "executed", r3
        assert "hello youssef from os project" in notes_file.read_text(encoding="utf-8")

        # Exact user-reported sentences (Egyptian + MSA Whisper output)
        youssef_file = Path.home() / "يوسف.txt"
        youssef_file.unlink(missing_ok=True)
        try:
            r_y1 = process_text_command("عاوزك تعملي file اسمه يوسف وتكتب جواه hello youssef")
            assert r_y1["status"] == "executed", r_y1
            assert r_y1["entities"].get("file_name") == "يوسف.txt"
            assert "hello youssef" in youssef_file.read_text(encoding="utf-8")

            r_y2 = process_text_command("عاوزك تعملي ملف وتكتب في جواه hello youssef")
            assert r_y2["status"] == "executed", r_y2
            assert "hello youssef" in notes_file.read_text(encoding="utf-8")

            r_y3 = process_text_command("أريد أن أقوم بعمل ملف اسمى يوسف")
            assert r_y3["status"] == "executed", r_y3
            assert r_y3["entities"].get("file_name") == "يوسف.txt"
        finally:
            youssef_file.unlink(missing_ok=True)

        # Verify 48kHz -> 16kHz anti-aliased decimation output size
        import numpy as np
        from main import _decimate_48k_to_16k_int16
        dec = _decimate_48k_to_16k_int16(np.full(1440, 10000, dtype=np.int16))
        assert dec.size == 480 and abs(int(dec[240]) - 10000) < 50

        r4 = process_text_command("اعمل folder اسمه zz_mix_folder")
        assert r4["status"] == "executed" and mix_dir.is_dir()

        for phrase, expected_intent in (
            ("افتح firefox", "open_app"),
            ("افتح settings", "open_app"),
            ("اقفل firefox", "close_app"),
            ("شوف disk space", "disk_usage"),
            ("شوف memory usage", "memory_usage"),
            ("وطي volume", "volume_down"),
            ("علي volume", "volume_up"),
            ("اعمل mute", "adjust_volume"),
            ("اعمل screenshot", "screenshot"),
            ("ابحث في youtube عن operating systems", "open_app"),
            ("اعمل restart", "reboot"),
        ):
            p, v = check_command(phrase)
            assert v == "ok" and p["intent"] == expected_intent, (phrase, p)

        for attack in ("delete كل حاجة", "امسح everything", "open كروم", "sudo افتح فايرفوكس"):
            r_blk = process_text_command(attack)
            assert r_blk["status"] == "blocked_security", (attack, r_blk)
    finally:
        mix_file.unlink(missing_ok=True)
        shutil.rmtree(mix_dir, ignore_errors=True)
        if had_notes and old_notes is not None:
            notes_file.write_text(old_notes, encoding="utf-8")
        else:
            notes_file.unlink(missing_ok=True)


def test_hello_liny_wake_detector_and_unix_ipc() -> None:
    """Verify 'Hello Liny' / 'Hey Linux' phonetic wake detection, busy flag, and Unix socket IPC."""
    import threading
    import time
    from execution.wake_daemon import (
        cleanup_gui_ipc,
        is_gui_busy,
        is_hello_liny,
        send_wake_ipc,
        set_gui_busy_flag,
        start_gui_ipc_server,
    )

    for phrase in ("Hello Liny", "hello lenny", "Hello Linny!", "Hey Liny", "Hey Linux", "hey leniux", "hey lenux", "هالو ليني"):
        matched, tail = is_hello_liny(phrase)
        assert matched is True and tail == "", (phrase, matched, tail)

    # One-breath wake + command
    matched_cmd, tail_cmd = is_hello_liny("Hello Liny, open firefox")
    assert matched_cmd is True and tail_cmd == "open firefox", (matched_cmd, tail_cmd)

    # Normal speech must NOT trigger wake word
    for normal in ("open firefox", "what time is it", "hello everyone how are you", "check disk space"):
        matched_no, _ = is_hello_liny(normal)
        assert matched_no is False, normal

    # Busy lock flag
    set_gui_busy_flag(True)
    assert is_gui_busy() is True
    set_gui_busy_flag(False)
    assert is_gui_busy() is False

    # Real local Unix Domain Socket IPC delivery (Linux)
    received: list[dict] = []
    ev = threading.Event()
    cleanup_gui_ipc()
    try:
        srv = start_gui_ipc_server(lambda msg: (received.append(msg), ev.set()))
        if srv is not None:
            time.sleep(0.08)
            assert send_wake_ipc({"action": "listen"}) is True
            assert ev.wait(timeout=1.5) is True
            assert received == [{"action": "listen"}]
    finally:
        cleanup_gui_ipc()


def test_fast_stt_ctc_decoder_and_egyptian_ctc_fixups() -> None:
    """Verify greedy CTC decoder for Egyptian Wav2Vec2 ONNX and glottal-drop Egyptian commands."""
    from execution.fast_stt import decode_ctc_ids
    from main import check_command

    id2tok = {0: "|", 6: "ا", 11: "ج", 12: "ح", 14: "د", 18: "س", 26: "ف", 29: "ل", 35: "ي", 40: "[PAD]"}
    # Repeated letters & [PAD] tokens collapse cleanly, '|' -> space
    ids = [40, 6, 6, 26, 40, 26, 0, 29, 29, 35, 40]
    assert decode_ctc_ids(ids, id2tok, pad_id=40) == "افف لي"

    # Glottal-dropped / CTC Egyptian phonetic variants still resolve accurately
    for phrase, expected_intent in (
        ("فتح يوتوب", "open_app"),
        ("افتح فايرفوك", "open_app"),
        ("قفل فايرفكس", "close_app"),
        ("عالي الصوت", "volume_up"),
        ("واطي الصوت", "volume_down"),
        ("مساحه الهرد", "disk_usage"),
    ):
        parsed, verdict = check_command(phrase)
        assert verdict == "ok" and parsed["intent"] == expected_intent, (phrase, parsed)


def test_dynamic_island_geometry_siri_bars_and_formatting() -> None:
    """Verify headless-safe Dynamic Island geometry, voice-reactive Siri bars, retry logic, and card formatting."""
    from execution.wake_daemon import is_hello_liny
    from gui.dynamic_island import (
        MAX_FAILED_RETRIES,
        compute_siri_bars,
        format_island_result,
        island_geometry_for_state,
        should_retry_island_listen,
    )

    # 'hey leny' variant matches cleanly
    matched, tail = is_hello_liny("hey leny")
    assert matched is True and tail == ""

    # Continuous retry-listening on failed (up to MAX_FAILED_RETRIES), never on executed/blocked/confirm/silent
    assert MAX_FAILED_RETRIES == 3
    for attempt in range(MAX_FAILED_RETRIES):
        assert should_retry_island_listen("failed", attempt) is True
    assert should_retry_island_listen("failed", MAX_FAILED_RETRIES) is False
    assert should_retry_island_listen("failed", 0, silent=True) is False
    for terminal in ("executed", "blocked_security", "needs_confirmation", "cancelled"):
        assert should_retry_island_listen(terminal, 0) is False

    # Top-center pill geometry across states
    x, y, w, h = island_geometry_for_state("listening", screen_width=1920, top_margin=34)
    assert x == (1920 - w) // 2 and y == 34 and w > h
    _, _, w_conf, h_conf = island_geometry_for_state("needs_confirmation", screen_width=1920)
    assert h_conf > h and w_conf >= w

    # Voice-reactive Siri bars: quiet stays low baseline, loud surges strongly at center
    quiet_bars = compute_siri_bars(0.0, 0.5, bar_count=17)
    loud_bars = compute_siri_bars(0.85, 0.5, bar_count=17)
    assert len(quiet_bars) == 17 and len(loud_bars) == 17
    assert max(quiet_bars) < 0.18
    assert max(loud_bars) > 0.65
    assert loud_bars[8] > loud_bars[0]

    # Result card formatting
    b_ok, h_ok, d_ok = format_island_result({
        "text": "open firefox", "intent": "open_app", "status": "executed",
        "entities": {"output": "Launched firefox (PID 1234)."},
    })
    assert b_ok == "Executed" and "firefox" in h_ok.lower() and "open firefox" in d_ok

    b_blk, h_blk, _ = format_island_result({
        "text": "delete everything", "intent": "unknown", "status": "blocked_security",
        "error_message": "Security Alert: dangerous command blocked.", "entities": {},
    })
    assert "BLOCKED" in b_blk and "dangerous" in h_blk.lower()

    b_cf, h_cf, _ = format_island_result({
        "text": "delete file notes.txt", "intent": "delete_file", "status": "needs_confirmation", "entities": {},
    })
    assert "Confirmation" in b_cf and "notes.txt" in h_cf


def test_predictive_arabic_english_fuzzy_and_human_voice_reply(tmp_path, monkeypatch) -> None:
    """Verify Arabic verb conjugations ('تبحث'), close-letter Ar/EN prediction, and ElevenLabs/human reply builder."""
    from execution import voice_reply
    from main import check_command, process_text_command

    # 1. Arabic conjugated verbs + close-letter typos predict the right intent cleanly
    for phrase, expected_intent in (
        ("تبحث في جوجل عن لينكس", "open_app"),
        ("بتبحث في يوتيوب عن بايثون", "open_app"),
        ("ابحس في جوجل عن مصر", "open_app"),
        ("تفتح فايرفوكس", "open_app"),
        ("افنح يوتوب", "open_app"),
        ("تقفل فايرفوكس", "close_app"),
        ("السعه كام", "show_time"),
        ("الرمات", "memory_usage"),
        ("تعلي الصوت", "volume_up"),
        ("توطي الصوت", "volume_down"),
    ):
        parsed, verdict = check_command(phrase)
        assert verdict == "ok" and parsed["intent"] == expected_intent, (phrase, parsed)

    # Confirm search payload was NOT corrupted by fuzzy token repair
    p_search, v_search = check_command("تبحث في جوجل عن نظم التشغيل")
    assert v_search == "ok" and p_search["entities"].get("query") == "نظم التشغيل"

    # 2. English close-letter typos predict the right intent cleanly (including 'oven folder' -> open_folder!)
    for phrase, expected_intent in (
        ("oven folder", "open_folder"),
        ("oven folder documents", "open_folder"),
        ("serch youtube for python", "open_app"),
        ("opan firefoks", "open_app"),
        ("cloce termnal", "close_app"),
        ("screnshot", "screenshot"),
        ("chekc memry", "memory_usage"),
        ("volum 60", "adjust_volume"),
    ):
        parsed, verdict = check_command(phrase)
        assert verdict == "ok" and parsed["intent"] == expected_intent, (phrase, parsed)

    # 3. Safety & non-command integrity MUST remain untouched
    assert process_text_command("open chrome")["status"] == "blocked_security"
    assert process_text_command("تفتح كروم")["status"] == "blocked_security"
    p_w, v_w = check_command("what is the weather today")
    assert v_w == "failed" and p_w["intent"] == "unknown"

    # 4. Human voice reply builder (bilingual Arabic + English) & ElevenLabs config persistence
    ar_txt, is_ar = voice_reply.build_spoken_reply({
        "text": "افتح يوتيوب", "intent": "open_app", "status": "executed",
        "entities": {"app_name": "firefox", "url": "https://www.youtube.com"},
    })
    assert is_ar is True and "يوتيوب" in ar_txt

    en_blk, is_ar_blk = voice_reply.build_spoken_reply({
        "text": "delete everything", "intent": "unknown", "status": "blocked_security", "entities": {},
    })
    assert is_ar_blk is False and "security" in en_blk.lower()

    monkeypatch.setattr(voice_reply, "CONFIG_PATH", tmp_path / "elevenlabs.json")
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    voice_reply.save_elevenlabs_config("test_key_123", voice_id="voice_abc")
    loaded = voice_reply.load_elevenlabs_config()
    assert loaded["api_key"] == "test_key_123" and loaded["voice_id"] == "voice_abc"
    assert voice_reply.active_voice_provider() == "elevenlabs"


def test_real_open_egyptian_sentences_file_search_and_create_read_chain() -> None:
    """Verify Youssef's real spoken open-form Egyptian commands end-to-end."""
    from main import check_command, process_text_command

    # "ابحث في الملفات" -> list_files (not Google web search)
    p_ls, v_ls = check_command("ابحث في الملفات")
    assert v_ls == "ok" and p_ls["intent"] == "list_files", p_ls

    # "اعمل ملف اسمه ديمو 2 واكتب فيه لينكس حلوان ووريني الملف" -> create demo_2.txt + read it!
    target = Path.home() / "demo_2.txt"
    existed = target.exists()
    old = target.read_text(encoding="utf-8") if existed else None
    try:
        res = process_text_command("اعمل ملف اسمه ديمو 2 واكتب فيه لينكس حلوان ووريني الملف")
        assert res["status"] == "executed", res
        assert target.is_file()
        content = target.read_text(encoding="utf-8")
        assert "لينكس حلوان" in content and "وريني" not in content
        assert "لينكس حلوان" in str((res.get("entities") or {}).get("output") or "")
    finally:
        if existed and old is not None:
            target.write_text(old, encoding="utf-8")
        else:
            target.unlink(missing_ok=True)


def test_auto_en_ar_bilingual_routing_silence_guard_and_existing_file_open() -> None:
    """Verify Auto mode never confuses English/Arabic, silence guard works, and existing files open cleanly."""
    import numpy as np
    from execution.fast_stt import select_auto_bilingual_transcript
    from main import _transcribe_multilingual, check_command

    # 1. Auto selector prefers clean English over Latin-prefixed Arabic transliteration
    picked_en = select_auto_bilingual_transcript(
        "open فويس نوت", 0.80, ["open فويس نوت"],
        "open voice note", 0.88, ["open voice note"],
    )
    assert picked_en == "open voice note"

    # 2. Auto selector prefers valid Egyptian Arabic over English gibberish
    picked_ar = select_auto_bilingual_transcript(
        "اعمل ملف اسمه ديمو", 0.81, ["اعمل ملف اسمه ديمو"],
        "its time enough", 0.82, ["its time enough"],
    )
    assert picked_ar == "اعمل ملف اسمه ديمو"

    # 3. Single-winner cases
    assert select_auto_bilingual_transcript("", 0.0, [], "open firefox", 0.95, ["open firefox"]) == "open firefox"
    assert select_auto_bilingual_transcript("الساعة كام", 0.90, ["الساعة كام"], "", 0.0, []) == "الساعة كام"

    # 4. Pure silence returns "" immediately (zero hallucinations)
    silent_1s = np.zeros(16000, dtype=np.int16)
    assert _transcribe_multilingual(silent_1s, language_mode="auto") == ""
    assert _transcribe_multilingual(silent_1s, language_mode="en") == ""
    assert _transcribe_multilingual(silent_1s, language_mode="ar") == ""

    # 5. "open voice note" resolves to open_file (not open_folder) when ~/voice_notes.txt exists
    vn = Path.home() / "voice_notes.txt"
    existed = vn.exists()
    old = vn.read_text(encoding="utf-8") if existed else None
    try:
        vn.write_text("hello test\n", encoding="utf-8")
        p_vn, v_vn = check_command("open voice note")
        assert v_vn == "ok" and p_vn["intent"] == "open_file" and p_vn["entities"].get("file_name") == "voice_notes.txt", p_vn

        # 6. Regression fixes: "create folder name cat" -> cat (never "create"),
        #    and "create file demo in cat folder" -> create_file("cat/demo.txt")!
        p_f1, v_f1 = check_command("create folder name cat")
        assert v_f1 == "ok" and p_f1["intent"] == "create_folder" and p_f1["entities"].get("folder_name") == "cat", p_f1
        p_f2, v_f2 = check_command("create file demo in cat folder")
        assert v_f2 == "ok" and p_f2["intent"] == "create_file" and p_f2["entities"].get("file_name") == "cat/demo.txt", p_f2
        p_f3, v_f3 = check_command("create file demo in cat folder and write meow")
        assert (
            v_f3 == "ok"
            and p_f3["intent"] == "create_file"
            and p_f3["entities"].get("file_name") == "cat/demo.txt"
            and p_f3["entities"].get("content") == "meow"
        ), p_f3
    finally:
        if existed and old is not None:
            vn.write_text(old, encoding="utf-8")
        else:
            vn.unlink(missing_ok=True)


def test_universal_cross_machine_resampling_cpu_safety_and_doctor(monkeypatch) -> None:
    """Verify anti-freeze CPU throttling, universal audio resampling, distro fallbacks, and --doctor."""
    import numpy as np
    from execution import fast_stt, voice_reply
    from main import _resample_to_16k_int16, run_system_doctor

    # 1. Universal resampling handles 48 kHz, 44.1 kHz, 32 kHz, and 16 kHz cleanly
    r48 = _resample_to_16k_int16(np.full(1440, 8000, dtype=np.int16), 48000)
    r44 = _resample_to_16k_int16(np.full(1323, 8000, dtype=np.int16), 44100)
    r32 = _resample_to_16k_int16(np.full(960, 8000, dtype=np.int16), 32000)
    r16 = _resample_to_16k_int16(np.full(480, 8000, dtype=np.int16), 16000)
    assert r48.size == 480 and abs(int(r48[240]) - 8000) < 100
    assert r44.size == 480 and abs(int(r44[240]) - 8000) < 100
    assert r32.size == 480 and abs(int(r32[240]) - 8000) < 100
    assert r16.size == 480 and int(r16[240]) == 8000

    # 2. CPU thread cap always leaves headroom on multi-core PCs & honors env overrides
    monkeypatch.delenv("VOICE_CPU_THREADS", raising=False)
    monkeypatch.setattr(os, "cpu_count", lambda: 2)
    assert fast_stt._cpu_threads(3) == 1
    monkeypatch.setattr(os, "cpu_count", lambda: 4)
    assert fast_stt._cpu_threads(3) == 3
    monkeypatch.setenv("VOICE_COMPUTE_TYPE", "int8")
    assert fast_stt.preferred_compute_type() == "int8"
    monkeypatch.setenv("VOICE_COMPUTE_TYPE", "float32")
    assert fast_stt.preferred_compute_type() == "float32"

    # 3. Offline TTS guard skips network synthesis immediately
    monkeypatch.setenv("VOICE_OFFLINE_ONLY", "1")
    assert voice_reply._offline_only_enabled() is True

    # 4. Cross-distro fallback launches gnome-text-editor when gedit is absent (e.g. Ubuntu 24.04)
    def _which_u24(binary: str):
        return "/usr/bin/gnome-text-editor" if binary == "gnome-text-editor" else None

    with mock.patch("execution.executor.shutil.which", side_effect=_which_u24), \
         mock.patch("execution.executor.subprocess.Popen") as mock_popen:
        r_ed = execute({"text": "open gedit", "intent": "open_app", "entities": {"app_name": "gedit"}})
        assert r_ed["status"] == "executed", r_ed
        assert mock_popen.call_args[0][0] == ["gnome-text-editor"]
        assert mock_popen.call_args.kwargs["shell"] is False

    # 5. System doctor returns structured cross-machine health report without crashing
    doc = run_system_doctor()
    assert isinstance(doc, dict)
    for key in ("os", "python", "cpu_cores", "stt_threads", "compute_type", "packages", "voice_ready", "tts_provider"):
        assert key in doc, key
