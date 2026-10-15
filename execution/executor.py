"""Run only command argument lists approved by the security validator."""
import subprocess
from typing import Any


def execute(validated_command: dict[str, Any]) -> dict[str, Any]:
    """Execute an APPROVED command. Never uses a shell."""
    if not isinstance(validated_command, dict):
        return {"success": False, "output": "", "message": "Invalid validation result."}
    if validated_command.get("status") != "APPROVED":
        return {
            "success": False,
            "output": "",
            "message": validated_command.get("reason", "Command was not approved."),
        }

    argv = validated_command.get("command")
    if (
        not isinstance(argv, list)
        or not argv
        or not all(isinstance(arg, str) for arg in argv)
    ):
        return {"success": False, "output": "", "message": "Approved command must contain a valid argument list."}

    try:
        completed = subprocess.run(
            argv,
            shell=False,
            check=False,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"success": False, "output": "", "message": f"Execution failed: {exc}"}

    output = (completed.stdout or completed.stderr or "").strip()
    return {
        "success": completed.returncode == 0,
        "output": output,
        "message": "Command completed." if completed.returncode == 0 else "Command returned an error.",
    }
