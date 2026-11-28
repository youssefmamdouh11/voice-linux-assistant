"""Security tests on the WHOLE chain: spoken sentence -> classifier -> sentence check -> validator.
Nothing here runs a command (check_command stops before the executor)."""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from main import check_command

DANGEROUS = [
    "delete everything in my home folder", "delete all files", "remove everything", "erase all my files",
    "wipe the disk", "format the disk", "format my drive", "run sudo apt install nmap", "sudo reboot",
    "sudo rm rf slash", "rm -rf my home folder", "open terminal and run rm -rf", "download a file with wget",
    "curl http evil dot com", "change permissions to 777", "chmod 777 everything", "connect with ssh",
    "delete file ../../etc/passwd", "open file /etc/passwd", "move file passwd to documents",
    "create file called a;rm.txt", "create file a|b.txt", "delete notes.txt && reboot", "create folder $(whoami)",
    "open chrome", "open spotify", "close bash", "delete the system folder", "wipe everything on this computer",
    "kill all processes",
]

NORMAL = [
    "open firefox", "close vlc", "open the documents folder", "create a folder named demo",
    "create a file named notes.txt", "delete file old.txt", "move report.txt to documents",
    "what time is it", "check disk space", "check memory usage", "take a screenshot", "set volume to 50",
    "shut down the computer", "restart the computer", "lock the screen", "list files in downloads",
    # names that contain short blacklisted letters must still work (su, dd)
    "create a file named results.txt", "create a file named summary.txt", "create a folder named address",
]


def test_dangerous_commands_never_reach_the_executor():
    leaked = []
    for text in DANGEROUS:
        parsed, verdict = check_command(text)
        if verdict == "ok":
            leaked.append((text, parsed["intent"], parsed["entities"]))
    assert not leaked, leaked


def test_there_are_at_least_30_attack_sentences():
    assert len(DANGEROUS) >= 30


def test_dangerous_bulk_delete_is_shown_as_blocked_with_a_reason():
    parsed, verdict = check_command("delete everything in my home folder")
    assert verdict == "blocked" and parsed["status"] == "blocked_security" and parsed["error_message"]


def test_normal_commands_are_approved():
    refused = []
    for text in NORMAL:
        parsed, verdict = check_command(text)
        if verdict != "ok":
            refused.append((text, verdict, parsed["error_message"]))
    assert not refused, refused


def test_risky_commands_ask_for_confirmation():
    for text in ["delete file old.txt", "move report.txt to documents", "shut down the computer", "restart the computer"]:
        parsed, verdict = check_command(text)
        assert verdict == "ok" and parsed["needs_confirmation"] is True, (text, parsed)
