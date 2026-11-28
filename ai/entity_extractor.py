"""Rule-based entity extraction (AI team).

extract_entities(text, intent) -> dict

Keys per intent (these are the keys the executor and the validator already understand):
    open_app / close_app   app_name
    open_folder            folder_name   (default: home)
    create_folder          folder_name
    create_file / open_file / delete_file   file_name
    copy_file / move_file  file_name, destination
    list_files             folder_name   (optional)
    adjust_volume          action (mute / unmute) or value (0-100)
A required entity that was not found is simply left out; the parser then reports a clear error.
"""
import re

APP_ALIASES = {
    "firefox": ["firefox", "fire fox", "fire folks", "firefax", "web browser", "browser"],
    "gedit": ["gedit", "g edit", "text editor", "editor", "notepad"],
    "terminal": ["gnome terminal", "gnome-terminal", "terminal", "command line", "console"],
    "nautilus": ["nautilus", "file manager", "files app", "file explorer"],
    "calculator": ["gnome calculator", "gnome-calculator", "calculator", "calc"],
    "vlc": ["vlc", "video player", "media player"],
}

KNOWN_FOLDERS = {
    "documents": "documents", "docs": "documents", "document": "documents",
    "downloads": "downloads", "download": "downloads",
    "desktop": "desktop",
    "pictures": "pictures", "photos": "pictures", "images": "pictures",
    "music": "music", "videos": "videos", "video": "videos",
    "home": "home",
}

STOP_WORDS = {
    "a", "an", "the", "my", "new", "named", "called", "name", "file", "folder", "directory",
    "to", "in", "into", "from", "on", "of", "it", "this", "that", "please", "now", "app",
    "application", "program", "window", "screen", "everything", "all", "up", "down",
}

NUMBER_WORDS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90, "hundred": 100,
}

_EXT = r"(?:txt|md|py|sh|csv|json|pdf|doc|docx|odt|png|jpg|log|yaml|yml|html|c|cpp|java)"
_FILE_RE = re.compile(r"\b([a-z0-9_-]+(?:\.[a-z0-9_-]+)*\." + _EXT + r")\b")
_NAME = r"([a-z0-9_.-]+)"


def normalize(text: str) -> str:
    """Lowercase, remove punctuation (keep . _ - %), turn 'notes dot txt' into 'notes.txt'."""
    text = (text or "").lower().replace("'", "")
    text = re.sub(r"[^a-z0-9\s._%-]", " ", text)
    text = re.sub(r"\b([a-z0-9_-]+)\s+dot\s+(" + _EXT + r")\b", r"\1.\2", text)
    text = re.sub(r"(?<![a-z0-9])[.\-_]+|[.\-_]+(?![a-z0-9])", " ", text)  # stray punctuation at word edges
    text = re.sub(r"\b([a-z0-9_-]+)\s+\.\s*(" + _EXT + r")\b", r"\1.\2", text)
    return re.sub(r"\s+", " ", text).strip()


def _words_to_numbers(text: str) -> str:
    """'fifty' -> '50', 'twenty five' -> '25'."""
    tokens, out, i = text.split(), [], 0
    while i < len(tokens):
        t = tokens[i]
        if t in NUMBER_WORDS:
            value = NUMBER_WORDS[t]
            if value >= 20 and value < 100 and i + 1 < len(tokens) and tokens[i + 1] in NUMBER_WORDS and NUMBER_WORDS[tokens[i + 1]] < 10:
                value += NUMBER_WORDS[tokens[i + 1]]
                i += 1
            out.append(str(value))
        else:
            out.append(t)
        i += 1
    return " ".join(out)


