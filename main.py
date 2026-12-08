"""Main integration pipeline - Voice-Controlled Linux System (Linux Helwan).

    python main.py                          open the GUI (Start button = push-to-talk)
    python main.py --text "open firefox"    run one typed command in the terminal
    python main.py --voice                  terminal loop: say the wake word, then your command
    python main.py --voice --push-to-talk   terminal loop: press Enter, then speak

Pipeline:  speech -> AI parser -> security (sentence check, then intent check) -> executor -> result
"""
import argparse
import collections
import difflib
import glob
import importlib.util
import json
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
import tempfile
import threading
import time
from typing import Callable, Iterable

from ai.parser import parse_voice_command
from execution.egyptian_nlp import (
    detect_arabic_security_threat,
    has_arabic,
    resolve_egyptian_command,
    split_arabic_chain,
)
from execution.executor import execute
from os_security.validator import CommandValidator

_validator = CommandValidator()

# ------------------------------------------------------------------ Natural Speech Engine
# Runs strictly AFTER security text validation passes. Never bypasses validator.validate().

_FILLER_PREFIX_RE = re.compile(
    r"^(?:(?:hey|hi|hello|yo|ok|okay|assistant|linux|liny|lenny|linny|buddy|bro|please|um|uh)\s+)*"
    r"(?:(?:can you|could you|would you|will you|do you mind|please|"
    r"i want to|i wanna|i need to|i would like to|id like to|"
    r"let me|help me|give me|go ahead and|just|try to)\s+)+",
    re.IGNORECASE,
)
_FILLER_SUFFIX_RE = re.compile(
    r"\s+(?:please|for me|right now|now|thanks|thank you|buddy|bro)$",
    re.IGNORECASE,
)

_BLOCKED_APP_GUARD_RE = re.compile(r"\b(?:chrome|google\s+chrome|spotify|bash)\b", re.IGNORECASE)

_SPOKEN_WORD_NUMBERS: dict[str, str] = {
    "zero": "0", "ten": "10", "fifteen": "15", "twenty": "20", "twenty five": "25",
    "thirty": "30", "forty": "40", "fifty": "50", "sixty": "60",
    "seventy": "70", "seventy five": "75", "eighty": "80", "ninety": "90", "hundred": "100",
}

_WHISPER_FIXUPS: tuple[tuple[str, str], ...] = (
    (r"\bfire\s+fox\b", "firefox"),
    (r"\bg\s+edit\b", "gedit"),
    (r"\bv\s*l\s*c\b", "vlc"),
    (r"\blibre\s+office\b", "libreoffice"),
    (r"\bthunder\s+bird\b", "thunderbird"),
    (r"\brhythm\s+box\b", "rhythmbox"),
    (r"\bshot\s+well\b", "shotwell"),
    (r"\bvs\s+code\b", "vscode"),
    (r"\bvisual\s+studio\s+code\b", "vscode"),
    (r"\byou\s+tube\b", "youtube"),
    (r"\bgit\s+hub\b", "github"),
    (r"\bchat\s+g\s*p\s*t\b", "chatgpt"),
    (r"\bstack\s+overflow\b", "stackoverflow"),
    (r"\bwhats\s+app\b", "whatsapp"),
)

_KNOWN_WEBSITES: dict[str, str] = {
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "github": "https://github.com",
    "chatgpt": "https://chatgpt.com",
    "wikipedia": "https://www.wikipedia.org",
    "gmail": "https://mail.google.com",
    "facebook": "https://www.facebook.com",
    "whatsapp": "https://web.whatsapp.com",
    "linkedin": "https://www.linkedin.com",
    "stackoverflow": "https://stackoverflow.com",
    "reddit": "https://www.reddit.com",
    "helwan": "https://www.helwan.edu.eg",
}

_EXPANDED_APP_SYNONYMS: tuple[tuple[str, str], ...] = (
    (r"\b(?:system\s*settings|control\s*panel|wifi\s*settings|ubuntu\s*settings|settings)\b", "settings"),
    (r"\b(?:system\s*monitor|task\s*manager|process\s*monitor|running\s*processes|cpu\s*monitor|activity\s*monitor)\b", "system-monitor"),
    (r"\b(?:libreoffice\s*writer|word\s*processor|document\s*editor|writer)\b", "writer"),
    (r"\b(?:libreoffice\s*calc|spreadsheet|spreadsheets|excel)\b", "calc"),
    (r"\b(?:libreoffice\s*impress|powerpoint|presentations?|slides)\b", "impress"),
    (r"\b(?:libreoffice|office\s*suite|office)\b", "libreoffice"),
    (r"\b(?:thunderbird|email\s*(?:app|client)?|mail\s*(?:app|client)?)\b", "thunderbird"),
    (r"\b(?:rhythmbox|music\s*(?:player|app)|play\s*music)\b", "rhythmbox"),
    (r"\b(?:shotwell|photo\s*gallery|photos\s*app|photos)\b", "shotwell"),
    (r"\b(?:evince|pdf\s*(?:viewer|reader))\b", "evince"),
    (r"\b(?:totem|videos\s*app)\b", "totem"),
    (r"\b(?:gnome\s*calendar|calendar)\b", "calendar"),
    (r"\b(?:disk\s*analyzer|storage\s*analyzer|baobab)\b", "disk-analyzer"),
    (r"\b(?:disk\s*utility|gnome\s*disks|disks)\b", "disks"),
    (r"\b(?:cheese|webcam|camera)\b", "cheese"),
    (r"\b(?:image\s*viewer|eog)\b", "eog"),
    (r"\b(?:gnome\s*text\s*editor|text\s*editor)\b", "text-editor"),
    (r"\b(?:vscode|vs\s*code|code\s*editor)\b", "vscode"),
)

# Order matters: more specific close/action intents first, then natural app/system phrases.
_CONVERSATIONAL_RULES: tuple[tuple[str, str], ...] = (
    # Close whitelisted core apps naturally
    (r"\b(?:close|quit|exit|stop|kill|shut\s*(?:off|down)|turn\s*off)\b.*\b(?:firefox|browser|web|internet)\b", "close firefox"),
    (r"\b(?:close|quit|exit|stop|kill|shut\s*(?:off|down)|turn\s*off)\b.*\b(?:vlc|video|movie|media\s*player)\b", "close vlc"),
    (r"\b(?:close|quit|exit|stop|kill|shut\s*(?:off|down)|turn\s*off)\b.*\b(?:calculator|math)\b", "close calculator"),
    (r"\b(?:close|quit|exit|stop|kill|shut\s*(?:off|down)|turn\s*off)\b.*\b(?:gedit|notepad|notes)\b", "close gedit"),
    (r"\b(?:close|quit|exit|stop|kill|shut\s*(?:off|down)|turn\s*off)\b.*\b(?:terminal|console|shell|command\s*line|cmd)\b", "close terminal"),
    (r"\b(?:close|quit|exit|stop|kill|shut\s*(?:off|down)|turn\s*off)\b.*\b(?:nautilus|file\s*manager|file\s*explorer|files\s*app)\b", "close nautilus"),
    # Open core whitelisted apps using natural everyday speech (never matches chrome!)
    (r"\b(?:browse\s+(?:the\s+)?(?:web|internet|net)|surf\s+the\s+web|go\s+online|open\s+(?:the\s+web|the\s+internet|a\s+website)|need\s+(?:a\s+)?browser|launch\s+(?:the\s+)?browser|bring\s+up\s+(?:the\s+)?(?:firefox|browser))\b", "open firefox"),
    (r"\b(?:do\s+some\s+math|calculate\s+something|need\s+to\s+calculate|math\s+tool|bring\s+up\s+(?:the\s+)?calc|open\s+math)\b", "open calculator"),
    (r"\b(?:write\s+(?:some\s+)?notes?|take\s+(?:some\s+)?notes?|jot\s+something\s+down|want\s+to\s+write|something\s+to\s+write|need\s+(?:a\s+)?(?:notepad|editor))\b", "open gedit"),
    (r"\b(?:command\s*prompt|open\s+(?:a\s+)?shell|need\s+(?:a\s+)?(?:shell|terminal|console|cli)|give\s+me\s+(?:a\s+)?(?:shell|terminal)|bring\s+up\s+(?:the\s+)?terminal)\b", "open terminal"),
    (r"\b(?:show\s+(?:me\s+)?my\s+folders|browse\s+my\s+files|explore\s+(?:my\s+)?files|open\s+my\s+files|open\s+file\s+explorer|open\s+files)\b", "open nautilus"),
    (r"\b(?:watch\s+(?:a\s+)?(?:movie|video)|play\s+(?:a\s+)?(?:movie|video)|need\s+(?:a\s+)?(?:video|media)\s+player|open\s+media)\b", "open vlc"),
    # System information naturally
    (r"\b(?:how\s+full\s+is\s+(?:my\s+)?(?:disk|drive|hard\s*drive|storage)|how\s+much\s+(?:disk|storage|space)|check\s+(?:my\s+)?(?:hard\s*drive|storage)|storage\s+(?:left|status|space)|disk\s+full)\b", "check disk space"),
    (r"\b(?:how\s+much\s+(?:ram|memory)|is\s+(?:my\s+)?(?:ram|memory)\s+full|check\s+(?:my\s+)?ram|ram\s+(?:status|usage)|memory\s+status)\b", "check memory usage"),
    (r"\b(?:what(?:'s|\s+is)\s+the\s+clock|current\s+hour|tell\s+me\s+the\s+date|what\s+date\s+is\s+it|check\s+the\s+time|what\s+day\s+is\s+it)\b", "what time is it"),
    (r"\b(?:which\s+(?:folder|directory)\s+am\s+i\s+in|what(?:'s|\s+is)\s+my\s+(?:current\s+)?(?:path|directory|location)|working\s+directory)\b", "where am i"),
    (r"\b(?:capture\s+(?:my\s+|the\s+)?screen|snap\s+(?:my\s+|the\s+)?screen|print\s+screen|save\s+screen)\b", "take a screenshot"),
    # Volume naturally
    (r"\b(?:louder|turn\s+it\s+up|raise\s+(?:the\s+)?(?:sound|audio|volume)|boost\s+(?:the\s+)?(?:sound|volume)|crank\s+it\s+up|make\s+it\s+louder)\b", "volume up"),
    (r"\b(?:quieter|softer|too\s+loud|turn\s+it\s+down|lower\s+(?:the\s+)?(?:sound|audio|volume)|reduce\s+(?:the\s+)?(?:sound|volume)|make\s+it\s+quieter)\b", "volume down"),
    (r"\b(?:silence\s+(?:the\s+)?(?:sound|audio|computer|pc)|turn\s+off\s+(?:the\s+)?(?:sound|audio)|no\s+sound|shut\s+up\s+audio|mute\s+everything)\b", "mute the volume"),
    (r"\b(?:bring\s+(?:the\s+)?sound\s+back|turn\s+(?:the\s+)?sound\s+back\s+on|enable\s+(?:the\s+)?(?:sound|audio)|restore\s+(?:the\s+)?(?:sound|volume)|unmute\s+everything)\b", "unmute the volume"),
    # Power & Session naturally (still triggers high-risk confirmation!)
    (r"\b(?:turn\s+off\s+(?:the\s+|my\s+)?(?:laptop|computer|pc|machine)|power\s+down(?:\s+my\s+(?:laptop|pc))?|power\s+off(?:\s+my\s+(?:laptop|pc|computer))?)\b", "shut down the computer"),
    (r"\b(?:reboot\s+(?:my\s+|the\s+)?(?:laptop|pc|computer|machine)|restart\s+(?:my\s+|the\s+)?(?:laptop|pc|machine|computer))\b", "restart the computer"),
    (r"\b(?:secure\s+(?:my\s+|the\s+)?screen|lock\s+(?:my\s+|the\s+)?(?:laptop|pc|computer))\b", "lock the screen"),
)


