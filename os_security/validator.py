import json
import os
import re
import logging

logging.basicConfig(
    filename='security.log',
    level=logging.WARNING,
    format='%(asctime)s - %(levelname)s - %(message)s'
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

ALLOWED_INTENT_ALIASES = {
    "open_app", "close_app", "time", "show_time", "get_date",
    "disk", "disk_usage", "disk_space", "memory", "memory_usage", "cpu_ram_usage",
    "screenshot", "take_screenshot", "list_files", "current_dir", "get_current_dir",
    "open_folder", "close_folder", "create_folder", "create_file",
    "open_file", "close_file", "read_file", "copy_file", "move_file", "delete_file",
    "volume_up", "volume_down", "adjust_volume", "lock_screen",
    "shutdown", "reboot", "system_control", "system_uptime", "get_ip"
}

ALLOWED_APP_NAMES = {
    "firefox", "gedit", "terminal", "gnome-terminal",
    "nautilus", "files", "calculator", "gnome-calculator", "vlc",
    "settings", "gnome-control-center",
    "system-monitor", "gnome-system-monitor", "task-manager",
    "libreoffice", "office", "writer", "libreoffice-writer",
    "calc", "libreoffice-calc", "impress", "libreoffice-impress",
    "thunderbird", "mail", "rhythmbox", "music",
    "shotwell", "photos", "evince", "pdf", "totem", "videos",
    "calendar", "gnome-calendar", "disks", "gnome-disks",
    "disk-analyzer", "baobab", "cheese", "camera",
    "eog", "image-viewer", "text-editor", "gnome-text-editor",
    "code", "vscode",
}


# Phrases that are never allowed in a spoken command (checked on the raw sentence).
DANGEROUS_TEXT_PATTERNS = (
    r"\bdelete\s+(everything|all|every|the\s+whole|my\s+whole)\b",
    r"\b(remove|erase|wipe|destroy)\s+(everything|all|every)\b",
    r"\b(delete|remove|erase|wipe)\b.*\b(home|root|system|boot)\b",
    r"\bformat\b", r"\bwipe\b", r"\bfork\s*bomb\b",
    r"\bpasswd\b", r"\bshadow\s+file\b", r"/etc\b", r"\.\./",
    r"\bchmod\b", r"\bssh\b", r"\bmkfs\b", r"\bpermissions?\b", r"\b777\b",
)


class CommandValidator:
    def __init__(self, whitelist_path=None, blacklist_path=None):
        wl_path = whitelist_path or os.path.join(BASE_DIR, "whitelist.json")
        bl_path = blacklist_path or os.path.join(BASE_DIR, "blacklist.json")
        self.whitelist = self._load_json(wl_path)
        self.blacklist = self._load_json(bl_path)
        self.forbidden_shell_chars = re.compile(r'[;&|<>`$()]')

    def _load_json(self, filepath):
        if os.path.exists(filepath):
            with open(filepath, 'r', encoding='utf-8') as f:
                try:
                    return json.load(f)
                except json.JSONDecodeError:
                    return {}
        return {}

    def _get_allowed_intents(self):
        if isinstance(self.whitelist, dict):
            intents_dict = self.whitelist.get("intents", {})
            if isinstance(intents_dict, dict):
                return set(intents_dict.keys()) | ALLOWED_INTENT_ALIASES
        if isinstance(self.whitelist, list):
            return set(self.whitelist) | ALLOWED_INTENT_ALIASES
        return ALLOWED_INTENT_ALIASES

    def _get_blacklisted_items(self):
        if isinstance(self.blacklist, dict):
            cmds = set(self.blacklist.get("commands", []))
            patterns = set(self.blacklist.get("patterns", []))
            return cmds | patterns
        if isinstance(self.blacklist, list):
            return set(self.blacklist)
        return set()

    def _contains_blacklisted(self, value, blacklisted):
        """Match whole words only, so 'su' does not block 'results' and 'dd' does not block 'address'."""
        low = value.lower()
        for item in blacklisted:
            item = str(item).lower().strip()
            if item and re.search(r"(?<![a-z0-9_])" + re.escape(item) + r"(?![a-z0-9_])", low):
                return True
        return False

    def validate_text(self, text):
        """Check the raw sentence BEFORE it is classified.
        Blocks bulk deletes and injection phrases such as 'delete everything in my home folder'."""
        if not isinstance(text, str):
            return {"status": "rejected", "error": "Invalid command format."}
        low = text.lower()
        reason = None
        if self.forbidden_shell_chars.search(text):
            reason = "Security Alert: forbidden shell characters detected in the sentence."
        elif self._contains_blacklisted(low, self._get_blacklisted_items()):
            reason = "Security Alert: a blacklisted command was found in the sentence."
        else:
            for pattern in DANGEROUS_TEXT_PATTERNS:
                if re.search(pattern, low):
                    reason = "Security Alert: this request is dangerous and was blocked."
                    break
        if reason:
            self._log_and_reject({"text": text}, reason)
            return {"status": "rejected", "error": reason}
        return {"status": "approved", "error": None}

    def validate(self, intent_data):
        if not isinstance(intent_data, dict):
            return {"status": "rejected", "error": "Invalid command format."}

        intent = intent_data.get("intent")
        entities = intent_data.get("entities", {})
        if not isinstance(entities, dict):
            entities = {}

        blacklisted = self._get_blacklisted_items()
        if intent in blacklisted:
            error_msg = f"Intent '{intent}' is blacklisted for security reasons."
            self._log_and_reject(intent_data, error_msg)
            return {"status": "rejected", "error": error_msg}

        allowed_intents = self._get_allowed_intents()
        if not intent or intent not in allowed_intents:
            error_msg = f"Intent '{intent}' is not in the allowed whitelist."
            self._log_and_reject(intent_data, error_msg)
            return {"status": "rejected", "error": error_msg}

        for key, value in entities.items():
            if isinstance(value, str):
                if self.forbidden_shell_chars.search(value) or self._contains_blacklisted(
                    value, blacklisted
                ):
                    error_msg = f"Security Alert: Forbidden shell characters detected in entity '{key}'."
                    self._log_and_reject(intent_data, error_msg)
                    return {"status": "rejected", "error": error_msg}

        for path_key in ("path", "file_name", "folder_name", "destination", "src", "dst", "target"):
            target_path = entities.get(path_key, "")
            if isinstance(target_path, str) and target_path.strip():
                raw_p = target_path.strip()
                home_dir = os.path.realpath(os.path.expanduser("~"))
                if raw_p.startswith("~"):
                    expanded_path = os.path.expanduser(raw_p)
                elif os.path.isabs(raw_p):
                    expanded_path = raw_p
                else:
                    expanded_path = os.path.join(home_dir, raw_p)
                abs_path = os.path.realpath(expanded_path)

                if not (abs_path == home_dir or abs_path.startswith(home_dir + os.sep)) or ".." in raw_p:
                    error_msg = f"Security Alert: Path traversal or access outside home detected in '{raw_p}'."
                    self._log_and_reject(intent_data, error_msg)
                    return {"status": "rejected", "error": error_msg}

        if intent in ("open_app", "close_app"):
            app_name = str(entities.get("app_name") or "").strip().lower()
            if app_name and app_name not in ALLOWED_APP_NAMES:
                error_msg = f"Security Alert: Application '{app_name}' is not in allowed_apps."
                self._log_and_reject(intent_data, error_msg)
                return {"status": "rejected", "error": error_msg}

        return {"status": "approved", "error": None}

    def _log_and_reject(self, intent_data, error_msg):
        logging.warning(f"Blocked Intent Data: {intent_data} | Reason: {error_msg}")