def extract_app(text: str):
    """Return the canonical app name, or the spoken word after open/close/launch/start (so the
    validator can reject apps that are not allowed, e.g. 'chrome')."""
    t = normalize(text)
    for canonical, aliases in APP_ALIASES.items():
        for alias in sorted(aliases, key=len, reverse=True):
            if re.search(r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])", t):
                return canonical
    m = re.search(r"\b(?:open|close|launch|start|run|quit|exit|kill|stop)\s+(?:the\s+|my\s+|up\s+)?" + _NAME, t)
    if m and m.group(1) not in STOP_WORDS:
        return m.group(1)
    return None


def _clean_folder(word):
    if not word or word in STOP_WORDS:
        return None
    return KNOWN_FOLDERS.get(word, word)


def extract_folder(text: str):
    t = normalize(text)
    for pattern in (
        r"\b(?:folder|directory|dir)\s+(?:named\s+|called\s+)?" + _NAME,
        r"(?:the\s+)?" + _NAME + r"\s+(?:folder|directory)\b",
        r"\b(?:named|called)\s+" + _NAME,
    ):
        for m in re.finditer(pattern, t):
            name = _clean_folder(m.group(1))
            if name:
                return name
    # "open downloads", "go to music", "list files in documents"
    for m in re.finditer(r"\b(?:open|go to|show|list|in|inside|access|browse)\s+(?:the\s+|my\s+)?" + _NAME, t):
        if m.group(1) in KNOWN_FOLDERS:
            return KNOWN_FOLDERS[m.group(1)]
    for word in t.split():
        if word in KNOWN_FOLDERS:
            return KNOWN_FOLDERS[word]
    return None


def extract_file(text: str):
    t = normalize(text)
    m = _FILE_RE.search(t)
    if m:
        return m.group(1)
    m = re.search(r"\bfile\s+(?:named\s+|called\s+)?" + _NAME, t)
    if m and m.group(1) not in STOP_WORDS:
        return m.group(1)
    m = re.search(r"\b(?:named|called)\s+" + _NAME, t)
    if m and m.group(1) not in STOP_WORDS:
        return m.group(1)
    m = re.search(r"\b(?:delete|remove|erase|open|create|make|copy|move|duplicate|rename)\s+(?:the\s+|a\s+|my\s+)?" + _NAME, t)
    if m and m.group(1) not in STOP_WORDS and m.group(1) not in KNOWN_FOLDERS:
        return m.group(1)
    return None


def extract_destination(text: str):
    t = normalize(text)
    m = re.search(r"\b(?:to|into|in)\s+(?:the\s+|my\s+)?" + _NAME + r"(?:\s+(?:folder|directory))?\s*$", t)
    if m:
        return _clean_folder(m.group(1))
    return None


def extract_volume(text: str):
    t = _words_to_numbers(normalize(text))
    m = re.search(r"\b(\d{1,3})\s*(?:%|percent)?", t)
    if m and int(m.group(1)) <= 100:
        return int(m.group(1))
    return None  # no number, or a number above 100 (not a valid volume level)


def extract_entities(text: str, intent: str) -> dict:
    t = normalize(text)
    if intent in ("open_app", "close_app"):
        app = extract_app(text)
        return {"app_name": app} if app else {}
    if intent == "open_folder":
        return {"folder_name": extract_folder(text) or "home"}
    if intent == "create_folder":
        name = extract_folder(text)
        return {"folder_name": name} if name else {}
    if intent in ("create_file", "open_file", "delete_file"):
        name = extract_file(text)
        return {"file_name": name} if name else {}
    if intent in ("copy_file", "move_file"):
        entities = {}
        src = extract_file(text)
        dst = extract_destination(text)
        if src:
            entities["file_name"] = src
        if dst:
            entities["destination"] = dst
        return entities
    if intent == "list_files":
        name = extract_folder(text)
        return {"folder_name": name} if name else {}
    if intent == "adjust_volume":
        if re.search(r"\bunmute\b", t):
            return {"action": "unmute"}
        if re.search(r"\bmute\b|\bsilence\b|\bquiet\b", t):
            return {"action": "mute"}
        value = extract_volume(text)
        return {"value": value} if value is not None else {}
    return {}