def normalize_spoken_text(raw_text: str) -> str:
    """Fix common offline Whisper spacing & spoken-extension artifacts ('notes dot txt' -> 'notes.txt')."""
    text = " ".join((raw_text or "").strip().split())
    if not text:
        return ""
    for pat, repl in _WHISPER_FIXUPS:
        text = re.sub(pat, repl, text, flags=re.IGNORECASE)
    text = re.sub(
        r"\b([a-zA-Z0-9_-]+)\s+dot\s+(txt|text|md|py|log|csv|json|html)\b",
        lambda m: f"{m.group(1)}.{'txt' if m.group(2).lower() == 'text' else m.group(2).lower()}",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(
        r"\b([a-zA-Z0-9-]+)\s+dot\s+(com|org|net|edu|io|gov|eg)\b",
        lambda m: f"{m.group(1).lower()}.{m.group(2).lower()}",
        text,
        flags=re.IGNORECASE,
    )
    if re.search(r"\b(?:volume|sound|audio|percent)\b", text, re.IGNORECASE):
        for word, digits in _SPOKEN_WORD_NUMBERS.items():
            text = re.sub(rf"\b{re.escape(word)}\b", digits, text, flags=re.IGNORECASE)
    text = _predict_english_tokens(text)
    return text


_EN_PREDICTIVE_VOCAB: tuple[str, ...] = (
    # Verbs
    "open", "close", "launch", "start", "search", "google", "create", "make",
    "delete", "remove", "read", "write", "append", "copy", "move", "list",
    "check", "show", "mute", "unmute", "lock", "shutdown", "reboot", "restart",
    # Apps, Sites & OS Nouns
    "firefox", "browser", "terminal", "calculator", "gedit", "notepad", "nautilus",
    "settings", "calendar", "libreoffice", "thunderbird", "rhythmbox", "shotwell",
    "youtube", "github", "wikipedia", "chatgpt", "whatsapp", "facebook",
    "volume", "sound", "memory", "disk", "storage", "screenshot", "uptime",
    "time", "folder", "directory", "file", "files", "documents", "downloads",
    "desktop", "pictures", "music", "videos", "screen", "louder", "quieter",
)

_EN_NO_FUZZY_WORDS: frozenset[str] = frozenset({
    "chrome", "spotify", "bash", "sudo", "chmod", "curl", "wget", "everything",
    "weather", "today", "tomorrow", "hello", "world", "please", "thank", "thanks",
    "what", "where", "when", "that", "this", "with", "from", "have", "want", "need",
    "some", "more", "very", "good", "nice", "fine", "okay", "about", "there", "here",
    "notes", "note", "demo", "test", "report", "project", "youssef", "linux", "helwan",
    "percent", "space", "usage", "address", "system", "monitor", "computer", "laptop",
    "browse", "internet", "writer", "calc", "impress", "disks", "cheese", "evince",
    "totem", "drive", "hard", "full", "watch", "movie", "shell", "math", "quiet",
    "loud", "back", "turn", "bring", "give", "right", "tell", "clock", "says",
})

_EN_PAYLOAD_STOP_MARKERS: frozenset[str] = frozenset({
    "for", "about", "write", "saying", "containing", "named", "called", "name",
})


def _predict_english_tokens(text: str) -> str:
    """
    Predictively repair close-letter English command tokens (e.g. 'serch' -> 'search',
    'opan' -> 'open', 'cloce' -> 'close', 'firefoks' -> 'firefox', 'screnshot' -> 'screenshot',
    'memry' -> 'memory', 'volum' -> 'volume') without ever touching user payloads, filenames,
    or blocked security keywords.
    """
    if not text or has_arabic(text):
        return text
    tokens = text.split()
    out: list[str] = []
    in_payload = False
    for tok in tokens:
        low_tok = tok.lower().strip(".,!?;:\"'")
        if in_payload:
            out.append(tok)
            continue
        if low_tok in _EN_PAYLOAD_STOP_MARKERS:
            in_payload = True
            out.append(tok)
            continue
        # Never touch filenames with extensions, paths, URLs, digits, or protected words
        if (
            "." in tok
            or "/" in tok
            or "\\" in tok
            or any(ch.isdigit() for ch in tok)
            or not low_tok.isalpha()
            or len(low_tok) < 4
            or low_tok in _EN_NO_FUZZY_WORDS
            or low_tok in _EN_PREDICTIVE_VOCAB
        ):
            out.append(tok)
            continue
        # Stricter cutoff for short 4-letter tokens so normal English words aren't over-corrected
        cutoff = 0.78 if len(low_tok) >= 5 else 0.75
        m = difflib.get_close_matches(low_tok, _EN_PREDICTIVE_VOCAB, n=1, cutoff=cutoff)
        if m and m[0][0] == low_tok[0]:
            out.append(m[0])
        elif m and len(low_tok) >= 6 and difflib.SequenceMatcher(None, low_tok, m[0]).ratio() >= 0.80:
            out.append(m[0])
        else:
            out.append(tok)
    return " ".join(out)


def _ensure_filename(raw_name: str) -> str:
    clean = raw_name.strip().strip("\"'.,!?")
    clean = re.sub(r"\s+", "_", clean)
    if clean and "." not in Path(clean).name:
        clean = f"{clean}.txt"
    return clean


def _make_parsed(
    raw_text: str,
    intent: str,
    entities: dict,
    confidence: float = 0.95,
    needs_confirmation: bool = False,
) -> dict:
    return {
        "text": raw_text,
        "intent": intent,
        "confidence": confidence,
        "entities": entities,
        "status": "pending",
        "error_message": None,
        "needs_confirmation": needs_confirmation,
    }


def resolve_structured_command(raw_text: str) -> dict | None:
    """
    Resolve rich conversational commands (create+write file, read file, Firefox URL/search,
    expanded Ubuntu apps, IP/uptime, numeric volume) into a structured command dict.
    Still passes through CommandValidator.validate() afterwards!
    """
    clean = normalize_spoken_text(raw_text)
    if not clean:
        return None
    low = clean.lower()

    if _BLOCKED_APP_GUARD_RE.search(low):
        return None

    # 1a. Create file INSIDE a specific folder ("create file demo in cat folder" + optional "and write ...")
    m_in = re.search(
        r"\b(?:create|make|new)\s+(?:a\s+)?(?:new\s+)?(?:text\s+)?(?:file|note)\s+"
        r"(?:(?:named|called|name)\s+)?(.+?)\s+(?:in|inside|into)\s+"
        r"(?:the\s+|my\s+)?(?:(?:folder|directory)\s+(?:(?:named|called|name)\s+)?)?([a-zA-Z0-9_ .-]+?)"
        r"(?:\s+(?:folder|directory))?"
        r"(?:\s+(?:and\s+)?(?:write|put|add|say|saying|with\s+(?:content|text)|containing)\s+(.+))?$",
        clean,
        re.IGNORECASE,
    )
    if m_in:
        raw_fn = m_in.group(1).strip()
        raw_dir = m_in.group(2).strip().strip("\"'.,!?")
        raw_body = (m_in.group(3) or "").strip().strip("\"'")
        # Guard against matching "... and write X in Y" (handled by rule 1 below)
        if raw_fn and raw_dir and not re.search(r"\b(?:and\s+)?(?:write|put|add|say|saying)\b", raw_fn, re.IGNORECASE):
            _std_dirs = {
                "documents": "Documents", "downloads": "Downloads", "desktop": "Desktop",
                "pictures": "Pictures", "music": "Music", "videos": "Videos", "home": "",
            }
            dir_low = raw_dir.lower()
            dir_clean = _std_dirs[dir_low] if dir_low in _std_dirs else re.sub(r"\s+", "_", raw_dir)
            fname = _ensure_filename(raw_fn)
            rel_path = f"{dir_clean}/{fname}" if dir_clean else fname
            ents_in: dict = {"file_name": rel_path}
            if raw_body:
                ents_in["content"] = raw_body
            return _make_parsed(raw_text, "create_file", ents_in, 0.96)

    # 1. Create file AND write content inside it (supports multi-word filenames too!)
    m = re.search(
        r"\b(?:create|make|new)\s+(?:a\s+)?(?:text\s+)?(?:file|note)\s+"
        r"(?:(?:named|called|name)\s+)?(.+?)\s+"
        r"(?:and\s+)?(?:write|put|add|say|saying|with\s+(?:content|text)|containing)\s+(.+)$",
        clean,
        re.IGNORECASE,
    )
    if m:
        fname = _ensure_filename(m.group(1))
        content = m.group(2).strip().strip("\"'")
        if fname and content:
            return _make_parsed(raw_text, "create_file", {"file_name": fname, "content": content}, 0.96)

    # 1b. Create empty file or folder with named/called/name (fixes "create folder name cat" -> cat, never "create"!)
    m_cf = re.search(
        r"\b(?:create|make)\s+(?:a\s+)?(?:new\s+)?(?:text\s+)?(?:file|note)\s+(?:named|called|name)\s+(.+)$",
        clean,
        re.IGNORECASE,
    )
    if m_cf:
        fname = _ensure_filename(m_cf.group(1))
        if fname:
            return _make_parsed(raw_text, "create_file", {"file_name": fname}, 0.95)

    m_cd = re.search(
        r"\b(?:create|make)\s+(?:a\s+)?(?:new\s+)?(?:folder|directory)\s+(?:named|called|name)\s+(.+)$",
        clean,
        re.IGNORECASE,
    )
    if m_cd:
        folder = re.sub(r"\s+", "_", m_cd.group(1).strip().strip("\"'.,!?"))
        if folder:
            return _make_parsed(raw_text, "create_folder", {"folder_name": folder}, 0.95)

    # e.g. "write hello world in notes.txt" / "append new line to demo.txt"
    m = re.search(
        r"\b(write|put|save|add|append)\s+(.+?)\s+(?:in|into|inside|to)\s+"
        r"(?:(?:a\s+|the\s+)?file\s+(?:(?:named|called)\s+)?)?([a-zA-Z0-9_./~-]+\.[a-zA-Z0-9]+|[a-zA-Z0-9_-]+)$",
        clean,
        re.IGNORECASE,
    )
    if m:
        verb = m.group(1).lower()
        content = m.group(2).strip().strip("\"'")
        raw_target = m.group(3).strip()
        if raw_target.lower() not in ("firefox", "browser", "google", "youtube", "terminal", "gedit"):
            fname = _ensure_filename(raw_target)
            ents: dict = {"file_name": fname, "content": content}
            if verb in ("add", "append"):
                ents["append"] = True
            return _make_parsed(raw_text, "create_file", ents, 0.95)

    # 2. Read / preview a text file inside home
    m = re.search(
        r"\b(?:read|display|show(?:\s+me)?\s+(?:what(?:'s|\s+is)\s+)?(?:inside|in|content(?:s)?\s+of)|"
        r"what(?:'s|\s+is)\s+(?:inside|in))\s+(?:the\s+)?(?:file\s+)?([a-zA-Z0-9_./~-]+)$",
        clean,
        re.IGNORECASE,
    )
    if m:
        target = m.group(1).strip().strip("\"'.,!?")
        if target.lower() not in ("home", "documents", "downloads", "desktop", "pictures", "music", "videos", "folder"):
            return _make_parsed(raw_text, "read_file", {"file_name": target}, 0.94)

    # 3. Firefox voice search: "search youtube for linux" / "search google for OS" / "open firefox and search for ..."
    m = re.search(
        r"(?:\b(?:open|launch|in|on)\s+firefox\s+(?:and\s+)?)?"
        r"\b(?:search|look\s+up|find|google)\s+"
        r"(?:(?:(?:on|in)\s+)?(youtube|google|wikipedia|github)\s+)?(?:for\s+)?(.+?)"
        r"(?:\s+(?:on|in)\s+(youtube|google|wikipedia|github|firefox))?$",
        clean,
        re.IGNORECASE,
    )
    if m and not re.search(r"\b(?:file|folder|directory)\b", low):
        site = (m.group(1) or m.group(3) or "google").lower()
        if site == "firefox":
            site = "google"
        query = m.group(2).strip().strip("\"'.,!?")
        is_web_cue = bool(
            re.search(r"\b(?:search|google|look\s+up|youtube|wikipedia|github|firefox)\b", low)
        )
        if is_web_cue and query and len(query) >= 2:
            return _make_parsed(
                raw_text,
                "open_app",
                {"app_name": "firefox", "query": query, "site": site},
                0.96,
            )

    # 4. Firefox direct website open: "open youtube" / "open github in firefox" / "go to python.org"
    if re.search(r"\b(?:open|launch|go\s+to|visit|browse|show)\b", low):
        for site_key, site_url in _KNOWN_WEBSITES.items():
            if re.search(rf"\b{re.escape(site_key)}\b", low):
                return _make_parsed(
                    raw_text,
                    "open_app",
                    {"app_name": "firefox", "url": site_url},
                    0.96,
                )
        m_dom = re.search(
            r"\b(?:open|go\s+to|visit|browse)\s+(?:firefox\s+(?:and\s+)?(?:go\s+to\s+)?)?"
            r"((?:https?://)?[a-z0-9-]+(?:\.[a-z0-9-]+)+)\b",
            low,
        )
        if m_dom:
            dom = m_dom.group(1)
            if not re.search(r"\.(?:txt|md|py|log|csv|json|pdf|png|jpg|mp4|mp3|zip|sh)$", dom):
                return _make_parsed(
                    raw_text,
                    "open_app",
                    {"app_name": "firefox", "url": dom},
                    0.95,
                )

    # 5a. Bare "open folder" / "oven folder" (no specific folder name) -> open home folder cleanly, never create_folder!
    if re.fullmatch(r"(?:open|launch|show)\s+(?:a\s+|the\s+|my\s+)?(?:folder|folders|directory)", low):
        return _make_parsed(raw_text, "open_folder", {"folder_name": "home"}, 0.94)

    # 5b. Smart existing-file open ("open voice note" / "open demo" -> open_file if ~/<name>.txt exists!)
    m_open_any = re.fullmatch(r"(?:open|show)\s+(?:the\s+|my\s+)?([a-z0-9_ .-]{2,40})", low)
    if m_open_any:
        raw_t = m_open_any.group(1).strip()
        from execution.executor import ALLOWED_APPS as _ALLOWED_APP_KEYS

        if (
            raw_t not in ("documents", "downloads", "desktop", "pictures", "music", "videos", "home", "folder", "files")
            and raw_t not in _KNOWN_WEBSITES
            and raw_t not in _ALLOWED_APP_KEYS
        ):
            slug = re.sub(r"\s+", "_", raw_t)
            candidates = [raw_t, f"{raw_t}.txt", slug, f"{slug}.txt"]
            if slug in ("voice_note", "voice_notes"):
                candidates.insert(0, "voice_notes.txt")
            home_dir = Path.home()
            for cand in candidates:
                if "/" not in cand and "\\" not in cand and ".." not in cand:
                    if (home_dir / cand).is_file():
                        return _make_parsed(raw_text, "open_file", {"file_name": cand}, 0.94)

    # 5. Expanded Ubuntu Desktop apps (open or close, never hijacking folder commands)
    if not re.search(r"\b(?:folder|directory|file)\b", low):
        is_close = bool(re.search(r"\b(?:close|quit|exit|stop|kill|shut\s*(?:off|down)|turn\s*off)\b", low))
        is_open = bool(re.search(r"\b(?:open|launch|start|run|show|bring\s+up|need|want|visit|go\s+to)\b", low))
        if is_close or is_open:
            for pat, app_key in _EXPANDED_APP_SYNONYMS:
                if re.search(pat, low):
                    intent = "close_app" if is_close else "open_app"
                    return _make_parsed(raw_text, intent, {"app_name": app_key}, 0.95)
            # Fuzzy Whisper spelling repair on apps & websites ("open firefoks", "open yutube")
            _ignore_toks = {
                "open", "close", "launch", "start", "show", "visit", "bring", "need", "want",
                "documents", "downloads", "desktop", "pictures", "music", "videos", "home",
                "please", "file", "folder", "files", "weather", "today", "screen", "volume",
            }
            for tok in re.findall(r"[a-z0-9]+", low):
                if len(tok) < 5 or tok in _ignore_toks:
                    continue
                m_fuz = difflib.get_close_matches(tok, _FUZZY_EN_TARGETS.keys(), n=1, cutoff=0.76)
                if m_fuz:
                    t_intent, t_ents = _FUZZY_EN_TARGETS[m_fuz[0]]
                    final_intent = "close_app" if (is_close and t_intent == "open_app" and "url" not in t_ents) else t_intent
                    return _make_parsed(raw_text, final_intent, dict(t_ents), 0.90)

    # 6. Extra real OS diagnostics already whitelisted in validator.py
    if re.search(r"\b(?:ip\s*address|my\s+ip|check\s+ip|show\s+ip|network\s+ip|local\s+ip)\b", low):
        return _make_parsed(raw_text, "get_ip", {}, 0.96)
    if re.search(r"\b(?:uptime|how\s+long\s+(?:has\s+)?(?:the\s+|my\s+)?(?:computer|pc|laptop|system)\s+been\s+(?:on|running|up))\b", low):
        return _make_parsed(raw_text, "system_uptime", {}, 0.96)

    # 7. Numeric volume setting naturally ("make sound 70", "volume 45 percent")
    m_vol = re.search(r"\b(?:volume|sound|audio)\b.*?(\d{1,3})\s*(?:%|percent)?\b", low)
    if m_vol:
        lvl = int(m_vol.group(1))
        if 0 <= lvl <= 100:
            return _make_parsed(raw_text, "adjust_volume", {"value": lvl}, 0.95)

    return None


_FUZZY_EN_TARGETS: dict[str, tuple[str, dict]] = {
    "firefox": ("open_app", {"app_name": "firefox"}),
    "browser": ("open_app", {"app_name": "firefox"}),
    "terminal": ("open_app", {"app_name": "terminal"}),
    "calculator": ("open_app", {"app_name": "calculator"}),
    "gedit": ("open_app", {"app_name": "gedit"}),
    "notepad": ("open_app", {"app_name": "gedit"}),
    "nautilus": ("open_app", {"app_name": "nautilus"}),
    "settings": ("open_app", {"app_name": "settings"}),
    "thunderbird": ("open_app", {"app_name": "thunderbird"}),
    "rhythmbox": ("open_app", {"app_name": "rhythmbox"}),
    "shotwell": ("open_app", {"app_name": "shotwell"}),
    "libreoffice": ("open_app", {"app_name": "libreoffice"}),
    "calendar": ("open_app", {"app_name": "calendar"}),
    "youtube": ("open_app", {"app_name": "firefox", "url": "https://www.youtube.com"}),
    "google": ("open_app", {"app_name": "firefox", "url": "https://www.google.com"}),
    "github": ("open_app", {"app_name": "firefox", "url": "https://github.com"}),
    "wikipedia": ("open_app", {"app_name": "firefox", "url": "https://www.wikipedia.org"}),
    "chatgpt": ("open_app", {"app_name": "firefox", "url": "https://chatgpt.com"}),
    "whatsapp": ("open_app", {"app_name": "firefox", "url": "https://web.whatsapp.com"}),
    "facebook": ("open_app", {"app_name": "firefox", "url": "https://www.facebook.com"}),
}

_EN_SEMANTIC_INTENTS: tuple[tuple[str, dict, tuple[str, ...]], ...] = (
    ("volume_up", {}, (
        "i can barely hear anything", "too quiet make it louder", "boost the audio up",
        "cant hear anything turn up sound", "increase sound volume",
    )),
    ("volume_down", {}, (
        "it is way too loud in here", "too noisy turn it down", "lower the sound please",
        "reduce audio level", "my ears hurt lower volume",
    )),
    ("adjust_volume", {"action": "mute"}, (
        "silence everything", "no sound at all", "mute all audio", "quiet please mute",
    )),
    ("adjust_volume", {"action": "unmute"}, (
        "bring back the audio", "unmute my sound", "turn audio back on",
    )),
    ("disk_usage", {}, (
        "how much storage space is remaining", "how much space left on hard drive",
        "is my storage getting full", "check hard disk capacity",
    )),
    ("memory_usage", {}, (
        "how much ram is my pc using", "check my memory consumption",
        "is my computer running out of ram", "ram usage right now",
    )),
    ("show_time", {}, (
        "tell me what clock says", "current date and time", "what day is today",
    )),
    ("get_ip", {}, (
        "what is my network address", "show local ip", "find my ip address",
    )),
    ("system_uptime", {}, (
        "how long has my computer been running", "check uptime of linux", "when did my pc boot",
    )),
    ("screenshot", {}, (
        "take a picture of my screen", "capture desktop image", "save a screenshot now",
    )),
    ("open_app", {"app_name": "system-monitor"}, (
        "show me running processes", "check cpu and processes", "open task manager",
    )),
    ("open_app", {"app_name": "settings"}, (
        "i want to check my wifi settings", "change system preferences", "open ubuntu settings",
    )),
    ("open_app", {"app_name": "calculator"}, (
        "i need to calculate some numbers", "do quick math calculation",
    )),
    ("open_app", {"app_name": "gedit"}, (
        "i want to write down some text", "give me something to type notes in",
    )),
    ("open_app", {"app_name": "firefox"}, (
        "i want to browse online websites", "let me surf the internet",
    )),
    ("open_app", {"app_name": "vlc"}, (
        "i want to watch a video file", "play a movie on my pc",
    )),
    ("open_app", {"app_name": "nautilus"}, (
        "show me my home folders", "browse directories on my computer",
    )),
)


_EN_STOPWORDS: frozenset[str] = frozenset({
    "what", "is", "are", "the", "my", "in", "on", "of", "to", "a", "an",
    "it", "i", "me", "for", "do", "how", "can", "could", "would", "please",
    "today", "now", "here", "this", "that", "there", "be", "has", "have", "much",
})


def _semantic_english_fallback(raw_text: str) -> dict | None:
    """Free-form English fuzzy + semantic fallback (strictly after security checks)."""
    clean = normalize_spoken_text(raw_text).lower()
    if not clean or _BLOCKED_APP_GUARD_RE.search(clean):
        return None
    words = [w for w in re.findall(r"[a-z0-9]+", clean) if len(w) >= 2]
    if not words:
        return None

    # 1) Fuzzy open/close app or website typo repair ("open firefoks", "open yutube")
    is_close = bool(re.search(r"\b(?:close|quit|exit|stop|kill)\b", clean))
    is_open = bool(re.search(r"\b(?:open|launch|start|run|show|visit|go)\b", clean))
    if is_open or is_close:
        for tok in words:
            if len(tok) < 4 or tok in ("open", "close", "launch", "start", "file", "folder", "please", "weather", "today"):
                continue
            m = difflib.get_close_matches(tok, _FUZZY_EN_TARGETS.keys(), n=1, cutoff=0.76)
            if m:
                t_intent, t_ents = _FUZZY_EN_TARGETS[m[0]]
                final_intent = "close_app" if (is_close and t_intent == "open_app" and "url" not in t_ents) else t_intent
                return _make_parsed(raw_text, final_intent, dict(t_ents), 0.88)

    # 2) Free-form semantic concept similarity on meaningful content words only
    content_words = [w for w in words if w not in _EN_STOPWORDS]
    if not content_words:
        return None

    best_score = 0.0
    best_match: tuple[str, dict] | None = None
    for intent, ents, examples in _EN_SEMANTIC_INTENTS:
        for ex in examples:
            ex_content = [w for w in ex.split() if w not in _EN_STOPWORDS]
            if not ex_content:
                continue
            seq = difflib.SequenceMatcher(None, clean, ex).ratio()
            matched = 0.0
            for ew in ex_content:
                bt = max((difflib.SequenceMatcher(None, ew, w).ratio() for w in content_words), default=0.0)
                if bt >= 0.82:
                    matched += bt
            cov = matched / len(ex_content)
            if cov < 0.50:
                continue
            score = 0.35 * seq + 0.65 * cov
            if score > best_score:
                best_score = score
                best_match = (intent, ents)

    if best_match is not None and best_score >= 0.68:
        intent, ents = best_match
        return _make_parsed(raw_text, intent, dict(ents), round(min(0.92, best_score), 2))
    return None


def resolve_conversational_command(raw_text: str) -> str | None:
    """
    Map casual, conversational English sentences to a canonical command string
    when the primary classifier does not recognize them directly.
    Never rewrites blocked keywords (e.g. 'chrome', 'sudo', 'delete everything').
    """
    clean = normalize_spoken_text(raw_text)
    if not clean:
        return None
    low = clean.lower()

    if _BLOCKED_APP_GUARD_RE.search(low):
        return None

    for pattern, canonical in _CONVERSATIONAL_RULES:
        if re.search(pattern, low):
            return canonical

    stripped = _FILLER_PREFIX_RE.sub("", clean).strip()
    stripped = _FILLER_SUFFIX_RE.sub("", stripped).strip()
    if stripped and stripped.lower() != low:
        return stripped
    if clean.lower() != (raw_text or "").strip().lower():
        return clean
    return None


def _blocked(raw_text, message, sec_ms: float = 0.0):
    return {
        "text": raw_text or "",
        "intent": "unknown",
        "confidence": 0.0,
        "entities": {},
        "status": "blocked_security",
        "error_message": message,
        "needs_confirmation": False,
        "pipeline": {
            "voice_ms": None,
            "ai_ms": 0.0,
            "security_ms": round(sec_ms, 2),
            "security_state": "blocked",
            "exec_ms": None,
            "exec_state": "skipped",
        },
    }


def check_command(raw_text: str):
    """Everything BEFORE execution. Returns (parsed_command, verdict).

    verdict is one of:
        "blocked"  the command was refused by security     (parsed["status"] == "blocked_security")
        "failed"   not understood or something missing      (parsed["status"] == "failed")
        "ok"       approved, the executor may run it
    """
    text = (raw_text or "").strip()
    if not text:
        parsed = parse_voice_command(text)
        parsed["pipeline"] = {
            "voice_ms": None, "ai_ms": 0.0, "security_ms": 0.0,
            "security_state": "skipped", "exec_ms": None, "exec_state": "skipped",
        }
        return parsed, "failed"

    t_sec0 = time.perf_counter()
    sentence_check = _validator.validate_text(text)
    if sentence_check["status"] != "rejected":
        ar_threat = detect_arabic_security_threat(text)
        if ar_threat:
            sentence_check = _validator.validate_text(ar_threat)
    sec_ms = (time.perf_counter() - t_sec0) * 1000.0
    if sentence_check["status"] == "rejected":
        return _blocked(text, sentence_check["error"], sec_ms=sec_ms), "blocked"

    t_ai0 = time.perf_counter()
    structured = resolve_egyptian_command(text) if has_arabic(text) else resolve_structured_command(text)
    if structured is not None:
        parsed = structured
    else:
        # Apply safe predictive English typo repair BEFORE the classifier so 'oven folder' -> 'open folder'
        # never gets misclassified as create_folder by raw TF-IDF!
        repaired = normalize_spoken_text(text) if (not has_arabic(text) and not _BLOCKED_APP_GUARD_RE.search(text)) else text
        parse_input = repaired or text
        parsed = parse_voice_command(parse_input)
        parsed["text"] = text
        low_conf = float(parsed.get("confidence") or 0.0) < 0.45
        if parsed.get("status") == "failed" or parsed.get("intent") == "unknown" or low_conf:
            canonical = resolve_conversational_command(text)
            if canonical:
                rewritten = parse_voice_command(canonical)
                if rewritten.get("status") != "failed" and rewritten.get("intent") != "unknown":
                    if parsed.get("status") == "failed" or parsed.get("intent") == "unknown" or float(rewritten.get("confidence") or 0.0) > float(parsed.get("confidence") or 0.0):
                        rewritten["text"] = text
                        parsed = rewritten
        if (parsed.get("status") == "failed" or parsed.get("intent") == "unknown" or float(parsed.get("confidence") or 0.0) < 0.45) and not has_arabic(text):
            sem = _semantic_english_fallback(text)
            if sem is not None:
                parsed = sem
    ai_ms = (time.perf_counter() - t_ai0) * 1000.0

    if parsed.get("status") == "failed" or parsed.get("intent") == "unknown":
        parsed["pipeline"] = {
            "voice_ms": None, "ai_ms": round(ai_ms, 2), "security_ms": round(sec_ms, 2),
            "security_state": "skipped", "exec_ms": None, "exec_state": "skipped",
        }
        return parsed, "failed"

    # Repair minor Whisper English spelling errors on allowed app/site names (never unblocks chrome/spotify/bash)
    if parsed.get("intent") in ("open_app", "close_app"):
        ents = parsed.get("entities") if isinstance(parsed.get("entities"), dict) else {}
        raw_app = str(ents.get("app_name") or "").strip().lower()
        if raw_app and not _BLOCKED_APP_GUARD_RE.search(raw_app):
            from execution.executor import ALLOWED_APPS
            if raw_app not in ALLOWED_APPS:
                m_app = difflib.get_close_matches(raw_app, _FUZZY_EN_TARGETS.keys(), n=1, cutoff=0.76)
                if m_app:
                    t_intent, t_ents = _FUZZY_EN_TARGETS[m_app[0]]
                    if parsed["intent"] == "open_app" or "url" not in t_ents:
                        parsed["entities"] = dict(t_ents)

    t_sec1 = time.perf_counter()
    intent_check = _validator.validate(parsed)
    sec_ms += (time.perf_counter() - t_sec1) * 1000.0
    if intent_check.get("status") == "rejected":
        parsed["status"] = "blocked_security"
        parsed["error_message"] = intent_check.get("error") or "Blocked by OS security"
        parsed["pipeline"] = {
            "voice_ms": None, "ai_ms": round(ai_ms, 2), "security_ms": round(sec_ms, 2),
            "security_state": "blocked", "exec_ms": None, "exec_state": "skipped",
        }
        return parsed, "blocked"

    parsed["pipeline"] = {
        "voice_ms": None,
        "ai_ms": round(ai_ms, 2),
        "security_ms": round(sec_ms, 2),
        "security_state": "needs_confirmation" if parsed.get("needs_confirmation") else "approved",
        "exec_ms": None,
        "exec_state": "pending",
    }
    return parsed, "ok"


def _try_chained_commands(raw_text: str, confirmed: bool = False) -> dict | None:
    """
    Safely execute 2–3 commands chained with 'and' / 'and then' (or Egyptian Arabic 'وبعدين' / 'و') ONLY when:
    1) The full raw sentence already passed validator.validate_text()
    2) The sentence is NOT a single create+write or firefox+search/browse command
    3) Every sub-clause is validated through check_command() before ANY step runs.
    """
    text = (raw_text or "").strip()
    if not text:
        return None

    parts: list[str]
    if has_arabic(text):
        ar_parts = split_arabic_chain(text)
        if not ar_parts:
            return None
        parts = ar_parts
    else:
        if not re.search(r"\s+(?:and\s+then|then|and)\s+", text, re.IGNORECASE):
            return None
        if re.search(
            r"\b(?:create|make|new)\s+(?:a\s+)?(?:text\s+)?(?:file|note)\b.*\band\s+(?:write|put|add|say)\b",
            text,
            re.IGNORECASE,
        ):
            return None
        if re.search(
            r"\bfirefox\b.*\band\s+(?:search|go\s+to|visit|open\s+(?:youtube|google|github|wikipedia|chatgpt))\b",
            text,
            re.IGNORECASE,
        ):
            return None
        parts = [p.strip() for p in re.split(r"\s+(?:and\s+then|then|and)\s+", text, flags=re.IGNORECASE) if p.strip()]
        if not (2 <= len(parts) <= 3):
            return None

    checked: list[dict] = []
    total_ai = 0.0
    total_sec = 0.0
    for part in parts:
        p_cmd, verdict = check_command(part)
        pipe = p_cmd.get("pipeline") or {}
        total_ai += float(pipe.get("ai_ms") or 0.0)
        total_sec += float(pipe.get("security_ms") or 0.0)
        if verdict == "blocked":
            p_cmd["text"] = text
            return p_cmd
        if verdict != "ok":
            return None
        checked.append(p_cmd)

    if not confirmed and any(c.get("needs_confirmation") for c in checked):
        first_risky = next(c for c in checked if c.get("needs_confirmation"))
        first_risky["text"] = text
        return execute(first_risky)

    t_ex0 = time.perf_counter()
    outputs: list[str] = []
    intents: list[str] = []
    all_ok = True
    first_err: str | None = None
    for idx, step_cmd in enumerate(checked, 1):
        if confirmed:
            step_cmd["confirmed"] = True
        res = execute(step_cmd)
        intents.append(str(res.get("intent") or "unknown"))
        if res.get("status") == "needs_confirmation":
            res["text"] = text
            return res
        if res.get("status") != "executed":
            all_ok = False
            first_err = first_err or res.get("error_message")
            outputs.append(f"[{idx}] {step_cmd.get('text')}: {res.get('error_message') or res.get('status')}")
        else:
            step_out = (res.get("entities") or {}).get("output") or "Done."
            outputs.append(f"[{idx}] {step_cmd.get('text')} -> {step_out}")
    ex_ms = (time.perf_counter() - t_ex0) * 1000.0

    return {
        "text": text,
        "intent": " + ".join(intents),
        "confidence": round(min(float(c.get("confidence") or 0.9) for c in checked), 2),
        "entities": {"steps": str(len(checked)), "output": "\n".join(outputs)},
        "status": "executed" if all_ok else "failed",
        "error_message": None if all_ok else first_err,
        "needs_confirmation": False,
        "pipeline": {
            "voice_ms": None,
            "ai_ms": round(total_ai, 2),
            "security_ms": round(total_sec, 2),
            "security_state": "approved",
            "exec_ms": round(ex_ms, 2),
            "exec_state": "executed" if all_ok else "failed",
        },
    }


def process_text_command(raw_text: str, confirmed: bool = False) -> dict:
    """Run a spoken/typed command through AI -> Security -> Executor and return the result JSON."""
    text = (raw_text or "").strip()
    if text:
        t_s0 = time.perf_counter()
        sent_chk = _validator.validate_text(text)
        if sent_chk["status"] != "rejected":
            ar_threat = detect_arabic_security_threat(text)
            if ar_threat:
                sent_chk = _validator.validate_text(ar_threat)
        if sent_chk["status"] == "rejected":
            return _blocked(text, sent_chk["error"], sec_ms=(time.perf_counter() - t_s0) * 1000.0)
        chained = _try_chained_commands(text, confirmed=confirmed)
        if chained is not None:
            return chained

    parsed, verdict = check_command(raw_text)
    pipeline = dict(parsed.get("pipeline") or {})
    if verdict != "ok":
        return parsed
    if confirmed:
        parsed["confirmed"] = True

    t_ex0 = time.perf_counter()
    result = execute(parsed)
    ex_ms = (time.perf_counter() - t_ex0) * 1000.0

    st = result.get("status")
    pipeline["exec_ms"] = round(ex_ms, 2)
    if st == "needs_confirmation":
        pipeline["security_state"] = "needs_confirmation"
        pipeline["exec_state"] = "awaiting_confirm"
    elif st == "blocked_security":
        pipeline["security_state"] = "blocked"
        pipeline["exec_state"] = "skipped"
    elif st == "executed":
        pipeline["exec_state"] = "executed"
    else:
        pipeline["exec_state"] = "failed"
    result["pipeline"] = pipeline
    return result


# ------------------------------------------------------------------ voice
_WSL_WIN_PYTHON: str | None = None
_WSL_WIN_PYTHON_CHECKED: bool = False
_WSL_MIC_CACHE: tuple[int, int, int] | None = None

_WSL_CAPTURE_SNIPPET = r"""
import collections, queue, sys, wave, numpy as np, sounddevice as sd

wav_out = sys.argv[1]
cached_args = sys.argv[2:5]
TARGET_SR = 16000


def to_mono(chunk):
    arr = chunk.astype(np.float32)
    return arr.mean(axis=1) if arr.ndim > 1 and arr.shape[1] > 1 else arr.reshape(-1)


def resample_to_16k(mono_f32, sr):
    if sr == TARGET_SR or mono_f32.size == 0:
        return mono_f32
    if sr % TARGET_SR == 0:
        step = sr // TARGET_SR
        n = (mono_f32.size // step) * step
        return mono_f32[:n].reshape(-1, step).mean(axis=1)
    out_len = max(1, int(round(mono_f32.size * TARGET_SR / sr)))
    x_old = np.linspace(0.0, 1.0, mono_f32.size, endpoint=False)
    x_new = np.linspace(0.0, 1.0, out_len, endpoint=False)
    return np.interp(x_new, x_old, mono_f32).astype(np.float32)


def rms(x):
    return float(np.sqrt(np.mean((x / 32768.0) ** 2))) if x.size else 0.0


def pick_live_input_device():
    devices = sd.query_devices()
    order = []
    try:
        default_in = sd.default.device[0]
        if isinstance(default_in, int) and default_in >= 0:
            order.append(default_in)
    except Exception:
        pass

    for idx, d in enumerate(devices):
        if d["max_input_channels"] <= 0 or idx in order:
            continue
        name = d["name"].lower()
        if "stereo mix" in name or "pc speaker" in name or "loopback" in name:
            continue
        if "array" in name:
            order.insert(1 if order else 0, idx)
        else:
            order.append(idx)

    best = None
    best_peak = -1.0
    for idx in order:
        d = devices[idx]
        sr = int(d["default_samplerate"] or 16000)
        ch = min(int(d["max_input_channels"]), 4)
        try:
            probe = sd.rec(int(0.14 * sr), samplerate=sr, channels=ch, dtype="int16", device=idx)
            sd.wait()
            m = to_mono(probe)
            peak = float(np.max(np.abs(m))) if m.size else 0.0
            if peak > 15.0:
                return idx, sr, ch, d["name"]
            if peak > best_peak:
                best_peak = peak
                best = (idx, sr, ch, d["name"])
        except Exception:
            continue
    return best


if len(cached_args) == 3 and all(a.isdigit() for a in cached_args):
    dev_idx, dev_sr, dev_ch = int(cached_args[0]), int(cached_args[1]), int(cached_args[2])
    dev_name = "cached"
else:
    picked = pick_live_input_device()
    if picked is None:
        sys.stderr.write("No working input microphone found.\n")
        sys.exit(2)
    dev_idx, dev_sr, dev_ch, dev_name = picked

sys.stderr.write(f"MIC_CACHE={dev_idx},{dev_sr},{dev_ch}\n")

FRAME_MS = 30
FRAME_N = max(1, dev_sr * FRAME_MS // 1000)
calib_n, start_n, end_n, pre_n = 4, 2, 18, 10
max_frames = int(6.0 * 1000 / FRAME_MS)
timeout_frames = int(4.5 * 1000 / FRAME_MS)

q = queue.Queue()

def _cb(indata, frames, time_info, status):
    q.put(indata.copy())

collected = []
all_fallback = []
with sd.InputStream(device=dev_idx, samplerate=dev_sr, channels=dev_ch, dtype="int16", blocksize=FRAME_N, callback=_cb):
    calib = [to_mono(q.get(timeout=3.0)) for _ in range(calib_n)]
    noise = float(np.median([rms(f) for f in calib]))
    thresh = max(0.0025, min(noise, 0.015) * 2.0)
    pre = collections.deque(maxlen=pre_n)
    loud = silent = waited = 0
    started = False
    while True:
        frame = to_mono(q.get(timeout=3.0))
        if len(all_fallback) < int(3.5 * 1000 / FRAME_MS):
            all_fallback.append(frame)
        is_loud = rms(frame) >= thresh
        if not started:
            pre.append(frame)
            waited += 1
            loud = loud + 1 if is_loud else 0
            if loud >= start_n:
                started = True
                collected.extend(pre)
            elif waited >= timeout_frames:
                break
        else:
            collected.append(frame)
            silent = 0 if is_loud else silent + 1
            if silent >= end_n or len(collected) >= max_frames:
                if silent >= end_n and len(collected) > end_n:
                    collected = collected[:-end_n]
                break

if not collected and all_fallback:
    raw_fb = np.concatenate(all_fallback)
    if rms(raw_fb) >= 0.0012:
        collected = all_fallback

if collected:
    mono_native = np.concatenate(collected)
    mono_16k = resample_to_16k(mono_native, dev_sr)
    peak = float(np.max(np.abs(mono_16k)))
    if 0.0 < peak < 14000.0:
        gain = min(10.0, 22000.0 / peak)
        mono_16k = np.clip(mono_16k * gain, -32767.0, 32767.0)
    audio = mono_16k.astype(np.int16)
else:
    audio = np.zeros(0, dtype=np.int16)

sys.stderr.write(f"[MIC] noise={noise:.5f} thresh={thresh:.5f} samples16k={audio.size}\n")
with wave.open(wav_out, "wb") as wf:
    wf.setnchannels(1)
    wf.setsampwidth(2)
    wf.setframerate(TARGET_SR)
    wf.writeframes(audio.tobytes())
"""


def _is_wsl() -> bool:
    if os.environ.get("WSL_DISTRO_NAME"):
        return True
    try:
        return "microsoft" in Path("/proc/version").read_text(encoding="utf-8", errors="ignore").lower()
    except OSError:
        return False


def _linux_sounddevice_ok() -> bool:
    if importlib.util.find_spec("sounddevice") is None:
        return False
    try:
        import sounddevice  # noqa: F401
        return True
    except Exception:
        return False


def _find_windows_mic_python() -> str | None:
    """Locate a Windows host python.exe with sounddevice when running inside WSL2."""
    global _WSL_WIN_PYTHON, _WSL_WIN_PYTHON_CHECKED
    if _WSL_WIN_PYTHON_CHECKED:
        return _WSL_WIN_PYTHON
    _WSL_WIN_PYTHON_CHECKED = True
    if not _is_wsl():
        return None

    candidates: list[str] = []
    for pattern in (
        "/mnt/c/Users/*/AppData/Local/Python/*/python.exe",
        "/mnt/c/Users/*/AppData/Local/Programs/Python/Python*/python.exe",
        "/mnt/c/Python*/python.exe",
    ):
        candidates.extend(sorted(glob.glob(pattern), reverse=True))
    py_in_path = shutil.which("python.exe")
    if py_in_path and py_in_path not in candidates:
        candidates.append(py_in_path)

    for exe in candidates:
        if not Path(exe).is_file():
            continue
        try:
            probe = subprocess.run(
                [exe, "-c", "import sounddevice, numpy; print('OK')"],
                shell=False,
                check=False,
                capture_output=True,
                text=True,
                timeout=8,
            )
            if probe.returncode == 0 and "OK" in probe.stdout:
                _WSL_WIN_PYTHON = exe
                return exe
        except Exception:
            continue
    return None


def _listen_via_wsl_host_mic() -> str:
    """Capture 16 kHz mono audio via Windows host mic (WSL2) and transcribe offline with local Whisper."""
    global _WSL_MIC_CACHE
    win_py = _find_windows_mic_python()
    if not win_py or not shutil.which("wslpath"):
        return ""
    from speech.stt_whisper import load_wav, transcribe_audio

    fd, tmp_linux = tempfile.mkstemp(prefix="voice_wsl_", suffix=".wav")
    os.close(fd)
    try:
        wp = subprocess.run(["wslpath", "-w", tmp_linux], shell=False, capture_output=True, text=True, timeout=5)
        tmp_win = (wp.stdout or "").strip()
        if not tmp_win:
            return ""
        cmd = [win_py, "-c", _WSL_CAPTURE_SNIPPET, tmp_win]
        if _WSL_MIC_CACHE is not None:
            cmd.extend([str(v) for v in _WSL_MIC_CACHE])
        rec = subprocess.run(
            cmd,
            shell=False,
            check=False,
            capture_output=True,
            text=True,
            timeout=16,
        )
        m = re.search(r"MIC_CACHE=(\d+),(\d+),(\d+)", rec.stderr or "")
        if m:
            _WSL_MIC_CACHE = (int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if rec.returncode != 0 or not Path(tmp_linux).exists() or Path(tmp_linux).stat().st_size <= 44:
            return ""
        audio = load_wav(tmp_linux)
        if audio.size == 0:
            return ""
        return transcribe_audio(audio)
    except Exception:
        return ""
    finally:
        try:
            Path(tmp_linux).unlink(missing_ok=True)
        except OSError:
            pass


def _preferred_local_whisper_size() -> str:
    """Use locally cached 'small' model when already downloaded (much better Arabic & English accuracy), else 'base'."""
    env_size = os.environ.get("WHISPER_MODEL")
    if env_size:
        return env_size
    small_cache = Path.home() / ".cache" / "whisper" / "small.pt"
    try:
        if small_cache.is_file() and small_cache.stat().st_size > 400_000_000:
            return "small"
    except OSError:
        pass
    return "base"


def warm_up_pipeline_async() -> None:
    """
    Pre-load only the lightweight AI classifier (~15 MB) and already-cached fast CTranslate2
    engines in the background so startup is instant and NEVER freezes low-RAM/2-core PCs
    with a surprise PyTorch/Whisper download.
    """
    def _warm() -> None:
        try:
            from ai.intent_classifier import get_model as get_ai_model
            get_ai_model()
        except Exception:
            pass
        try:
            from execution.fast_stt import warm_up_fast_stt

            warm_up_fast_stt()
        except Exception:
            pass

    threading.Thread(target=_warm, daemon=True).start()


def is_voice_ready() -> bool:
    """Return True if any speech recognizer (HD online, fast CTranslate2, ONNX, or Whisper) + mic capture is ready."""
    has_stt = (
        importlib.util.find_spec("speech_recognition") is not None
        or importlib.util.find_spec("faster_whisper") is not None
        or importlib.util.find_spec("onnxruntime") is not None
        or importlib.util.find_spec("whisper") is not None
    )
    if not has_stt:
        return False
    return _linux_sounddevice_ok() or (_find_windows_mic_python() is not None)


def rms_to_meter_level(rms: float, noise_floor: float = 0.0) -> float:
    """Convert raw audio frame RMS (0..1) into a responsive 0..1 UI meter level."""
    effective = max(0.0, float(rms) - float(noise_floor) * 0.85)
    if effective <= 0.0005:
        return 0.0
    return float(min(1.0, (effective / 0.11) ** 0.65))


def _frame_rms_int16(frame) -> float:
    import numpy as np

    arr = np.asarray(frame, dtype=np.float32).reshape(-1) / 32768.0
    return float(np.sqrt(np.mean(arr * arr))) if arr.size else 0.0


def capture_frames_with_meter(
    frames: Iterable,
    level_callback: Callable[[float], None] | None = None,
    stop_event: threading.Event | None = None,
    *,
    frame_ms: int = 30,
    silence_ms: int = 1050,
    no_speech_timeout: float = 7.5,
    max_seconds: float = 25.0,
    pre_roll_ms: int = 360,
    calibration_ms: int = 150,
    start_ms: int = 90,
):
    """Collect one spoken command from 16 kHz mono int16 frames while streaming live voice levels."""
    import numpy as np

    def _emit(val: float) -> None:
        if level_callback is None:
            return
        try:
            level_callback(max(0.0, min(1.0, float(val))))
        except Exception:
            pass

    calib_n = max(1, calibration_ms // frame_ms)
    start_n = max(1, start_ms // frame_ms)
    end_n = max(1, silence_ms // frame_ms)
    pre_n = max(start_n, pre_roll_ms // frame_ms)
    max_frames = max(1, int(max_seconds * 1000 / frame_ms))
    timeout_frames = max(1, int(no_speech_timeout * 1000 / frame_ms))
    fallback_max = max(1, int(5.0 * 1000 / frame_ms))

    it = iter(frames)
    try:
        # 1) Quick background noise calibration (180 ms)
        calib = []
        for _ in range(calib_n):
            if stop_event is not None and stop_event.is_set():
                return np.zeros(0, dtype=np.int16)
            f = next(it, None)
            if f is None:
                return np.zeros(0, dtype=np.int16)
            arr = np.asarray(f, dtype=np.int16).reshape(-1)
            calib.append(arr)
            _emit(rms_to_meter_level(_frame_rms_int16(arr), 0.0))

        noise = float(np.median([_frame_rms_int16(f) for f in calib]))
        # Use responsive hysteresis: higher start threshold, gentler continue threshold so soft endings aren't cut off
        start_thresh = max(0.0055, min(noise, 0.018) * 2.1)
        keep_thresh = max(0.0038, min(noise, 0.015) * 1.55)

        pre = collections.deque(calib[-pre_n:], maxlen=pre_n)
        fallback: list = list(calib)
        collected: list = []
        started = False
        loud_run = 0
        waited = 0
        silent_run = 0

        # 2) Listen live, emit real voice loudness on every frame, stop smoothly on pause or Stop
        for raw_frame in it:
            if stop_event is not None and stop_event.is_set():
                break
            arr = np.asarray(raw_frame, dtype=np.int16).reshape(-1)
            rms = _frame_rms_int16(arr)
            _emit(rms_to_meter_level(rms, noise))

            if len(fallback) < fallback_max:
                fallback.append(arr)

            if not started:
                is_loud = rms >= start_thresh
                waited += 1
                pre.append(arr)
                loud_run = loud_run + 1 if is_loud else 0
                if loud_run >= start_n:
                    started = True
                    collected = list(pre)
                elif waited >= timeout_frames:
                    break
            else:
                collected.append(arr)
                is_speaking = rms >= keep_thresh
                silent_run = 0 if is_speaking else silent_run + 1
                if silent_run >= end_n or len(collected) >= max_frames:
                    break

        if started and collected:
            # Keep a 300ms tail so soft final syllables are never clipped
            keep_tail = max(1, 300 // frame_ms)
            extra = silent_run - keep_tail
            if extra > 0 and len(collected) > extra:
                collected = collected[:-extra]
        elif not collected and fallback:
            raw_fb = np.concatenate(fallback)
            fb_rms = _frame_rms_int16(raw_fb)
            fb_peak = float(np.max(np.abs(raw_fb))) / 32768.0 if raw_fb.size else 0.0
            if fb_rms >= max(0.0028, noise * 1.35) and fb_peak >= max(0.015, noise * 2.8):
                collected = fallback

        if not collected:
            return np.zeros(0, dtype=np.int16)

        audio = np.concatenate(collected).astype(np.float32)
        # Remove any DC offset for cleaner Whisper mel-spectrograms
        if audio.size:
            audio = audio - float(np.mean(audio))
        peak = float(np.max(np.abs(audio))) if audio.size else 0.0
        if 0.0 < peak < 13000.0:
            gain = min(5.5, 21000.0 / peak)
            audio = np.clip(audio * gain, -32767.0, 32767.0)
        return audio.astype(np.int16)
    finally:
        _emit(0.0)


def _pick_linux_input_device():
    """Prefer PipeWire/PulseAudio ('pipewire' / 'pulse' / 'default') on Linux, else PortAudio default."""
    try:
        import sounddevice as sd

        devices = list(sd.query_devices())
        for preferred_name in ("pipewire", "pulse", "default"):
            for idx, dev in enumerate(devices):
                if dev.get("max_input_channels", 0) > 0 and str(dev.get("name", "")).strip().lower() == preferred_name:
                    return idx
    except Exception:
        pass
    return None


def _build_input_stream_attempts(preferred_dev=None) -> list[tuple[object, int, int, int]]:
    """
    Build universal (device, samplerate, blocksize, channels) attempts across ANY Linux/PC mic:
    supports 48 kHz (best on VMware/PulseAudio), native device sample rate (e.g. 44.1 kHz laptops/USB),
    16 kHz direct, plus stereo-to-mono fallback for stereo-only headsets/USB mics.
    """
    attempts: list[tuple[object, int, int, int]] = []
    seen: set[tuple[object, int, int]] = set()

    def _add(dev, sr: int, ch: int = 1) -> None:
        if sr <= 0 or ch <= 0:
            return
        key = (dev, int(sr), int(ch))
        if key in seen:
            return
        seen.add(key)
        block = max(160, int(round(sr * 0.03)))  # 30 ms frame
        attempts.append((dev, int(sr), block, int(ch)))

    dev_candidates = [preferred_dev, None] if preferred_dev is not None else [None]
    for dev in dev_candidates:
        native_sr = 0
        max_ch = 1
        try:
            import sounddevice as sd

            info = sd.query_devices(dev, "input") if dev is not None else sd.query_devices(kind="input")
            native_sr = int(round(float(info.get("default_samplerate") or 0)))
            max_ch = int(info.get("max_input_channels") or 1)
        except Exception:
            pass

        for sr in (48000, native_sr, 44100, 16000):
            _add(dev, sr, 1)
        if max_ch >= 2:
            for sr in (48000, native_sr, 44100):
                _add(dev, sr, 2)

    return attempts


def _resample_to_16k_int16(frame, src_sr: int):
    """Convert any mono int16 audio frame at src_sr (48k/44.1k/32k/16k/etc.) cleanly to 16 kHz int16."""
    import numpy as np

    arr = np.asarray(frame, dtype=np.int16).reshape(-1)
    if arr.size == 0 or src_sr == 16000 or src_sr <= 0:
        return arr
    if src_sr == 48000:
        return _decimate_48k_to_16k_int16(arr)

    x = arr.astype(np.float32)
    # Mild low-pass smoothing before downsampling when src_sr > 24 kHz to suppress aliasing
    if src_sr >= 24000 and x.size >= 5:
        kernel = np.array([1.0, 2.0, 3.0, 2.0, 1.0], dtype=np.float32) / 9.0
        x = np.convolve(x, kernel, mode="same")
    out_n = max(1, int(round(x.size * (16000.0 / float(src_sr)))))
    src_idx = np.linspace(0.0, float(x.size - 1), num=out_n, dtype=np.float32)
    resampled = np.interp(src_idx, np.arange(x.size, dtype=np.float32), x)
    return np.clip(resampled, -32767.0, 32767.0).astype(np.int16)


_AR_BILINGUAL_PROMPT = "كلام مصري مع إنجليزي: open file, write hello, search YouTube, Linux."


def _transcribe_multilingual(audio, language_mode: str = "auto") -> str:
    """
    Ultra-fast bilingual speech transcription supporting:
    - Online HD Bilingual ('ar-EG' / 'en-US' / parallel 'auto', ~0.5-1.3s, <5 MB RAM)
    - Offline CTranslate2 faster-whisper ('base.en' / 'tiny.en', zero PyTorch!)
    - Offline Egyptian Wav2Vec2 ONNX CTC
    - Optional fallback to openai-whisper (with gentle CPU thread cap so UI never freezes).
    """
    import numpy as np
    from speech.stt_whisper import clean_text, get_model, transcribe_audio

    mode = str(language_mode or "auto").strip().lower()

    arr = np.asarray(audio).reshape(-1)
    if arr.dtype == np.int16:
        arr = arr.astype(np.float32) / 32768.0
    else:
        arr = arr.astype(np.float32)
    if arr.size < int(0.3 * 16000):
        return ""
    # Skip pure background silence so STT never hallucinates random text when user stayed silent
    if float(np.sqrt(np.mean(arr * arr))) < 0.003:
        return ""

    # Fast HD bilingual path (parallel ar-EG / en-US ~0.5-1.3s) with seamless offline fallback
    try:
        from execution.fast_stt import transcribe_fast_multilingual

        fast_txt = transcribe_fast_multilingual(audio, language_mode=mode)
        if fast_txt is not None:
            return fast_txt
    except Exception:
        pass

    model_size = _preferred_local_whisper_size()

    try:
        import whisper

        try:
            import torch

            torch.set_num_threads(max(1, min(2, (os.cpu_count() or 2) // 2)))
        except Exception:
            pass

        model = get_model(model_size)
        mel = whisper.log_mel_spectrogram(whisper.pad_or_trim(arr)).to(model.device)
        if mode == "en":
            chosen_lang = "en"
        elif mode == "ar":
            chosen_lang = "ar"
        else:
            _, probs = model.detect_language(mel)
            ar_p = float(probs.get("ar", 0.0))
            en_p = float(probs.get("en", 0.0))
            # Prefer bilingual Arabic mode whenever Arabic probability is meaningful (mixed EN+Ar speech)
            chosen_lang = "ar" if (ar_p >= en_p or (ar_p >= 0.14 and en_p < 0.78)) else "en"

        if chosen_lang == "en":
            try:
                from execution.fast_stt import transcribe_fast_en

                en_fast, _, _ = transcribe_fast_en(arr)
                if en_fast is not None:
                    return clean_text(en_fast)
            except Exception:
                pass
            opts = whisper.DecodingOptions(
                language="en",
                fp16=False,
                without_timestamps=True,
                beam_size=2,
                sample_len=96,
            )
            res = whisper.decode(model, mel, opts)
            if getattr(res, "no_speech_prob", 0.0) > 0.65:
                return ""
            return clean_text(getattr(res, "text", "") or "")

        ar_kwargs: dict = {
            "language": "ar",
            "fp16": False,
            "without_timestamps": True,
            "beam_size": 2,
            "sample_len": 96,
        }
        # Bilingual style prompt unlocks true Arabic+Latin code-switching cleanly on Whisper small
        if model_size != "base":
            ar_kwargs["prompt"] = _AR_BILINGUAL_PROMPT
        opts = whisper.DecodingOptions(**ar_kwargs)
        res = whisper.decode(model, mel, opts)
        if getattr(res, "no_speech_prob", 0.0) > 0.65:
            return ""
        raw_ar = " ".join(str(getattr(res, "text", "") or "").strip().split())
        return raw_ar.strip(".,!?;:،؛\"' ")
    except Exception:
        return transcribe_audio(audio)


def _decimate_48k_to_16k_int16(frame_48k):
    """Clean anti-aliased 3:1 decimation (48 kHz -> 16 kHz) using a 5-tap low-pass FIR kernel."""
    import numpy as np

    x = np.asarray(frame_48k, dtype=np.float32).reshape(-1)
    n3 = (x.size // 3) * 3
    if n3 == 0:
        return np.zeros(0, dtype=np.int16)
    x = x[:n3]
    # Gentle 5-tap symmetric low-pass filter [1, 2, 3, 2, 1]/9 suppresses >8kHz aliasing cleanly
    kernel = np.array([1.0, 2.0, 3.0, 2.0, 1.0], dtype=np.float32) / 9.0
    filtered = np.convolve(x, kernel, mode="same")
    decimated = filtered[1::3]
    return np.clip(decimated, -32767.0, 32767.0).astype(np.int16)


def _listen_linux_with_meter(
    level_callback: Callable[[float], None] | None = None,
    stage_callback: Callable[[str], None] | None = None,
    stop_event: threading.Event | None = None,
    language_mode: str = "auto",
) -> str:
    """Capture clean native mono/stereo audio (resampled off-callback to 16 kHz) with live meter, then transcribe."""
    import sounddevice as sd

    # Bounded queue keeps PortAudio's real-time C callback lock-free and prevents memory growth / deadlocks
    frame_queue: queue.Queue = queue.Queue(maxsize=120)
    active_sr = 16000

    def _audio_cb(indata, _frames, _time_info, _status) -> None:
        mono = indata[:, 0].copy() if indata.ndim > 1 else indata.copy()
        try:
            frame_queue.put_nowait(mono)
        except queue.Full:
            try:
                frame_queue.get_nowait()
                frame_queue.put_nowait(mono)
            except Exception:
                pass

    def _frame_iter():
        empty_ticks = 0
        while True:
            if stop_event is not None and stop_event.is_set():
                break
            try:
                raw_frame = frame_queue.get(timeout=0.15)
                empty_ticks = 0
                yield _resample_to_16k_int16(raw_frame, active_sr)
            except queue.Empty:
                empty_ticks += 1
                if empty_ticks >= 30:  # 4.5s with zero audio callbacks -> abort safely
                    break
                continue

    if stage_callback:
        try:
            stage_callback("listening")
        except Exception:
            pass

    preferred = _pick_linux_input_device()
    attempts = _build_input_stream_attempts(preferred)

    audio = None
    last_err: Exception | None = None

    for dev, sr, block, ch in attempts:
        active_sr = sr
        while not frame_queue.empty():
            try:
                frame_queue.get_nowait()
            except queue.Empty:
                break
        try:
            with sd.InputStream(
                device=dev,
                samplerate=sr,
                channels=ch,
                dtype="int16",
                blocksize=block,
                callback=_audio_cb,
            ):
                audio = capture_frames_with_meter(
                    _frame_iter(),
                    level_callback=level_callback,
                    stop_event=stop_event,
                )
            break
        except Exception as exc:
            last_err = exc
            continue

    if audio is None:
        if last_err is not None:
            raise last_err
        return ""
    if audio.size == 0:
        return ""

    # Save last clean 16 kHz utterance for optional diagnostics (ignored on any OS error)
    try:
        import wave
        with wave.open("/tmp/last_voice_capture.wav", "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(16000)
            wf.writeframes(audio.tobytes())
    except Exception:
        pass

    if stage_callback:
        try:
            stage_callback("transcribing")
        except Exception:
            pass
    return _transcribe_multilingual(audio, language_mode=language_mode)


def listen_once_with_meter(
    level_callback: Callable[[float], None] | None = None,
    stage_callback: Callable[[str], None] | None = None,
    stop_event: threading.Event | None = None,
    language_mode: str = "auto",
) -> str:
    """Record one command (streaming live voice amplitude to level_callback) and return text."""
    if _linux_sounddevice_ok():
        return _listen_linux_with_meter(
            level_callback=level_callback,
            stage_callback=stage_callback,
            stop_event=stop_event,
            language_mode=language_mode,
        )
    if _is_wsl() and importlib.util.find_spec("whisper") is not None:
        return _listen_via_wsl_host_mic()
    from speech import listen_and_transcribe

    return listen_and_transcribe()


def listen_once() -> str:
    """Record one command and return the text ('' when nothing was heard)."""
    return listen_once_with_meter()


def voice_command_for_gui(
    level_callback: Callable[[float], None] | None = None,
    stage_callback: Callable[[str], None] | None = None,
    stop_event: threading.Event | None = None,
    language_mode: str = "auto",
) -> dict:
    """Used by the GUI Start button: listen with live level meter, transcribe, then run the pipeline."""
    t_v0 = time.perf_counter()
    text = listen_once_with_meter(
        level_callback=level_callback,
        stage_callback=stage_callback,
        stop_event=stop_event,
        language_mode=language_mode,
    )
    voice_ms = round((time.perf_counter() - t_v0) * 1000.0, 1)
    if not text:
        return {
            "text": "",
            "intent": "unknown",
            "confidence": 0.0,
            "entities": {},
            "status": "failed",
            "error_message": "No speech detected",
            "pipeline": {
                "voice_ms": voice_ms,
                "ai_ms": 0.0,
                "security_ms": 0.0,
                "security_state": "skipped",
                "exec_ms": None,
                "exec_state": "skipped",
            },
        }
    if stage_callback:
        try:
            stage_callback("processing")
        except Exception:
            pass
    result = process_text_command(text)
    pipe = dict(result.get("pipeline") or {})
    pipe["voice_ms"] = voice_ms
    result["pipeline"] = pipe
    return result


# ------------------------------------------------------------------ terminal modes
def _print_result(result: dict) -> None:
    entities = dict(result.get("entities") or {})
    output = entities.pop("output", None)
    print(f"  text      : {result.get('text')}")
    print(f"  intent    : {result.get('intent')} ({result.get('confidence')})")
    print(f"  entities  : {entities}")
    print(f"  status    : {result.get('status')}")
    if result.get("error_message"):
        print(f"  message   : {result['error_message']}")
    if output:
        print("  output    :\n    " + str(output).replace("\n", "\n    "))


def run_text(text: str) -> dict:
    result = process_text_command(text)
    if result.get("status") == "needs_confirmation":
        print(f"Confirmation needed for: {result.get('text')}")
        if input("Type yes to confirm: ").strip().lower() in ("y", "yes"):
            result = process_text_command(text, confirmed=True)
        else:
            result["status"] = "failed"
            result["error_message"] = "Cancelled by user"
    _print_result(result)
    return result


def run_voice_loop(push_to_talk: bool = False) -> None:
    from speech.wake_word import wait_for_wake_word, push_to_talk as press_enter

    print("Voice mode. Press Ctrl+C to stop.")
    while True:
        try:
            if push_to_talk:
                press_enter()
            else:
                print("Waiting for the wake word 'hey linux' ...")
                wait_for_wake_word()
            print("Listening ...")
            text = listen_once()
            if not text:
                print("  (nothing heard)")
                continue
            run_text(text)
        except KeyboardInterrupt:
            print("\nStopped.")
            return


def run_gui(
    demo_first: bool = False,
    auto_listen: bool = False,
    auto_command: str | None = None,
) -> None:
    import gui.app as gui_app

    warm_up_pipeline_async()
    gui_app.launch(
        start_handler=voice_command_for_gui,
        text_handler=process_text_command,
        voice_available=is_voice_ready(),
        demo_first=demo_first,
        auto_listen=auto_listen,
        auto_command=auto_command,
    )


def run_system_doctor() -> dict:
    """Inspect OS, CPU, audio input, STT engines, TTS players, and PyQt5 readiness on any machine."""
    import platform

    from execution.fast_stt import _cpu_threads, preferred_compute_type
    from execution.voice_reply import active_voice_provider

    report: dict = {
        "os": f"{platform.system()} {platform.release()}",
        "python": platform.python_version(),
        "cpu_cores": os.cpu_count() or 1,
        "stt_threads": _cpu_threads(3),
        "compute_type": preferred_compute_type(),
        "display": os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY") or "(none/headless)",
        "packages": {
            "PyQt5": importlib.util.find_spec("PyQt5") is not None,
            "sounddevice": _linux_sounddevice_ok(),
            "SpeechRecognition": importlib.util.find_spec("speech_recognition") is not None,
            "faster_whisper": importlib.util.find_spec("faster_whisper") is not None,
            "openai_whisper": importlib.util.find_spec("whisper") is not None,
            "edge_tts": importlib.util.find_spec("edge_tts") is not None,
            "scikit_learn": importlib.util.find_spec("sklearn") is not None,
        },
        "voice_ready": is_voice_ready(),
        "tts_provider": active_voice_provider(),
        "audio_players": [b for b in ("ffplay", "mpg123", "cvlc", "gst-play-1.0", "espeak-ng", "spd-say") if shutil.which(b)],
        "mic_device": None,
    }
    try:
        import sounddevice as sd

        idx = _pick_linux_input_device()
        info = sd.query_devices(idx, "input") if idx is not None else sd.query_devices(kind="input")
        report["mic_device"] = {
            "name": info.get("name"),
            "default_samplerate": int(round(float(info.get("default_samplerate") or 0))),
            "max_input_channels": int(info.get("max_input_channels") or 0),
        }
    except Exception as exc:
        report["mic_device"] = {"error": str(exc)}
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Voice-Controlled Linux System")
    parser.add_argument("--text", help="run one typed command instead of using the microphone")
    parser.add_argument("--voice", action="store_true", help="terminal voice loop (wake word)")
    parser.add_argument("--push-to-talk", action="store_true", help="with --voice: press Enter instead of the wake word")
    parser.add_argument("--json", action="store_true", help="with --text: print the raw JSON result")
    parser.add_argument("--demo", action="store_true", help="launch the GUI and run the first demo command")
    parser.add_argument("--island", action="store_true", help="run always-on Siri-style Dynamic Island wake assistant")
    parser.add_argument("--island-trigger", action="store_true", help="trigger the running Dynamic Island to listen now")
    parser.add_argument("--wake-daemon", action="store_true", help="run always-on 'Hey Liny' background wake daemon (Dynamic Island when desktop DISPLAY is active)")
    parser.add_argument("--classic-wake", action="store_true", help="with --wake-daemon: open full GUI instead of Dynamic Island")
    parser.add_argument("--set-elevenlabs-key", help="save ElevenLabs API key locally (~/.config/voice-linux-assistant/elevenlabs.json)")
    parser.add_argument("--voice-id", help="optional ElevenLabs voice ID to pair with --set-elevenlabs-key")
    parser.add_argument("--auto-listen", action="store_true", help="launch GUI and start listening immediately")
    parser.add_argument("--auto-command", help="launch GUI and run this command immediately")
    parser.add_argument("--doctor", action="store_true", help="print hardware, audio, STT, TTS, and GUI compatibility diagnostics")
    parser.add_argument("--download-models", action="store_true", help="pre-download lightweight offline fast-STT models once")
    args = parser.parse_args()

    if args.doctor:
        print(json.dumps(run_system_doctor(), indent=2))
        return

    if args.download_models:
        from execution.fast_stt import download_fast_models

        print("Pre-downloading lightweight offline CTranslate2 models (tiny.en + base.en)...")
        res = download_fast_models(include_base=True)
        print(json.dumps(res, indent=2))
        return

    if args.set_elevenlabs_key:
        from execution.voice_reply import DEFAULT_ELEVENLABS_VOICE_ID, save_elevenlabs_config

        saved = save_elevenlabs_config(
            args.set_elevenlabs_key,
            voice_id=args.voice_id or DEFAULT_ELEVENLABS_VOICE_ID,
        )
        print(f"Saved ElevenLabs voice settings securely to {saved} (0600).")
        return

    if args.island_trigger:
        from gui.dynamic_island import send_island_ipc

        ok = send_island_ipc({"action": "listen"})
        print("Dynamic Island triggered." if ok else "Dynamic Island is not running.")
    elif args.island:
        from gui.dynamic_island import launch_dynamic_island

        launch_dynamic_island()
    elif args.wake_daemon:
        if not args.classic_wake and os.environ.get("DISPLAY"):
            from gui.dynamic_island import launch_dynamic_island

            launch_dynamic_island()
        else:
            from execution.wake_daemon import run_wake_daemon

            run_wake_daemon()
    elif args.text:
        if args.json:
            print(json.dumps(process_text_command(args.text), indent=2))
        else:
            run_text(args.text)
    elif args.voice:
        run_voice_loop(push_to_talk=args.push_to_talk)
    else:
        run_gui(
            demo_first=args.demo,
            auto_listen=args.auto_listen,
            auto_command=args.auto_command,
        )


if __name__ == "__main__":
    main()
