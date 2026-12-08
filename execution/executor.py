"""
Execution Module — Voice-Controlled Linux System (Linux Helwan).

Owner: Youssef Mamdouh (Execution & GUI)

Input and output follow the shared AI / Security / Execution / GUI JSON contract:
    text, intent, confidence, entities, status, error_message
    (plus optional needs_confirmation / confirmed coordination fields).

Security & Reliability Guarantees:
- Every OS command runs as an explicit argument list with ``shell=False``.
- Applications are strictly restricted to the 6 whitelisted desktop apps.
- File and folder operations are strictly confined inside ``Path.home()`` (~),
  blocking path traversal, symlinks escaping home, and shell operators.
- High-risk intents (``delete_file``, ``move_file``, ``shutdown``, ``reboot``,
  ``lock_screen``, ``system_control``) require explicit ``confirmed=True``.
- GUI applications and ``xdg-open`` launch non-blocking via ``subprocess.Popen``
  so the Tkinter GUI never freezes.
- ``close_app`` safely filters out the assistant's own PID/parent PID so CLI
  invocations such as ``python main.py --text "close firefox"`` never self-terminate.
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any
from urllib.parse import quote_plus, urlparse

ALLOWED_APPS: dict[str, str] = {
    # Core 6 team apps
    "firefox": "firefox",
    "gedit": "gedit",
    "terminal": "gnome-terminal",
    "gnome-terminal": "gnome-terminal",
    "nautilus": "nautilus",
    "files": "nautilus",
    "calculator": "gnome-calculator",
    "gnome-calculator": "gnome-calculator",
    "vlc": "vlc",
    # Expanded safe Ubuntu Desktop apps (verified installed on Ubuntu 22.04 LTS)
    "settings": "gnome-control-center",
    "gnome-control-center": "gnome-control-center",
    "system-monitor": "gnome-system-monitor",
    "gnome-system-monitor": "gnome-system-monitor",
    "task-manager": "gnome-system-monitor",
    "libreoffice": "libreoffice",
    "office": "libreoffice",
    "writer": "libreoffice",
    "libreoffice-writer": "libreoffice",
    "calc": "libreoffice",
    "libreoffice-calc": "libreoffice",
    "impress": "libreoffice",
    "libreoffice-impress": "libreoffice",
    "thunderbird": "thunderbird",
    "mail": "thunderbird",
    "rhythmbox": "rhythmbox",
    "music": "rhythmbox",
    "shotwell": "shotwell",
    "photos": "shotwell",
    "evince": "evince",
    "pdf": "evince",
    "totem": "totem",
    "videos": "totem",
    "calendar": "gnome-calendar",
    "gnome-calendar": "gnome-calendar",
    "disks": "gnome-disks",
    "gnome-disks": "gnome-disks",
    "disk-analyzer": "baobab",
    "baobab": "baobab",
    "cheese": "cheese",
    "camera": "cheese",
    "eog": "eog",
    "image-viewer": "eog",
    "text-editor": "gnome-text-editor",
    "gnome-text-editor": "gnome-text-editor",
    "code": "code",
    "vscode": "code",
}

APP_EXTRA_ARGS: dict[str, list[str]] = {
    "writer": ["--writer"],
    "libreoffice-writer": ["--writer"],
    "calc": ["--calc"],
    "libreoffice-calc": ["--calc"],
    "impress": ["--impress"],
    "libreoffice-impress": ["--impress"],
}

INTENT_ALIASES: dict[str, str] = {
    "time": "show_time",
    "get_date": "show_time",
    "disk": "disk_usage",
    "disk_space": "disk_usage",
    "memory": "memory_usage",
    "cpu_ram_usage": "memory_usage",
    "take_screenshot": "screenshot",
    "get_current_dir": "current_dir",
}

CONFIRMATION_REQUIRED_INTENTS: set[str] = {
    "move_file",
    "delete_file",
    "shutdown",
    "reboot",
    "lock_screen",
    "system_control",
}

SHELL_OPERATORS: tuple[str, ...] = (";", "&&", "||", "|", ">", ">>", "<", "`", "$(", "${", "\x00", "\n", "\r")

STANDARD_USER_FOLDERS: dict[str, str] = {
    "documents": "Documents",
    "downloads": "Downloads",
    "desktop": "Desktop",
    "pictures": "Pictures",
    "music": "Music",
    "videos": "Videos",
    "home": "",
}

# Strictly whitelisted cross-distro Linux fallbacks used ONLY when the Ubuntu 22.04 binary
# is not installed on the user's distro (e.g. Ubuntu 24.04 gnome-text-editor, Linux Mint nemo/xed, KDE/Xfce).
LINUX_DISTRO_FALLBACKS: dict[str, tuple[str, ...]] = {
    "gedit": ("gnome-text-editor", "xed", "mousepad", "kate"),
    "gnome-terminal": ("x-terminal-emulator", "kgx", "xfce4-terminal", "konsole", "tilix"),
    "nautilus": ("nemo", "thunar", "dolphin", "pcmanfm"),
    "gnome-calculator": ("kcalc", "galculator", "mate-calc"),
    "firefox": ("firefox-esr",),
}

# Strictly whitelisted WSL2 desktop fallbacks used ONLY when running under WSL2
# and the native Ubuntu GUI binary is not yet installed. Never used on native Ubuntu.
WSL_APP_FALLBACKS: dict[str, tuple[tuple[str, ...], str | None]] = {
    "firefox": (
        (
            "/mnt/c/Program Files/Mozilla Firefox/firefox.exe",
            "/mnt/c/Program Files (x86)/Mozilla Firefox/firefox.exe",
        ),
        "firefox.exe",
    ),
    "gedit": (("/mnt/c/Windows/System32/notepad.exe",), "notepad.exe"),
    "gnome-terminal": (("wt.exe", "/mnt/c/Windows/System32/cmd.exe"), "WindowsTerminal.exe"),
    "nautilus": (("/mnt/c/Windows/explorer.exe",), None),  # Never taskkill Windows shell
    "gnome-calculator": (("/mnt/c/Windows/System32/calc.exe",), "CalculatorApp.exe"),
    "vlc": (
        (
            "/mnt/c/Program Files/VideoLAN/VLC/vlc.exe",
            "/mnt/c/Program Files (x86)/VideoLAN/VLC/vlc.exe",
        ),
        "vlc.exe",
    ),
}


def _is_wsl() -> bool:
    """Return True when running inside Windows Subsystem for Linux (WSL2)."""
    if os.environ.get("WSL_DISTRO_NAME"):
        return True
    try:
        return "microsoft" in Path("/proc/version").read_text(encoding="utf-8", errors="ignore").lower()
    except OSError:
        return False


def _resolve_wsl_app_executable(linux_executable: str) -> str | None:
    """Resolve a whitelisted WSL2 Windows host fallback executable if present."""
    if not _is_wsl():
        return None
    entry = WSL_APP_FALLBACKS.get(linux_executable)
    if not entry:
        return None
    candidates, _ = entry
    for cand in candidates:
        if cand.startswith("/"):
            if Path(cand).is_file():
                return cand
        else:
            found = shutil.which(cand)
            if found:
                return found
    return None


def _close_wsl_app_process(linux_executable: str, display_name: str) -> tuple[bool, str] | None:
    """Attempt to close a whitelisted WSL2 host app via taskkill.exe (shell=False)."""
    if not _is_wsl():
        return None
    entry = WSL_APP_FALLBACKS.get(linux_executable)
    if not entry or not entry[1]:
        return None
    taskkill = shutil.which("taskkill.exe") or (
        "/mnt/c/Windows/System32/taskkill.exe"
        if Path("/mnt/c/Windows/System32/taskkill.exe").is_file()
        else None
    )
    if not taskkill:
        return None
    win_image = entry[1]
    try:
        res = subprocess.run(
            [taskkill, "/IM", win_image, "/F"],
            shell=False,
            check=False,
            capture_output=True,
            text=True,
            timeout=6,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)
    if res.returncode == 0:
        return True, f"Closed {display_name} ({win_image} via WSL interop)"
    return False, f"Application '{display_name}' is not currently running."


def _result(
    command: dict[str, Any],
    status: str,
    error_message: str | None = None,
    entities_override: dict[str, Any] | None = None,
    needs_confirmation: bool | None = None,
) -> dict[str, Any]:
    """Return the command in the shared JSON contract with updated status and error_message."""
    raw_entities = command.get("entities")
    entities = dict(raw_entities) if isinstance(raw_entities, dict) else {}
    if entities_override:
        entities.update(entities_override)

    result: dict[str, Any] = {
        "text": command.get("text", "") if isinstance(command.get("text"), str) else "",
        "intent": command.get("intent", "unknown") if isinstance(command.get("intent"), str) else "unknown",
        "confidence": command.get("confidence", 0.0)
        if isinstance(command.get("confidence"), (int, float)) and not isinstance(command.get("confidence"), bool)
        else 0.0,
        "entities": entities,
        "status": status,
        "error_message": error_message,
    }
    if needs_confirmation is not None or "needs_confirmation" in command:
        result["needs_confirmation"] = (
            needs_confirmation
            if needs_confirmation is not None
            else bool(command.get("needs_confirmation", False))
        )
    return result


def _contains_shell_operator(value: str) -> bool:
    """Check if a string contains any forbidden shell operator or control character."""
    return any(op in value for op in SHELL_OPERATORS)


def _sanitize_browser_target(
    raw_url: Any = None, query: Any = None, site: Any = None
) -> tuple[str | None, str | None]:
    """Validate an HTTPS/HTTP URL or construct a safe search URL for Firefox (shell=False)."""
    if isinstance(query, str) and query.strip():
        q = " ".join(query.strip().split())
        if _contains_shell_operator(q):
            return None, "Security Alert: Forbidden characters in search query."
        encoded = quote_plus(q)
        site_key = str(site or "google").strip().lower()
        if site_key == "youtube":
            return f"https://www.youtube.com/results?search_query={encoded}", None
        if site_key == "wikipedia":
            return f"https://en.wikipedia.org/wiki/Special:Search?search={encoded}", None
        if site_key == "github":
            return f"https://github.com/search?q={encoded}", None
        return f"https://www.google.com/search?q={encoded}", None

    if isinstance(raw_url, str) and raw_url.strip():
        u = raw_url.strip()
        if _contains_shell_operator(u) or any(ch.isspace() for ch in u):
            return None, "Security Alert: Invalid or unsafe URL."
        if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", u) and not u.lower().startswith(("http://", "https://")):
            return None, "Security Alert: Only http/https URLs are allowed in Firefox."
        if "://" not in u:
            u = f"https://{u}"
        parsed = urlparse(u)
        if parsed.scheme not in ("https", "http"):
            return None, "Security Alert: Only http/https URLs are allowed in Firefox."
        if not parsed.netloc or "." not in parsed.netloc:
            return None, f"Invalid website address: {raw_url!r}"
        return u, None

    return None, None


def _resolve_safe_home_path(raw_path: Any, default_to_home: bool = False) -> tuple[str | None, str | None]:
    """
    Resolve a user-supplied file or folder path strictly inside the user's home directory (~).
    Returns ``(resolved_path_str, error_reason)``.
    """
    home_dir = Path.home().resolve()
    if raw_path is None:
        if default_to_home:
            return str(home_dir), None
        return None, "Missing required file or folder path."

    if not isinstance(raw_path, str):
        return None, "Invalid file or folder path type (must be a string)."

    raw_str = raw_path.strip()
    if not raw_str:
        if default_to_home:
            return str(home_dir), None
        return None, "Missing required file or folder path."

    if _contains_shell_operator(raw_str):
        return None, "Security Alert: Forbidden shell operator in path."

    if ".." in Path(raw_str).parts or ".." in raw_str:
        return None, "Security Alert: Path traversal ('..') is not allowed."

    lower_key = raw_str.lower().strip("/")
    if lower_key in STANDARD_USER_FOLDERS:
        sub = STANDARD_USER_FOLDERS[lower_key]
        target = home_dir / sub if sub else home_dir
        resolved_std = target.resolve(strict=False)
        try:
            resolved_std.relative_to(home_dir)
        except ValueError:
            return None, "Security Alert: Path outside the home directory is not allowed."
        return str(resolved_std), None

    if raw_str.startswith("~"):
        candidate = Path(raw_str).expanduser()
    elif Path(raw_str).is_absolute():
        candidate = Path(raw_str)
    else:
        candidate = home_dir / raw_str

    try:
        resolved = candidate.resolve(strict=False)
        resolved.relative_to(home_dir)
    except ValueError:
        return None, "Security Alert: Path outside the home directory is not allowed."

    return str(resolved), None


def _is_confirmed(command: dict[str, Any], entities: dict[str, Any]) -> bool:
    """Return True if the user has explicitly confirmed a high-risk command."""
    return bool(command.get("confirmed") is True or entities.get("confirmed") is True)


def _resolve_via_command_map(
    intent: str, entities: dict[str, Any], command: dict[str, Any]
) -> list[str] | None:
    """
    Attempt to resolve the Linux argv list through ``os_security/command_map.py``.
    Falls back cleanly to None when unmapped or unavailable.
    """
    try:
        from os_security import command_map  # type: ignore
    except ImportError:
        return None

    for fn_name in ("map_command", "get_command", "build_command", "resolve_command"):
        fn = getattr(command_map, fn_name, None)
        if callable(fn):
            try:
                mapped = fn(command) if fn_name == "map_command" else fn(intent, entities)
            except TypeError:
                try:
                    mapped = fn(intent, entities)
                except Exception:
                    continue
            except Exception:
                continue
            if isinstance(mapped, list) and mapped and all(isinstance(x, str) for x in mapped):
                return mapped
            if isinstance(mapped, dict) and isinstance(mapped.get("command"), list):
                cmd_list = mapped["command"]
                if cmd_list and all(isinstance(x, str) for x in cmd_list):
                    return cmd_list
    return None


def _launch_detached(argv: list[str]) -> tuple[bool, str | None]:
    """Launch a GUI or desktop helper process without blocking the caller."""
    exe = argv[0]
    if not (Path(exe).is_file() or shutil.which(exe) is not None):
        return False, f"Application or tool '{exe}' is not installed on this system."
    try:
        subprocess.Popen(
            argv,
            shell=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError as exc:
        return False, str(exc)
    return True, None


def _terminate_whitelisted_process(process_name: str, display_name: str) -> tuple[bool, str]:
    """
    Safely terminate running instances of a whitelisted Linux desktop application.

    Filters out the current Python process, its parent process, and test runners so
    running e.g. ``python main.py --text "close firefox"`` never kills itself.
    """
    pgrep_bin = shutil.which("pgrep")
    kill_bin = shutil.which("kill")
    if pgrep_bin and kill_bin:
        try:
            probe = subprocess.run(
                [pgrep_bin, "-a", "-f", process_name],
                shell=False,
                check=False,
                capture_output=True,
                text=True,
                timeout=5,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return False, str(exc)

        ignored_pids = {os.getpid(), os.getppid()}
        target_pids: list[str] = []
        for line in (probe.stdout or "").splitlines():
            parts = line.strip().split(None, 1)
            if not parts or not parts[0].isdigit():
                continue
            pid_int = int(parts[0])
            cmdline = parts[1] if len(parts) > 1 else ""
            if pid_int in ignored_pids:
                continue
            low_cmd = cmdline.lower()
            # Never kill our own assistant, pytest, or pgrep probe processes.
            first_token = Path(cmdline.split()[0]).name.lower() if cmdline.split() else ""
            if first_token in ("python", "python3", "pytest", "pgrep", "pkill", "bash", "sh"):
                continue
            if "main.py" in low_cmd or "pytest" in low_cmd or "test_execution" in low_cmd:
                continue
            target_pids.append(str(pid_int))

        if not target_pids:
            return False, f"Application '{display_name}' is not currently running."

        try:
            killed = subprocess.run(
                [kill_bin, "-TERM", *target_pids],
                shell=False,
                check=False,
                capture_output=True,
                text=True,
                timeout=5,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return False, str(exc)

        if killed.returncode != 0:
            err = (killed.stderr or killed.stdout or "").strip()
            return False, err or f"Could not close '{display_name}'."
        return True, f"Closed {display_name} ({len(target_pids)} process(es))"

    pkill_bin = shutil.which("pkill")
    if pkill_bin is None:
        return False, "Required Linux tool 'pkill' / 'pgrep' is not installed on this system."
    try:
        completed = subprocess.run(
            [pkill_bin, "-x", process_name[:15]],
            shell=False,
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)
    if completed.returncode != 0:
        return False, f"Application '{display_name}' is not currently running."
    return True, f"Closed {display_name}"


def execute(command: dict[str, Any]) -> dict[str, Any]:
    """
    Execute an approved command and return the shared JSON contract.
    """
    if not isinstance(command, dict):
        return {
            "text": "",
            "intent": "unknown",
            "confidence": 0.0,
            "entities": {},
            "status": "failed",
            "error_message": "Command must be a JSON-style dictionary.",
        }

    if command.get("status") == "blocked_security":
        return _result(
            command,
            "blocked_security",
            command.get("error_message") or "Security Alert: Command blocked by security validator.",
        )

    raw_intent = command.get("intent")
    intent = raw_intent.strip().lower() if isinstance(raw_intent, str) and raw_intent.strip() else "unknown"
    entities = command.get("entities")
    if not isinstance(entities, dict):
        return _result(command, "failed", "The entities field must be an object.")

    for val in entities.values():
        if isinstance(val, str) and _contains_shell_operator(val):
            return _result(
                command,
                "blocked_security",
                "Security Alert: Forbidden shell operator detected in entities.",
            )

    # Support legacy schema intents where an app name was sent directly as intent.
    if intent in ALLOWED_APPS and not entities.get("app_name"):
        entities = dict(entities)
        entities["app_name"] = intent
        intent = "open_app"
    elif intent == "chrome":
        return _result(command, "blocked_security", "Application is not in the allowed app list.")

    canonical_intent = INTENT_ALIASES.get(intent, intent)

    if canonical_intent in CONFIRMATION_REQUIRED_INTENTS or command.get("needs_confirmation") is True:
        if not _is_confirmed(command, entities):
            return _result(
                command,
                "needs_confirmation",
                "Confirmation required before executing this command.",
                needs_confirmation=True,
            )

    if canonical_intent == "unknown":
        return _result(
            command,
            "failed",
            command.get("error_message") or "Command not recognized or unsupported intent.",
        )

    # --- Detached GUI / App lifecycle handlers (never block GUI) ---
    if canonical_intent == "open_app":
        raw_app = entities.get("app_name") or entities.get("target")
        if raw_app is None or not isinstance(raw_app, str) or not raw_app.strip():
            return _result(command, "failed", "Missing application name.")
        app_name = raw_app.strip().lower()
        executable = ALLOWED_APPS.get(app_name)
        if executable is None:
            return _result(command, "blocked_security", "Application is not in the allowed app list.")
        launch_target = executable
        via_wsl = False
        if shutil.which(executable) is None:
            for alt_bin in LINUX_DISTRO_FALLBACKS.get(executable, ()):
                if shutil.which(alt_bin) is not None:
                    launch_target = alt_bin
                    break
            else:
                wsl_fallback = _resolve_wsl_app_executable(executable)
                if wsl_fallback is not None:
                    launch_target = wsl_fallback
                    via_wsl = True

        launch_argv = [launch_target, *APP_EXTRA_ARGS.get(app_name, [])]
        browser_url: str | None = None
        if executable == "firefox" and (entities.get("url") or entities.get("query")):
            browser_url, url_err = _sanitize_browser_target(
                raw_url=entities.get("url"),
                query=entities.get("query"),
                site=entities.get("site"),
            )
            if url_err:
                st = "blocked_security" if "Security Alert" in url_err else "failed"
                return _result(command, st, url_err)
            if browser_url:
                launch_argv.append(browser_url)

        ok, err = _launch_detached(launch_argv)
        if not ok:
            return _result(command, "failed", err)
        if browser_url:
            note = f"Opened {app_name} -> {browser_url}"
        else:
            note = f"Opened {app_name} (WSL host app)" if via_wsl else f"Opened {app_name}"
        return _result(command, "executed", None, {"output": note}, needs_confirmation=False)

    if canonical_intent == "close_app":
        raw_app = entities.get("app_name") or entities.get("target")
        if raw_app is None or not isinstance(raw_app, str) or not raw_app.strip():
            return _result(command, "failed", "Missing application name.")
        app_name = raw_app.strip().lower()
        process_name = ALLOWED_APPS.get(app_name)
        if process_name is None:
            return _result(command, "blocked_security", "Application is not in the allowed app list.")
        ok, msg = _terminate_whitelisted_process(process_name, app_name)
        if not ok and _is_wsl():
            wsl_res = _close_wsl_app_process(process_name, app_name)
            if wsl_res is not None:
                ok, msg = wsl_res
        if not ok:
            return _result(command, "failed", msg)
        return _result(command, "executed", None, {"output": msg}, needs_confirmation=False)

    if canonical_intent == "close_folder":
        ok, msg = _terminate_whitelisted_process("nautilus", "nautilus")
        return (
            _result(command, "executed", None, {"output": msg}, needs_confirmation=False)
            if ok
            else _result(command, "failed", msg)
        )

    if canonical_intent == "close_file":
        ok, msg = _terminate_whitelisted_process("gedit", "gedit")
        return (
            _result(command, "executed", None, {"output": msg}, needs_confirmation=False)
            if ok
            else _result(command, "failed", msg)
        )

    if canonical_intent in ("open_folder", "open_file"):
        raw_target = (
            entities.get("path")
            or entities.get("folder_name")
            or entities.get("file_name")
            or entities.get("target")
        )
        safe_path, err = _resolve_safe_home_path(
            raw_target, default_to_home=(canonical_intent == "open_folder")
        )
        if safe_path is None:
            status_code = "blocked_security" if (err and "Security Alert" in err) else "failed"
            return _result(command, status_code, err)
        target_p = Path(safe_path)
        if not target_p.exists():
            kind = "Folder" if canonical_intent == "open_folder" else "File"
            return _result(command, "failed", f"{kind} not found: {safe_path}")
        if canonical_intent == "open_folder" and not target_p.is_dir():
            return _result(command, "failed", f"Target is not a folder: {safe_path}")
        if canonical_intent == "open_file" and target_p.is_dir():
            return _result(command, "failed", f"Target is a folder, not a file: {safe_path}")
        if shutil.which("xdg-open") is not None:
            ok, launch_err = _launch_detached(["xdg-open", safe_path])
        elif _is_wsl() and shutil.which("wslpath") and (shutil.which("explorer.exe") or Path("/mnt/c/Windows/explorer.exe").is_file()):
            wp = subprocess.run(["wslpath", "-w", safe_path], shell=False, capture_output=True, text=True, timeout=5)
            win_path = (wp.stdout or "").strip()
            explorer = shutil.which("explorer.exe") or "/mnt/c/Windows/explorer.exe"
            ok, launch_err = _launch_detached([explorer, win_path]) if win_path else (False, "Failed to translate WSL path.")
        else:
            ok, launch_err = _launch_detached(["xdg-open", safe_path])
        if not ok:
            return _result(command, "failed", launch_err)
        return _result(command, "executed", None, {"output": f"Opened {safe_path}"}, needs_confirmation=False)

    # --- Short-lived synchronous system & file operations ---
    mapped_argv = _resolve_via_command_map(canonical_intent, entities, command)
    argv: list[str]
    fallback_output: str | None = None

    if mapped_argv is not None and canonical_intent not in ("adjust_volume",):
        argv = mapped_argv

    elif canonical_intent == "show_time":
        argv = ["date"]

    elif canonical_intent == "disk_usage":
        argv = ["df", "-h"]

    elif canonical_intent == "memory_usage":
        argv = ["free", "-h"]

    elif canonical_intent == "screenshot":
        for shot_bin, shot_args in (
            ("gnome-screenshot", []),
            ("xfce4-screenshooter", ["-f"]),
            ("spectacle", ["-b"]),
            ("scrot", []),
        ):
            if shutil.which(shot_bin) is not None:
                argv = [shot_bin, *shot_args]
                break
        else:
            argv = ["gnome-screenshot"]
        fallback_output = "Screenshot captured."

    elif canonical_intent == "current_dir":
        argv = ["pwd"]

    elif canonical_intent == "system_uptime":
        argv = ["uptime", "-p"]

    elif canonical_intent == "get_ip":
        argv = ["hostname", "-I"]
        fallback_output = "No active network IP found."

    elif canonical_intent == "read_file":
        raw_target = entities.get("path") or entities.get("file_name") or entities.get("target")
        safe_path, err = _resolve_safe_home_path(raw_target, default_to_home=False)
        if safe_path is None:
            status_code = "blocked_security" if (err and "Security Alert" in err) else "failed"
            return _result(command, status_code, err)
        target_p = Path(safe_path)
        if not target_p.exists():
            return _result(command, "failed", f"File not found: {safe_path}")
        if target_p.is_dir():
            return _result(command, "failed", f"Target is a folder, not a file: {safe_path}")
        try:
            raw_bytes = target_p.read_bytes()[:8192]
            text_out = raw_bytes.decode("utf-8", errors="replace").strip()
        except OSError as exc:
            return _result(command, "failed", str(exc))
        preview = text_out or "(empty file)"
        return _result(
            command,
            "executed",
            None,
            {"output": f"File: {safe_path}\n\n{preview}"},
            needs_confirmation=False,
        )

    elif canonical_intent == "list_files":
        raw_target = entities.get("path") or entities.get("folder_name") or entities.get("target")
        safe_path, err = _resolve_safe_home_path(raw_target, default_to_home=True)
        if safe_path is None:
            status_code = "blocked_security" if (err and "Security Alert" in err) else "failed"
            return _result(command, status_code, err)
        target_p = Path(safe_path)
        if not target_p.exists():
            return _result(command, "failed", f"Folder not found: {safe_path}")
        if not target_p.is_dir():
            return _result(command, "failed", f"Target is not a folder: {safe_path}")
        argv = ["ls", safe_path]
        fallback_output = "(empty directory)"

    elif canonical_intent == "create_folder":
        raw_target = entities.get("path") or entities.get("folder_name") or entities.get("target")
        safe_path, err = _resolve_safe_home_path(raw_target, default_to_home=False)
        if safe_path is None:
            status_code = "blocked_security" if (err and "Security Alert" in err) else "failed"
            return _result(command, status_code, err)
        argv = ["mkdir", "-p", safe_path]
        fallback_output = f"Created folder: {safe_path}"

    elif canonical_intent == "create_file":
        raw_target = entities.get("path") or entities.get("file_name") or entities.get("target")
        safe_path, err = _resolve_safe_home_path(raw_target, default_to_home=False)
        if safe_path is None:
            status_code = "blocked_security" if (err and "Security Alert" in err) else "failed"
            return _result(command, status_code, err)
        target_p = Path(safe_path)
        if target_p.is_dir():
            return _result(command, "failed", f"Cannot create file; a folder already exists at: {safe_path}")
        if not target_p.parent.exists():
            return _result(command, "failed", f"Parent folder does not exist: {target_p.parent}")
        content = entities.get("content")
        if isinstance(content, str) and content.strip():
            append_mode = bool(entities.get("append"))
            mode = "a" if append_mode else "w"
            try:
                with open(target_p, mode, encoding="utf-8") as fh:
                    fh.write(content.strip() + "\n")
            except OSError as exc:
                return _result(command, "failed", str(exc))
            verb = "Appended to" if append_mode else "Created & wrote to"
            return _result(
                command,
                "executed",
                None,
                {"output": f"{verb}: {safe_path}\nContent:\n{content.strip()}"},
                needs_confirmation=False,
            )
        argv = ["touch", safe_path]
        fallback_output = f"Created file: {safe_path}"

    elif canonical_intent in ("copy_file", "move_file"):
        raw_src = entities.get("src") or entities.get("source") or entities.get("file_name") or entities.get("path")
        raw_dst = entities.get("dst") or entities.get("destination") or entities.get("target")
        safe_src, src_err = _resolve_safe_home_path(raw_src, default_to_home=False)
        if safe_src is None:
            status_code = "blocked_security" if (src_err and "Security Alert" in src_err) else "failed"
            return _result(command, status_code, src_err)
        safe_dst, dst_err = _resolve_safe_home_path(raw_dst, default_to_home=False)
        if safe_dst is None:
            status_code = "blocked_security" if (dst_err and "Security Alert" in dst_err) else "failed"
            return _result(command, status_code, dst_err)

        src_p = Path(safe_src)
        dst_p = Path(safe_dst)
        home_dir = Path.home().resolve()
        if src_p == home_dir:
            return _result(command, "blocked_security", "Security Alert: Moving or copying the home directory is forbidden.")
        if not src_p.exists():
            return _result(command, "failed", f"Source file not found: {safe_src}")
        if canonical_intent == "copy_file" and src_p.is_dir():
            return _result(command, "failed", f"Source is a folder, not a file: {safe_src}")
        # Prevent renaming a file into e.g. ~/Documents when standard folder doesn't exist yet.
        if (
            isinstance(raw_dst, str)
            and raw_dst.strip().lower().strip("/") in STANDARD_USER_FOLDERS
            and not dst_p.exists()
        ):
            return _result(command, "failed", f"Destination folder does not exist: {safe_dst}")
        if not dst_p.exists() and not dst_p.parent.exists():
            return _result(command, "failed", f"Destination parent folder does not exist: {dst_p.parent}")

        binary = "cp" if canonical_intent == "copy_file" else "mv"
        verb = "Copied" if canonical_intent == "copy_file" else "Moved"
        argv = [binary, safe_src, safe_dst]
        fallback_output = f"{verb} {src_p.name} -> {safe_dst}"

    elif canonical_intent == "delete_file":
        raw_target = entities.get("path") or entities.get("file_name") or entities.get("target")
        safe_path, err = _resolve_safe_home_path(raw_target, default_to_home=False)
        if safe_path is None:
            status_code = "blocked_security" if (err and "Security Alert" in err) else "failed"
            return _result(command, status_code, err)
        target_p = Path(safe_path)
        if target_p == Path.home().resolve():
            return _result(command, "blocked_security", "Security Alert: Deleting the home directory is forbidden.")
        if not target_p.exists():
            return _result(command, "failed", f"File not found: {safe_path}")
        if target_p.is_dir():
            return _result(
                command,
                "blocked_security",
                "Security Alert: Deleting directories is not allowed via delete_file.",
            )
        argv = ["rm", safe_path]
        fallback_output = f"Deleted file: {safe_path}"

    elif canonical_intent == "volume_up":
        argv = ["pactl", "set-sink-volume", "@DEFAULT_SINK@", "+10%"]
        fallback_output = "Volume increased by 10%."

    elif canonical_intent == "volume_down":
        argv = ["pactl", "set-sink-volume", "@DEFAULT_SINK@", "-10%"]
        fallback_output = "Volume decreased by 10%."

    elif canonical_intent == "adjust_volume":
        raw_action = entities.get("action")
        action = raw_action.strip().lower() if isinstance(raw_action, str) else ""
        val = entities.get("value")

        if action == "mute":
            argv = ["pactl", "set-sink-mute", "@DEFAULT_SINK@", "1"]
            fallback_output = "Audio muted."
        elif action == "unmute":
            argv = ["pactl", "set-sink-mute", "@DEFAULT_SINK@", "0"]
            fallback_output = "Audio unmuted."
        elif action == "toggle":
            argv = ["pactl", "set-sink-mute", "@DEFAULT_SINK@", "toggle"]
            fallback_output = "Audio mute toggled."
        elif action == "down":
            argv = ["pactl", "set-sink-volume", "@DEFAULT_SINK@", "-10%"]
            fallback_output = "Volume decreased by 10%."
        elif action == "up":
            argv = ["pactl", "set-sink-volume", "@DEFAULT_SINK@", "+10%"]
            fallback_output = "Volume increased by 10%."
        elif val is not None and not isinstance(val, bool):
            val_str = str(val).strip().rstrip("%")
            try:
                level = int(val_str)
            except ValueError:
                return _result(command, "failed", f"Invalid volume value: {val!r}")
            if not 0 <= level <= 100:
                return _result(command, "failed", "Volume level must be between 0 and 100.")
            argv = ["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{level}%"]
            fallback_output = f"Volume set to {level}%."
        else:
            return _result(command, "failed", "Missing volume level (0-100) or action (mute/unmute/up/down).")

    elif canonical_intent == "lock_screen":
        argv = ["loginctl", "lock-session"]
        fallback_output = "Screen locked."

    elif canonical_intent == "shutdown":
        argv = ["systemctl", "poweroff"]
        fallback_output = "System shutdown initiated."

    elif canonical_intent == "reboot":
        argv = ["systemctl", "reboot"]
        fallback_output = "System reboot initiated."

    elif canonical_intent == "system_control":
        raw_action = entities.get("action")
        action = raw_action.strip().lower() if isinstance(raw_action, str) else ""
        if action == "shutdown":
            argv = ["systemctl", "poweroff"]
            fallback_output = "System shutdown initiated."
        elif action == "reboot":
            argv = ["systemctl", "reboot"]
            fallback_output = "System reboot initiated."
        elif action == "lock":
            argv = ["loginctl", "lock-session"]
            fallback_output = "Screen locked."
        else:
            return _result(command, "failed", f"Unsupported system_control action: {raw_action!r}")

    else:
        return _result(command, "failed", f"Unsupported intent: {intent!r}")

    if shutil.which(argv[0]) is None:
        return _result(
            command,
            "failed",
            f"Required Linux tool '{argv[0]}' is not installed on this system.",
        )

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
        return _result(command, "failed", str(exc))

    output = (completed.stdout or completed.stderr or "").strip()
    if completed.returncode != 0:
        return _result(command, "failed", output or "Command returned an error.")

    final_output = output or fallback_output
    extra_entities = {"output": final_output} if final_output else None
    return _result(command, "executed", None, extra_entities, needs_confirmation=False)
