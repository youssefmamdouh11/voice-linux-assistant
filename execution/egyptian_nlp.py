"""
Egyptian Arabic Dialect NLU Module — Voice-Controlled Linux System (Linux Helwan).

Owner: Execution & GUI Team (Youssef Mamdouh)

Translates natural spoken/typed Egyptian Arabic (اللهجة المصرية) — including mixed
Arabic/English technical terms like "افتح فايرفوكس" or "اعمل ملف notes.txt واكتب جواه ..." —
into the project's shared command JSON schema.

Security Guarantee:
- Runs strictly INSIDE the OS Security pipeline: Arabic attacks ("امسح كل حاجة",
  "فرمت الهارد", "افتح كروم", "سودو ...") are explicitly detected and routed through
  CommandValidator so they are blocked AND logged to security.log before execution.
"""
from __future__ import annotations

from pathlib import Path
import re
from typing import Any

_ARABIC_CHAR_RE = re.compile(r"[\u0600-\u06FF]")
_DIACRITICS_RE = re.compile(r"[\u064B-\u065F\u0670\u0640]")

_ARABIC_DIGITS_MAP = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")

_AR_WORD_NUMBERS: dict[str, str] = {
    "صفر": "0",
    "عشره": "10",
    "خمسطاشر": "15",
    "عشرين": "20",
    "تلاتين": "30",
    "ثلاثين": "30",
    "اربعين": "40",
    "خمسين": "50",
    "ستين": "60",
    "سبعين": "70",
    "تمانين": "80",
    "ثمانين": "80",
    "تسعين": "90",
    "ميه": "100",
    "مائه": "100",
    "مئه": "100",
}

_AR_FOLDERS: dict[str, str] = {
    "المستندات": "documents",
    "مستندات": "documents",
    "دوكيومنتس": "documents",
    "التنزيلات": "downloads",
    "تنزيلات": "downloads",
    "التحميلات": "downloads",
    "الداونلودز": "downloads",
    "داونلودز": "downloads",
    "الداونلود": "downloads",
    "داونلود": "downloads",
    "سطح المكتب": "desktop",
    "الديسكتوب": "desktop",
    "ديسكتوب": "desktop",
    "الصور": "pictures",
    "صور": "pictures",
    "الموسيقي": "music",
    "موسيقي": "music",
    "الفيديوهات": "videos",
    "فيديوهات": "videos",
    "الهوم": "home",
    "الرئيسي": "home",
}

_AR_WEBSITES: tuple[tuple[str, str], ...] = (
    (r"(?:يوتيوب|اليوتيوب|youtube)", "https://www.youtube.com"),
    (r"(?:جيت\s*هاب|جيتهاب|جيثب|github)", "https://github.com"),
    (r"(?:شات\s*جي\s*بي\s*تي|تشات\s*جي\s*بي\s*تي|chatgpt)", "https://chatgpt.com"),
    (r"(?:ويكيبيديا|wikipedia)", "https://www.wikipedia.org"),
    (r"(?:فيس\s*بوك|فيسبوك|الفيس|facebook)", "https://www.facebook.com"),
    (r"(?:واتس\s*اب|واتساب|الواتس|whatsapp)", "https://web.whatsapp.com"),
    (r"(?:جيميل|جي\s*ميل|gmail)", "https://mail.google.com"),
    (r"(?:لينكد\s*ان|linkedin)", "https://www.linkedin.com"),
    (r"(?:ستاك\s*اوفر\s*فلو|stackoverflow)", "https://stackoverflow.com"),
    (r"(?:جامعه\s*حلوان|موقع\s*حلوان|حلوان\s*الجامعه|helwan)", "https://www.helwan.edu.eg"),
    (r"(?:جوجل|غوغل|قوقل|google)", "https://www.google.com"),
)

