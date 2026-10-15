"""Safe unit tests: subprocess is mocked, so no OS commands run."""
from unittest.mock import Mock, patch

from execution.executor import execute
from os_security.validator import validate


def command(intent, entities=None):
    return {"text": "test command", "intent": intent, "confidence": 1.0, "entities": entities or {}}


def test_open_allowed_app_is_approved():
    result = validate(command("open_app", {"app_name": "firefox"}))
    assert result["status"] == "APPROVED"
    assert result["command"] == ["firefox"]


def test_unknown_app_is_rejected():
    assert validate(command("open_app", {"app_name": "not-allowed"}))["status"] == "REJECTED"


def test_system_control_requires_confirmation():
    result = validate(command("system_control", {"action": "shutdown"}))
    assert result["status"] == "NEEDS_CONFIRMATION"
    assert "command" not in result


def test_confirmed_system_control_is_approved_without_running_it():
    result = validate(command("system_control", {"action": "shutdown"}), confirmed=True)
    assert result["status"] == "APPROVED"
    assert result["command"] == ["systemctl", "poweroff"]


def test_path_outside_home_is_rejected():
    result = validate(command("create_folder", {"path": "/etc/voice-assistant-test"}))
    assert result["status"] == "REJECTED"


def test_executor_refuses_unapproved_command():
    result = execute({"status": "NEEDS_CONFIRMATION", "reason": "Confirm first."})
    assert result["success"] is False
    assert result["message"] == "Confirm first."


@patch("execution.executor.subprocess.run")
def test_executor_uses_argument_list_without_shell(mock_run):
    mock_run.return_value = Mock(returncode=0, stdout="ok", stderr="")
    result = execute({"status": "APPROVED", "command": ["printf", "ok"]})
    assert result["success"] is True
    assert result["output"] == "ok"
    mock_run.assert_called_once()
    assert mock_run.call_args.kwargs["shell"] is False
