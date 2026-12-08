"""
Human-Like Voice Reply Engine (ElevenLabs + Neural Egyptian/English + Offline Fallback)
Voice-Controlled Linux System (Team Linux Helwan).

Owner: Execution & GUI Team (Youssef Mamdouh)

3-Tier Voice Reply Priority:
1. ElevenLabs API (eleven_flash_v2_5 — ultra-natural human voice, multilingual EN + Ar):
   Reads API key from ELEVENLABS_API_KEY env var or ~/.config/voice-linux-assistant/elevenlabs.json.
   Caches generated MP3s locally under ~/.cache/voice-linux-assistant/tts_cache/ so repeated
   replies play instantaneously (<0.05s) and even work offline without spending extra quota.
2. Neural Edge-TTS Fallback (ar-EG-SalmaNeural for natural Egyptian Arabic, en-US-AriaNeural
   for natural English) — zero API key required, also locally cached as MP3.
3. 100% Offline Built-In Fallback (espeak-ng / spd-say) — guaranteed never-crash offline reply.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import urllib.error
import urllib.request
from typing import Any

CONFIG_PATH = Path.home() / ".config" / "voice-linux-assistant" / "elevenlabs.json"
CACHE_DIR = Path.home() / ".cache" / "voice-linux-assistant" / "tts_cache"

# ElevenLabs defaults: Rachel (warm, natural) + Flash v2.5 (~350ms latency, EN + Arabic)
DEFAULT_ELEVENLABS_VOICE_ID = "21m00Tcm4TlvDq8ikWAM"
DEFAULT_ELEVENLABS_MODEL_ID = "eleven_flash_v2_5"

# Free Neural human fallback voices (Egyptian Arabic + Natural US English)
DEFAULT_EDGE_VOICE_AR = "ar-EG-SalmaNeural"
DEFAULT_EDGE_VOICE_EN = "en-US-AriaNeural"

_AR_CHAR_RE = re.compile(r"[\u0600-\u06FF]")
_PLAY_LOCK = threading.Lock()
_ACTIVE_PROC: subprocess.Popen | None = None

_AR_APP_SPOKEN: dict[str, str] = {
    "firefox": "فايرفوكس",
    "terminal": "الترمينال",
    "calculator": "الآلة الحاسبة",
    "gedit": "المفكرة",
    "nautilus": "مدير الملفات",
    "vlc": "مشغل الفيديو",
    "settings": "الإعدادات",
    "system-monitor": "مراقب النظام",
    "calendar": "التقويم",
    "cheese": "الكاميرا",
    "libreoffice": "ليبر أوفيس",
    "writer": "الرايتر",
    "calc": "الإكسل",
    "impress": "البرزنتيشن",
}


def load_elevenlabs_config() -> dict[str, str]:
    """Load ElevenLabs settings from env vars or ~/.config/voice-linux-assistant/elevenlabs.json."""
    cfg: dict[str, Any] = {}
    try:
        if CONFIG_PATH.is_file():
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                cfg.update(data)
    except Exception:
        pass

    api_key = str(os.environ.get("ELEVENLABS_API_KEY") or cfg.get("api_key") or "").strip()
    voice_id = str(os.environ.get("ELEVENLABS_VOICE_ID") or cfg.get("voice_id") or DEFAULT_ELEVENLABS_VOICE_ID).strip()
    voice_id_ar = str(os.environ.get("ELEVENLABS_VOICE_ID_AR") or cfg.get("voice_id_ar") or voice_id).strip()
    model_id = str(os.environ.get("ELEVENLABS_MODEL_ID") or cfg.get("model_id") or DEFAULT_ELEVENLABS_MODEL_ID).strip()
    return {
        "api_key": api_key,
        "voice_id": voice_id,
        "voice_id_ar": voice_id_ar,
        "model_id": model_id,
    }


def save_elevenlabs_config(api_key: str, voice_id: str = DEFAULT_ELEVENLABS_VOICE_ID, model_id: str = DEFAULT_ELEVENLABS_MODEL_ID) -> Path:
    """Save ElevenLabs credentials locally under ~/.config (permissions 0600, never inside repo)."""
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "api_key": api_key.strip(),
        "voice_id": (voice_id or DEFAULT_ELEVENLABS_VOICE_ID).strip(),
        "model_id": (model_id or DEFAULT_ELEVENLABS_MODEL_ID).strip(),
    }
    CONFIG_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    try:
        os.chmod(CONFIG_PATH, 0o600)
    except OSError:
        pass
    return CONFIG_PATH


def active_voice_provider() -> str:
    """Return the highest-priority human voice provider currently configured."""
    if load_elevenlabs_config()["api_key"]:
        return "elevenlabs"
    try:
        import importlib.util
        if importlib.util.find_spec("edge_tts") is not None:
            return "neural_edge"
    except Exception:
        pass
    return "offline_espeak"


def build_spoken_reply(data: dict[str, Any]) -> tuple[str, bool]:
    """
    Build a concise, natural human-sounding reply string for a command result.
    Returns (reply_text, is_arabic).
    """
    status = str(data.get("status") or "failed")
    raw_text = str(data.get("text") or "").strip()
    intent = str(data.get("intent") or "unknown")
    entities = data.get("entities") if isinstance(data.get("entities"), dict) else {}
    output = str(entities.get("output") or "").strip()
    is_ar = bool(_AR_CHAR_RE.search(raw_text))

    if is_ar:
        if status == "executed":
            if intent == "open_app":
                site = str(entities.get("site") or "").lower()
                url = str(entities.get("url") or "").lower()
                query = str(entities.get("query") or "").strip()
                app = str(entities.get("app_name") or "").lower()
                if query:
                    target = "يوتيوب" if "youtube" in site else "جوجل"
                    return f"تمام، ببحثلك في {target}.", True
                if "youtube" in url:
                    return "تمام، فتحتلك يوتيوب.", True
                if "google" in url:
                    return "تمام، فتحت جوجل.", True
                if "github" in url:
                    return "تمام، فتحت جيت هاب.", True
                ar_app = _AR_APP_SPOKEN.get(app, app or "التطبيق")
                return f"تمام، فتحت {ar_app}.", True
            if intent == "close_app":
                app = str(entities.get("app_name") or "").lower()
                ar_app = _AR_APP_SPOKEN.get(app, "التطبيق")
                return f"تمام، قفلت {ar_app}.", True
            if intent == "create_file":
                return "تمام، عملت الملف وحفظته.", True
            if intent == "create_folder":
                return "تمام، عملت الفولدر.", True
            if intent == "read_file":
                return "تمام، عرضت محتوى الملف قدامك.", True
            if intent == "volume_up":
                return "تمام، عليت الصوت.", True
            if intent == "volume_down":
                return "تمام، وطيت الصوت.", True
            if intent == "adjust_volume":
                act = str(entities.get("action") or "").lower()
                if act == "mute":
                    return "تمام، كتمت الصوت.", True
                if act == "unmute":
                    return "تمام، رجعت الصوت.", True
                val = entities.get("value")
                if val is not None:
                    return f"تمام، ظبطت الصوت على {val} في المية.", True
            if intent == "screenshot":
                return "تمام، أخدت صورة للشاشة.", True
            if intent == "show_time":
                m_t = re.search(r"(\d{1,2}:\d{2})", output)
                if m_t:
                    return f"الساعة دلوقتي {m_t.group(1)}.", True
                return "الساعة قدامك على الشاشة.", True
            if intent == "disk_usage":
                return "مساحة الهارد قدامك على الشاشة.", True
            if intent == "memory_usage":
                return "استهلاك الرامات قدامك على الشاشة.", True
            return "تمام، نفذت الأمر.", True
        if status == "blocked_security":
            return "تحذير أمني، الأمر ده محظور عشان حماية الجهاز.", True
        if status == "needs_confirmation":
            return "الأمر ده حساس، محتاج تأكيدك الأول.", True
        if status == "cancelled":
            return "تمام، ألغيت الأمر.", True
        return "معلش ما فهمتش الأمر ده، جرب تقوله تاني.", True

    # Natural English replies
    if status == "executed":
        if intent == "open_app":
            query = str(entities.get("query") or "").strip()
            site = str(entities.get("site") or "Google").capitalize()
            url = str(entities.get("url") or "").lower()
            app = str(entities.get("app_name") or "application")
            if query:
                return f"Searching {site} for {query[:40]}.", False
            if "youtube" in url:
                return "Opening YouTube.", False
            if "github" in url:
                return "Opening GitHub.", False
            if "google" in url:
                return "Opening Google.", False
            return f"Opened {app}.", False
        if intent == "close_app":
            return f"Closed {entities.get('app_name', 'application')}.", False
        if intent == "create_file":
            return "Done, I created and saved the file.", False
        if intent == "create_folder":
            return "Folder created.", False
        if intent == "volume_up":
            return "Volume increased.", False
        if intent == "volume_down":
            return "Volume lowered.", False
        if intent == "adjust_volume":
            act = str(entities.get("action") or "").lower()
            if act == "mute":
                return "Audio muted.", False
            if act == "unmute":
                return "Audio unmuted.", False
            val = entities.get("value")
            if val is not None:
                return f"Volume set to {val} percent.", False
        if intent == "screenshot":
            return "Screenshot captured.", False
        if intent == "show_time":
            m_t = re.search(r"(\d{1,2}:\d{2})", output)
            if m_t:
                return f"It is {m_t.group(1)}.", False
            return "Here is the current time.", False
        return "Done.", False
    if status == "blocked_security":
        return "Blocked by OS security for your protection.", False
    if status == "needs_confirmation":
        return "This action is protected. Please confirm.", False
    if status == "cancelled":
        return "Cancelled.", False
    return "Sorry, I didn't catch that. Please try again.", False


def _cache_path_for(provider: str, voice: str, text: str) -> Path:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(f"{provider}|{voice}|{text}".encode("utf-8")).hexdigest()[:24]
    return CACHE_DIR / f"{provider}_{key}.mp3"


def _offline_only_enabled() -> bool:
    return str(os.environ.get("VOICE_OFFLINE_ONLY") or "").strip().lower() in ("1", "true", "yes", "on")


def _has_mp3_player() -> bool:
    """Return True if at least one quiet CLI MP3 player is installed."""
    return any(shutil.which(b) for b in ("ffplay", "mpg123", "cvlc", "gst-play-1.0"))


def _synthesize_elevenlabs(text: str, is_arabic: bool) -> Path | None:
    cfg = load_elevenlabs_config()
    api_key = cfg["api_key"]
    if not api_key:
        return None
    voice_id = cfg["voice_id_ar"] if is_arabic else cfg["voice_id"]
    model_id = cfg["model_id"]
    cached = _cache_path_for("elevenlabs", f"{voice_id}_{model_id}", text)
    if cached.is_file() and cached.stat().st_size > 512:
        return cached
    if _offline_only_enabled():
        return None

    url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}?output_format=mp3_44100_128"
    body = json.dumps({
        "text": text,
        "model_id": model_id,
        "voice_settings": {
            "stability": 0.48,
            "similarity_boost": 0.78,
            "style": 0.25,
            "use_speaker_boost": True,
        },
    }).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "xi-api-key": api_key,
            "Content-Type": "application/json",
            "Accept": "audio/mpeg",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=4.0) as resp:
            audio_bytes = resp.read()
        if len(audio_bytes) > 512:
            cached.write_bytes(audio_bytes)
            return cached
    except Exception:
        return None
    return None


def _synthesize_edge_neural(text: str, is_arabic: bool) -> Path | None:
    voice = DEFAULT_EDGE_VOICE_AR if is_arabic else DEFAULT_EDGE_VOICE_EN
    cached = _cache_path_for("edge", voice, text)
    if cached.is_file() and cached.stat().st_size > 512:
        return cached
    if _offline_only_enabled():
        return None
    try:
        import edge_tts

        async def _save() -> None:
            comm = edge_tts.Communicate(text=text, voice=voice, rate="+5%")
            await asyncio.wait_for(comm.save(str(cached)), timeout=4.5)

        asyncio.run(_save())
        if cached.is_file() and cached.stat().st_size > 512:
            return cached
    except Exception:
        cached.unlink(missing_ok=True)
        return None
    return None


def _play_audio_file(audio_path: Path, blocking: bool = False) -> bool:
    """Play an MP3/WAV file quietly via ffplay, mpg123, or gst-play-1.0 (shell=False)."""
    global _ACTIVE_PROC
    players = (
        ("ffplay", ["-nodisp", "-autoexit", "-loglevel", "quiet", str(audio_path)]),
        ("mpg123", ["-q", str(audio_path)]),
        ("cvlc", ["--play-and-exit", "--intf", "dummy", str(audio_path)]),
        ("gst-play-1.0", ["--quiet", str(audio_path)]),
    )
    cmd: list[str] | None = None
    for binary, args in players:
        path = shutil.which(binary)
        if path:
            cmd = [path, *args]
            break
    if cmd is None:
        return False

    with _PLAY_LOCK:
        if _ACTIVE_PROC is not None and _ACTIVE_PROC.poll() is None:
            try:
                _ACTIVE_PROC.terminate()
            except Exception:
                pass
        try:
            proc = subprocess.Popen(
                cmd,
                shell=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            _ACTIVE_PROC = proc
        except Exception:
            return False

    if blocking:
        try:
            proc.wait(timeout=10.0)
        except Exception:
            try:
                proc.terminate()
            except Exception:
                pass
    return True


def _speak_espeak_fallback(text: str, is_arabic: bool, blocking: bool = False) -> bool:
    candidates = (
        (("espeak-ng", ["-v", "ar", "-s", "150", text]), ("espeak", ["-v", "ar", "-s", "150", text]))
        if is_arabic
        else (("spd-say", ["-w", text] if blocking else [text]), ("espeak-ng", ["-s", "160", text]), ("espeak", ["-s", "160", text]))
    )
    for binary, args in candidates:
        path = shutil.which(binary)
        if path:
            try:
                if blocking:
                    subprocess.run([path, *args], shell=False, check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8.0)
                else:
                    subprocess.Popen([path, *args], shell=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return True
            except Exception:
                continue
    return False


def stop_human_reply() -> None:
    """Stop any currently playing TTS audio subprocess immediately."""
    global _ACTIVE_PROC
    with _PLAY_LOCK:
        if _ACTIVE_PROC is not None and _ACTIVE_PROC.poll() is None:
            try:
                _ACTIVE_PROC.terminate()
            except Exception:
                pass
        _ACTIVE_PROC = None


def speak_human_reply(text: str, *, is_arabic: bool | None = None, blocking: bool = False, hold_mic_lock: bool = True) -> bool:
    """
    Speak a reply in the most human voice available:
    ElevenLabs (if configured) -> Neural Egyptian/English Edge-TTS -> Offline espeak-ng.
    When hold_mic_lock=True, holds the wake-daemon busy flag during playback so Liny never hears herself.
    """
    clean = " ".join(str(text or "").split())[:200]
    if not clean:
        return False
    ar = bool(_AR_CHAR_RE.search(clean)) if is_arabic is None else bool(is_arabic)

    def _run() -> bool:
        if hold_mic_lock:
            try:
                from execution.wake_daemon import set_gui_busy_flag
                set_gui_busy_flag(True)
            except Exception:
                pass
        try:
            mp3 = None
            if _has_mp3_player():
                mp3 = _synthesize_elevenlabs(clean, ar)
                if mp3 is None:
                    mp3 = _synthesize_edge_neural(clean, ar)
            if mp3 is not None and _play_audio_file(mp3, blocking=True):
                return True
            return _speak_espeak_fallback(clean, ar, blocking=True)
        finally:
            if hold_mic_lock:
                try:
                    import time
                    time.sleep(0.25)
                    from execution.wake_daemon import set_gui_busy_flag
                    set_gui_busy_flag(False)
                except Exception:
                    pass

    if blocking:
        return _run()
    threading.Thread(target=_run, daemon=True).start()
    return True