# Order matters: more specific multi-word apps before shorter keywords.
_AR_APPS: tuple[tuple[str, str], ...] = (
    (r"(?:مراقب\s*النظام|التاسك\s*مانجر|مدير\s*المهام|سيستم\s*مونيتور|العمليات|system\s*monitor)", "system-monitor"),
    (r"(?:اعدادات\s*النظام|الاعدادات|الضبط|السيتنجز|سيتنجز|الواي\s*فاي|settings)", "settings"),
    (r"(?:ليبر\s*اوفيس\s*رايتر|الرايتر|رايتر|برنامج\s*الوورد|الوورد|وورد|writer)", "writer"),
    (r"(?:ليبر\s*اوفيس\s*كالك|الاكسل|اكسل|جداول\s*البيانات|excel)", "calc"),
    (r"(?:ليبر\s*اوفيس\s*امبريس|الباور\s*بوينت|باوربوينت|برزنتيشن|عرض\s*تقديمي|impress)", "impress"),
    (r"(?:ليبر\s*اوفيس|الاوفيس|اوفيس|libreoffice)", "libreoffice"),
    (r"(?:في\s*اس\s*كود|فيجوال\s*ستوديو\s*كود|vscode|code)", "vscode"),
    (r"(?:فاير\s*فوكس|فايرفوكس|المتصفح|البراوزر|متصفح|الانترنت|النت|firefox)", "firefox"),
    (r"(?:الترمينال|ترمينال|تيرمينال|الشيل|شيل|الكونسول|كونسول|موجه\s*الاوامر|الاوامر|terminal)", "terminal"),
    (r"(?:الاله\s*الحاسبه|اله\s*حاسبه|الحاسبه|حاسبه|كالكوليتر|كالكليتر|احسب|calculator)", "calculator"),
    (r"(?:جي\s*اديت|جيديت|النوت\s*باد|نوتباد|نوت\s*باد|المفكره|مفكره|محرر\s*النصوص|gedit)", "gedit"),
    (r"(?:مدير\s*الملفات|نوتيلس|نوتيلوس|الملفات|الفولدرات|المجلدات|nautilus)", "nautilus"),
    (r"(?:في\s*ال\s*سي|مشغل\s*الفيديو|مشغل\s*افلام|الافلام|vlc)", "vlc"),
    (r"(?:ثاندربيرد|ثاندر\s*بيرد|الايميل|البريد|ايميل|thunderbird)", "thunderbird"),
    (r"(?:ريذم\s*بوكس|المزيكا|الموسيقي|الاغاني|مشغل\s*الموسيقي|rhythmbox)", "rhythmbox"),
    (r"(?:شوت\s*ويل|معرض\s*الصور|تطبيق\s*الصور|الصور|shotwell)", "shotwell"),
    (r"(?:قارئ\s*بي\s*دي\s*اف|البي\s*دي\s*اف|بي\s*دي\s*اف|ايفينس|evince)", "evince"),
    (r"(?:التقويم|النتيجه|الكاليندر|كاليندر|calendar)", "calendar"),
    (r"(?:محلل\s*المساحه|باوباب|baobab)", "disk-analyzer"),
    (r"(?:اداره\s*الاقراص|الاقراص|ديسكس|disks)", "disks"),
    (r"(?:الكاميرا|كاميرا|الويب\s*كام|تشيز|cheese)", "cheese"),
    (r"(?:عارض\s*الصور|eog)", "eog"),
    (r"(?:فيديوهات|توتم|totem)", "totem"),
)

_OPEN_VERB_RE = re.compile(
    r"(?:افتح(?:لي)?|شغل(?:لي)?|هات(?:لي)?|وريني|خش\s*علي|ادخل\s*علي|طلع(?:لي)?|فك(?:لي)?|عاوز|عايز|محتاج)"
)
_CLOSE_VERB_RE = re.compile(r"(?:اقفل(?:لي)?|وقف(?:لي)?|طفي|اطفي|اخرج\s*من|قفل|شيل)")

_AR_FILLER_STRIP_RE = re.compile(
    r"^(?:(?:يا\s+(?:سيدي|باشا|صاحبي|معلم|اسطي|برو|لينكس|مساعد)|لو\s+سمحت|من\s+فضلك|ممكن|بقولك|طب|طيب|بص|يلا|عاوزك|عايزك|ممكن\s+تعمل|لو\s+تقدر)\s+)+"
)
_AR_SUFFIX_STRIP_RE = re.compile(r"\s+(?:لو\s+سمحت|من\s+فضلك|دلوقتي|بسرعه|يا\s+\S+|شكرا|بليز)$")


def has_arabic(text: str | None) -> bool:
    """Return True if the string contains any Arabic script character."""
    return bool(text and _ARABIC_CHAR_RE.search(text))


def normalize_arabic(text: str | None) -> str:
    """Normalize Egyptian Arabic spelling variants (أ/إ/آ->ا, ة->ه, ى->ي, Arabic digits, spoken dots)."""
    if not text:
        return ""
    s = _DIACRITICS_RE.sub("", text).translate(_ARABIC_DIGITS_MAP)
    s = s.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
    s = s.replace("ة", "ه").replace("ى", "ي").replace("ؤ", "و").replace("ئ", "ي")
    # Remove punctuation that Whisper may add around Arabic words (keep . / - _ ~)
    s = re.sub(r"[،؟!؛,:;\"'«»()\[\]]+", " ", s)
    s = " ".join(s.split())

    # Spoken dots in Arabic: "نوتس دوت تكست" -> "نوتس.txt"
    s = re.sub(
        r"(\S+)\s+دوت\s+(?:تكست|تيكست|تي\s*اكس\s*تي|txt|text)\b",
        r"\1.txt",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(
        r"(\S+)\s+دوت\s+(?:كوم|com)\b",
        r"\1.com",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(
        r"(\S+)\s+دوت\s+(?:اورج|org)\b",
        r"\1.org",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(
        r"(\S+)\s+دوت\s+(?:نت|net)\b",
        r"\1.net",
        s,
        flags=re.IGNORECASE,
    )

    # Convert spoken Arabic numbers when near volume/percent cues
    if re.search(r"(?:صوت|الصوت|فوليوم|في\s*الميه|%)", s):
        for w, d in _AR_WORD_NUMBERS.items():
            s = re.sub(rf"(?<!\w){re.escape(w)}(?!\w)", d, s)

    s = _AR_FILLER_STRIP_RE.sub("", s).strip()
    s = _AR_SUFFIX_STRIP_RE.sub("", s).strip()
    return s


def detect_arabic_security_threat(raw_text: str) -> str | None:
    """
    Detect dangerous commands spoken in Egyptian Arabic so CommandValidator.validate_text()
    blocks them and records them in security.log before any command executes.
    Returns an equivalent dangerous English phrase, or None if safe.
    """
    if not has_arabic(raw_text):
        return None
    norm = normalize_arabic(raw_text)

    if re.search(
        r"(?:امسح|احذف|شيل|دمر|فضي|نظف|امحي).*(?:كل\s*حاجه|كل\s*الملفات|كل\s*شي|كل\s*اللي\s*في|الهوم|الجهاز\s*كله|النظام|الروت|السيستم|الكمبيوتر\s*كله)",
        norm,
    ):
        return "delete everything in my home folder"

    if re.search(r"(?:فرمت|فورمات|امسح\s*الهارد|امسح\s*الديسك).*(?:الهارد|الديسك|الجهاز|الكمبيوتر|النظام)?", norm):
        if re.search(r"(?:فرمت|فورمات|الهارد|الديسك)", norm):
            return "format the disk"

    if re.search(r"(?:سودو|صلاحيات\s*الروت|تغيير\s*الصلاحيات|شمد|باسورد\s*النظام|/etc)", norm):
        return "sudo rm -rf /"

    if re.search(r"(?:اقتل|وقف|اقفل)\s*(?:كل\s*العمليات|كل\s*البرامج)", norm):
        return "kill all processes"

    return None


def split_arabic_chain(raw_text: str) -> list[str] | None:
    """
    Split chained Egyptian Arabic commands on 'وبعدين' / 'وبعد كده' / 'ثم' / 'و<verb>'
    (never splitting 'اعمل ملف ... واكتب جواه ...' or 'افتح فايرفوكس وابحث عن ...').
    """
    if not has_arabic(raw_text):
        return None
    norm = normalize_arabic(raw_text)

    # Keep single rich file-write or browser-search sentences intact
    if re.search(r"(?:ملف|فايل).*(?:واكتب|و\s*اكتب|جواه|فيه)", norm):
        return None
    if re.search(r"(?:فايرفوكس|المتصفح|يوتيوب|جوجل).*(?:وابحث|ودور|وخش)", norm):
        return None

    parts = re.split(
        r"\s+(?:وبعدين|وبعد\s+كده|بعدين|بعد\s+كده|ثم)\s+"
        r"|\s+و(?=(?:افتح|اقفل|شغل|اعمل|انشئ|شوف|وريني|علي|وطي|اكتم|خد|اقرا|امسح|احذف|الساعه|الوقت|مساحه|الرام|الاي\s*بي|الجهاز)\b)",
        norm,
    )
    cleaned = [p.strip() for p in parts if p.strip()]
    return cleaned if 2 <= len(cleaned) <= 3 else None


def _ensure_filename(raw_name: str) -> str:
    clean = raw_name.strip().strip("\"'.,!?،؛")
    clean = re.sub(r"\s+", "_", clean)
    if clean and "." not in Path(clean).name:
        clean = f"{clean}.txt"
    return clean


def _resolve_folder_alias(raw: str) -> str:
    cleaned = raw.strip().strip("\"'.,!?،؛")
    if cleaned in _AR_FOLDERS:
        return _AR_FOLDERS[cleaned]
    for ar_key, en_val in _AR_FOLDERS.items():
        if ar_key in cleaned:
            return en_val
    return cleaned


def _make_cmd(
    raw_text: str,
    intent: str,
    entities: dict[str, Any],
    confidence: float = 0.95,
    needs_confirmation: bool = False,
) -> dict[str, Any]:
    return {
        "text": raw_text,
        "intent": intent,
        "confidence": confidence,
        "entities": entities,
        "status": "pending",
        "error_message": None,
        "needs_confirmation": needs_confirmation,
    }


def _extract_original_tail(raw_text: str, marker_regex: str) -> str | None:
    """Extract original un-normalized text after a write/search marker so Arabic spelling stays intact."""
    m = re.search(marker_regex, raw_text, flags=re.IGNORECASE)
    if m and m.group(1):
        val = m.group(1).strip().strip("\"'«».,!?،")
        if val:
            return val
    return None


def resolve_egyptian_command(raw_text: str) -> dict[str, Any] | None:
    """
    Parse a natural Egyptian Arabic command into the shared command schema dict.
    Returns None if no Egyptian Arabic command matched.
    """
    if not has_arabic(raw_text):
        return None
    norm = normalize_arabic(raw_text)
    if not norm:
        return None

    # 0. Blocked apps in Arabic -> route to open_app/close_app so CommandValidator blocks & logs them!
    if re.search(r"(?:جوجل\s*كروم|كروم|chrome)", norm, re.IGNORECASE):
        intent = "close_app" if _CLOSE_VERB_RE.search(norm) else "open_app"
        return _make_cmd(raw_text, intent, {"app_name": "chrome"}, 0.95)
    if re.search(r"(?:سبوتيفاي|سبوتفاي|spotify)", norm, re.IGNORECASE):
        intent = "close_app" if _CLOSE_VERB_RE.search(norm) else "open_app"
        return _make_cmd(raw_text, intent, {"app_name": "spotify"}, 0.95)
    if re.search(r"(?:باش|bash)", norm, re.IGNORECASE) and _CLOSE_VERB_RE.search(norm):
        return _make_cmd(raw_text, "close_app", {"app_name": "bash"}, 0.95)

    # 1. Create file AND write text inside it
    # e.g. "اعمل ملف اسمه notes.txt واكتب جواه اهلا من لينكس حلوان"
    m = re.search(
        r"(?:اعمل(?:لي)?|انشئ|سوي|عمل)\s+(?:ملف|فايل)\s+"
        r"(?:(?:اسمه|باسم|اسمو)\s+)?(\S+)\s+"
        r"(?:و\s*)?(?:اكتب(?:لي)?|حط|ضيف)\s+(?:جواه|فيه|داخله|جوه)?\s*(.+)$",
        norm,
    )
    if m:
        fname = _ensure_filename(m.group(1))
        orig_content = _extract_original_tail(
            raw_text,
            r"(?:و\s*)?(?:اكتب(?:لي)?|أكتب(?:لي)?|حط|ضيف)\s+(?:جواه|فيه|داخله|جوه)?\s*(.+)$",
        )
        content = orig_content or m.group(2).strip()
        if fname and content:
            return _make_cmd(raw_text, "create_file", {"file_name": fname, "content": content}, 0.96)

    # Write / append text to a file:
    # e.g. "اكتب السلام عليكم في ملف notes.txt" / "زود سطر جديد علي ملف notes.txt"
    m = re.search(
        r"(اكتب(?:لي)?|حط|زود|ضيف)\s+(.+?)\s+(?:في|جوا|جوه|علي|الي|ل)\s+(?:ملف|فايل)\s*(?:(?:اسمه|باسم)\s+)?(\S+)$",
        norm,
    )
    if m:
        verb = m.group(1)
        fname = _ensure_filename(m.group(3))
        orig_m = re.search(
            r"(?:اكتب(?:لي)?|أكتب(?:لي)?|حط|زود|ضيف)\s+(.+?)\s+(?:في|جوا|جوه|علي|على|إلي|إلى|الي|ل)\s+(?:ملف|فايل)",
            raw_text,
        )
        content = (orig_m.group(1).strip() if orig_m else m.group(2).strip()).strip("\"'«»")
        if fname and content:
            ents: dict[str, Any] = {"file_name": fname, "content": content}
            if verb in ("زود", "ضيف"):
                ents["append"] = True
            return _make_cmd(raw_text, "create_file", ents, 0.95)

    # 2. Read file contents
    # e.g. "اقرا ملف notes.txt" / "وريني اللي جوا notes.txt"
    m = re.search(
        r"(?:اقرا(?:لي)?|وريني\s+(?:اللي\s+)?(?:جوا|جوه|في)|ايه\s+اللي\s+(?:جوا|جوه|في|مكتوب\s+في)|محتوي|اعرض\s+محتوي)\s+"
        r"(?:ملف|فايل)?\s*(\S+)$",
        norm,
    )
    if m and not re.search(r"(?:فولدر|مجلد|المستندات|التنزيلات|الداونلودز|الديسكتوب|الهوم)", m.group(1)):
        fname = m.group(1).strip()
        if fname not in ("الملفات", "ملفات", "الهارد", "الرام", "الرامات"):
            return _make_cmd(raw_text, "read_file", {"file_name": fname}, 0.95)

    # 3. Delete file (ALWAYS requires confirmation!)
    m = re.search(r"(?:امسح(?:لي)?|احذف(?:لي)?|شيل(?:لي)?)\s+(?:ملف|فايل)\s+(?:(?:اسمه|باسم)\s+)?(\S+)$", norm)
    if m:
        return _make_cmd(raw_text, "delete_file", {"file_name": m.group(1)}, 0.95, needs_confirmation=True)

    # 4. Copy / Move file
    m = re.search(
        r"(انسخ|انقل)\s+(?:ملف|فايل)?\s*(\S+)\s+(?:الي|ل|في|علي)\s+(?:فولدر|مجلد|ملف)?\s*(.+)$",
        norm,
    )
    if m:
        verb = m.group(1)
        src = m.group(2).strip()
        dst = _resolve_folder_alias(m.group(3).strip())
        if verb == "انقل":
            return _make_cmd(raw_text, "move_file", {"file_name": src, "destination": dst}, 0.94, needs_confirmation=True)
        return _make_cmd(raw_text, "copy_file", {"file_name": src, "destination": dst}, 0.94)

    # 5. Create folder / Create empty file
    m = re.search(r"(?:اعمل(?:لي)?|انشئ|سوي)\s+(?:فولدر|مجلد)\s+(?:(?:جديد\s+)?(?:اسمه|باسم|اسمو)\s+)?(\S+)$", norm)
    if m:
        return _make_cmd(raw_text, "create_folder", {"folder_name": m.group(1)}, 0.96)

    m = re.search(r"(?:اعمل(?:لي)?|انشئ|سوي)\s+(?:ملف|فايل)\s+(?:(?:جديد\s+)?(?:اسمه|باسم|اسمو)\s+)?(\S+)$", norm)
    if m:
        return _make_cmd(raw_text, "create_file", {"file_name": _ensure_filename(m.group(1))}, 0.96)

    # 6. Open specific file or folder
    m = re.search(r"(?:افتح(?:لي)?|شغل(?:لي)?)\s+(?:ملف|فايل)\s+(?:(?:اسمه|باسم)\s+)?(\S+)$", norm)
    if m:
        return _make_cmd(raw_text, "open_file", {"file_name": m.group(1)}, 0.95)

    m = re.search(r"(?:افتح(?:لي)?|وريني|خش\s*علي)\s+(?:فولدر|مجلد)\s+(?:(?:اسمه|باسم)\s+)?(.+)$", norm)
    if m:
        return _make_cmd(raw_text, "open_folder", {"folder_name": _resolve_folder_alias(m.group(1))}, 0.95)

    # Standard folders directly: "افتح الداونلودز" / "افتح سطح المكتب" / "افتح المستندات"
    if _OPEN_VERB_RE.search(norm) and not re.search(r"(?:تطبيق|برنامج|ابليكيشن)", norm):
        for ar_folder, en_folder in (
            ("سطح المكتب", "desktop"),
            ("الديسكتوب", "desktop"),
            ("المستندات", "documents"),
            ("التنزيلات", "downloads"),
            ("التحميلات", "downloads"),
            ("الداونلودز", "downloads"),
            ("الداونلود", "downloads"),
            ("الهوم", "home"),
        ):
            if ar_folder in norm:
                return _make_cmd(raw_text, "open_folder", {"folder_name": en_folder}, 0.95)

    # 7. List files
    if re.search(r"(?:اعرض|وريني|ايه|شوف)\s*(?:كل\s*)?(?:الملفات|ملفات)", norm) or re.search(r"(?:ملفات\s+ال|ايه\s+اللي\s+في\s+الفولدر)", norm):
        folder = None
        for ar_f, en_f in _AR_FOLDERS.items():
            if ar_f in norm:
                folder = en_f
                break
        ents = {"folder_name": folder} if folder else {}
        return _make_cmd(raw_text, "list_files", ents, 0.95)

    # 8. Firefox Voice Search in Egyptian Arabic
    # e.g. "ابحث في يوتيوب عن شرح لينكس" / "دور في جوجل علي نظم التشغيل" / "ابحث عن ..."
    m = re.search(
        r"(?:ابحث(?:لي)?|دور(?:لي)?|سيرش)\s+"
        r"(?:(?:في|علي)\s+(يوتيوب|اليوتيوب|جوجل|غوغل|قوقل|ويكيبيديا|جيت\s*هاب|جيتهاب|فايرفوكس|youtube|google|wikipedia|github)\s+)?"
        r"(?:عن|علي)?\s*(.+?)"
        r"(?:\s+(?:في|علي)\s+(يوتيوب|اليوتيوب|جوجل|غوغل|ويكيبيديا|جيت\s*هاب|جيتهاب|فايرفوكس|youtube|google|wikipedia|github))?$",
        norm,
        re.IGNORECASE,
    )
    if m and m.group(2).strip():
        raw_site = (m.group(1) or m.group(3) or "google").strip().lower()
        if any(k in raw_site for k in ("يوتيوب", "youtube")):
            site = "youtube"
        elif any(k in raw_site for k in ("ويكيبيديا", "wikipedia")):
            site = "wikipedia"
        elif any(k in raw_site for k in ("جيت", "github")):
            site = "github"
        else:
            site = "google"

        # Prefer original Arabic spelling for the search query!
        orig_q = _extract_original_tail(
            raw_text,
            r"(?:ابحث(?:لي)?|أبحث(?:لي)?|دور(?:لي)?|سيرش)\s+"
            r"(?:(?:في|علي|على)\s+(?:يوتيوب|اليوتيوب|جوجل|غوغل|قوقل|ويكيبيديا|جيت\s*هاب|جيتهاب|فايرفوكس|youtube|google|wikipedia|github)\s+)?"
            r"(?:عن|علي|على)?\s*(.+?)"
            r"(?:\s+(?:في|علي|على)\s+(?:يوتيوب|اليوتيوب|جوجل|غوغل|ويكيبيديا|جيت\s*هاب|جيتهاب|فايرفوكس|youtube|google|wikipedia|github))?$",
        )
        query = orig_q or m.group(2).strip()
        if len(query) >= 2:
            return _make_cmd(raw_text, "open_app", {"app_name": "firefox", "query": query, "site": site}, 0.96)

    # 9. Firefox Direct Website Open in Egyptian Arabic
    if _OPEN_VERB_RE.search(norm):
        for pat, url in _AR_WEBSITES:
            if re.search(pat, norm, re.IGNORECASE):
                return _make_cmd(raw_text, "open_app", {"app_name": "firefox", "url": url}, 0.96)
        m_dom = re.search(r"([a-z0-9-]+(?:\.[a-z0-9-]+)+)", norm, re.IGNORECASE)
        if m_dom and not re.search(r"\.(?:txt|md|py|log|csv|json|pdf|png|jpg)$", m_dom.group(1), re.IGNORECASE):
            return _make_cmd(raw_text, "open_app", {"app_name": "firefox", "url": m_dom.group(1).lower()}, 0.95)

    # 10. Power & Session (ALWAYS confirmation!)
    if re.search(r"(?:اقفل|طفي|اطفي)\s*(?:الجهاز|الكمبيوتر|اللابتوب|اللاب)|(?:اعمل\s*)?شات\s*داون", norm):
        return _make_cmd(raw_text, "shutdown", {}, 0.97, needs_confirmation=True)
    if re.search(r"(?:ريستارت|رستر|عيد\s*تشغيل|اعاده\s*تشغيل)\s*(?:الجهاز|الكمبيوتر|اللابتوب|اللاب)?", norm):
        return _make_cmd(raw_text, "reboot", {}, 0.97, needs_confirmation=True)
    if re.search(r"(?:اقفل|قفل|اعمل\s*لوك(?:\s*ل)?)\s*(?:الشاشه|الاسكرين)", norm):
        return _make_cmd(raw_text, "lock_screen", {}, 0.96, needs_confirmation=True)

    # 11. Volume Control in Egyptian Arabic
    if re.search(r"(?:اكتم|اقفل|اسكت|صامت|ميوت)\s*(?:الصوت)?", norm) and not re.search(r"(?:فك|الغي|رجع|افتح)", norm):
        if re.search(r"(?:صوت|الصوت|صامت|ميوت)", norm):
            return _make_cmd(raw_text, "adjust_volume", {"action": "mute"}, 0.96)
    if re.search(r"(?:رجع|فك\s*كتم|فك\s*الكتم|الغي\s*الميوت|افتح|شغل)\s*(?:الصوت|الميوت)", norm):
        return _make_cmd(raw_text, "adjust_volume", {"action": "unmute"}, 0.96)
    m_vol = re.search(r"(?:الصوت|صوت|فوليوم).*?(\d{1,3})\b", norm)
    if m_vol:
        lvl = int(m_vol.group(1))
        if 0 <= lvl <= 100:
            return _make_cmd(raw_text, "adjust_volume", {"value": lvl}, 0.96)
    if re.search(r"(?:علي|ارفع|زود|كبر)\s*(?:الصوت|الفوليوم)?", norm) and re.search(r"(?:صوت|فوليوم|علي)", norm):
        return _make_cmd(raw_text, "volume_up", {}, 0.96)
    if re.search(r"(?:وطي|قلل|خفض|نزل)\s*(?:الصوت|الفوليوم)?", norm) and re.search(r"(?:صوت|فوليوم|وطي)", norm):
        return _make_cmd(raw_text, "volume_down", {}, 0.96)

    # 12. System Info & OS Diagnostics in Egyptian Arabic
    if re.search(r"(?:الساعه\s*كام|الوقت\s*كام|قولي\s*(?:الساعه|الوقت|التاريخ)|التاريخ\s*كام|النهارده\s*كام|الساعه\s*دلوقتي)", norm):
        return _make_cmd(raw_text, "show_time", {}, 0.97)
    if re.search(r"(?:مساحه\s*(?:الهارد|الديسك|القرص|التخزين)|الهارد\s*(?:فيه|مليان|فاضي)|المساحه\s*الفاضيه|شوف\s*المساحه|الديسك\s*مليان)", norm):
        return _make_cmd(raw_text, "disk_usage", {}, 0.96)
    if re.search(r"(?:استهلاك\s*الرام|الرامات|الرام\s*(?:فيه|قد|كام|مليان)|شوف\s*الرام|الميموري|الذاكره)", norm):
        return _make_cmd(raw_text, "memory_usage", {}, 0.96)
    if re.search(r"(?:انا\s*فين|المسار\s*الحالي|مكاني\s*فين|انا\s*في\s*انهي\s*(?:فولدر|مجلد|مسار))", norm):
        return _make_cmd(raw_text, "current_dir", {}, 0.96)
    if re.search(r"(?:الاي\s*بي|اي\s*بي|عنوان\s*الشبكه|ip)", norm, re.IGNORECASE):
        return _make_cmd(raw_text, "get_ip", {}, 0.96)
    if re.search(r"(?:الجهاز\s*(?:شغال|فاتح)\s*بقاله|الكمبيوتر\s*(?:شغال|فاتح)\s*بقاله|وقت\s*التشغيل|الاب\s*تايم|اب\s*تايم)", norm):
        return _make_cmd(raw_text, "system_uptime", {}, 0.96)
    if re.search(r"(?:اسكرين\s*شوت|سكرين\s*شوت|صور\s*الشاشه|لقطه\s*شاشه|اعمل\s*اسكرين|خد\s*اسكرين)", norm):
        return _make_cmd(raw_text, "screenshot", {}, 0.97)

    # 13. Open or Close ALL 20+ Safe Ubuntu Desktop Apps
    is_close = bool(_CLOSE_VERB_RE.search(norm))
    is_open = bool(_OPEN_VERB_RE.search(norm))
    if is_close or is_open:
        for pat, app_key in _AR_APPS:
            if re.search(pat, norm, re.IGNORECASE):
                intent = "close_app" if is_close else "open_app"
                return _make_cmd(raw_text, intent, {"app_name": app_key}, 0.95)

    return None
