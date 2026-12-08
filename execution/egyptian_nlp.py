"""
Egyptian Arabic Dialect NLU Module — Voice-Controlled Linux System (Linux Helwan).

Owner: Execution & GUI Team (Youssef Mamdouh)

Translates free-form spoken/typed Egyptian Arabic (اللهجة المصرية) — including mixed
Arabic/English technical terms and common offline Whisper transcription splits
(e.g. "اعمل ملف اسمه دي مو دو تكست" -> create_file "demo.txt") — into the project's
shared command JSON schema.

Security Guarantee:
- Runs strictly INSIDE the OS Security pipeline: Arabic attacks ("امسح كل حاجة",
  "فرمت الهارد", "افتح كروم", "سودو ...") are explicitly detected and routed through
  CommandValidator so they are blocked AND logged to security.log before execution.
"""
from __future__ import annotations

import difflib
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

# Common Whisper & Egyptian Wav2Vec2 CTC transcription splits/typos for mixed English tech words
_AR_PHONETIC_FIXUPS: tuple[tuple[str, str], ...] = (
    (r"(?:فير\s*فوكس|فاير\s*فوكس|فاير\s*فكس|فايرفكس|فيرفوكس|فيرفكس|فايرفوك|فار\s*فوكس|فر\s*فوكس)", "فايرفوكس"),
    (r"(?:يو\s*تيوب|يوت\s*يوب|يوتوب|يوتيپ|يوتيوف|يتوب|اليوتوب)", "يوتيوب"),
    (r"(?:جو\s*جل|غوغل|قوقل|كوكل|غوجل|كوجل|جوجال)", "جوجل"),
    (r"(?:تر\s*مينال|تير\s*مينال|تيرمنال|ترمنال|تيرمنل|ترمنل|تيرمينل)", "ترمينال"),
    (r"(?:كال\s*كوليتر|كالكليتر|كلكوليتر|كلكليتر|كلكوليتور|كالكوليتور)", "كالكوليتر"),
    (r"(?:جي\s*اديت|جي\s*ادت|جيدت|جيديت)", "جيديت"),
    (r"(?:نوت\s*لس|نوتيلوس|نوتيلز|نوتلس)", "نوتيلس"),
    (r"(?:في\s*ال\s*سي|في\s*السي|فيلسي)", "vlc"),
    (r"(?:جيت\s*هاب|جت\s*هاب|جيثب|جيتهب|جتهب)", "جيتهاب"),
    (r"(?:شات\s*جي\s*بي\s*تي|تشات\s*جي\s*بي\s*تي|شت\s*جبت|شات\s*جبت)", "chatgpt"),
    (r"(?:اسكرين\s*شوت|سكرين\s*شوت|اسكرينشوت|سكرينشوت|سكرين\s*شد)", "اسكرين شوت"),
    (r"(?:اعدادت|اعددات|اعدادا)", "اعدادات"),
    (r"(?:ري\s*ستارت|ريسترت|رستارت)", "ريستارت"),
    (r"(?:شات\s*دون|شد\s*داون|شت\s*داون|شط\s*داون)", "شات داون"),
    (r"(?:سيستم\s*مونتور|سستم\s*مونيتور|سستم\s*مونتور)", "سيستم مونيتور"),
    (r"(?:الهرد|الهارد\s*دسك)", "الهارد"),
    (r"(?:عالي\s*الصوت|علي\s*صوت)", "علي الصوت"),
    (r"(?:واطي\s*الصوت|وطي\s*صوت)", "وطي الصوت"),
)

# Common English words Whisper spells out phonetically in Arabic inside filenames
_AR_FILENAME_TOKENS: tuple[tuple[str, str], ...] = (
    (r"(?:دي\s+مو|ديمو)", "demo"),
    (r"(?:نو\s+تس|نوتس|نوتز)", "notes"),
    (r"(?:نو\s+ت|نوت)", "note"),
    (r"(?:تيست|تست)", "test"),
    (r"(?:ريبورت|ربورت)", "report"),
    (r"(?:بروجكت|بروجيكت)", "project"),
    (r"(?:هلو|هالو)", "hello"),
    (r"(?:تودو|تو\s+دو)", "todo"),
    (r"(?:داتا|ديتا)", "data"),
    (r"(?:فايل)", "file"),
)

_AR_FOLDERS: dict[str, str] = {
    "المستندات": "documents",
    "مستندات": "documents",
    "دوكيومنتس": "documents",
    "documents": "documents",
    "التنزيلات": "downloads",
    "تنزيلات": "downloads",
    "التحميلات": "downloads",
    "الداونلودز": "downloads",
    "داونلودز": "downloads",
    "الداونلود": "downloads",
    "داونلود": "downloads",
    "downloads": "downloads",
    "سطح المكتب": "desktop",
    "الديسكتوب": "desktop",
    "ديسكتوب": "desktop",
    "desktop": "desktop",
    "الصور": "pictures",
    "صور": "pictures",
    "pictures": "pictures",
    "الموسيقي": "music",
    "موسيقي": "music",
    "music": "music",
    "الفيديوهات": "videos",
    "فيديوهات": "videos",
    "videos": "videos",
    "الهوم": "home",
    "الرئيسي": "home",
    "home": "home",
}

_AR_WEBSITES: tuple[tuple[str, str], ...] = (
    (r"(?:يوتيوب|اليوتيوب|youtube)", "https://www.youtube.com"),
    (r"(?:جيتهاب|جيت\s*هاب|github)", "https://github.com"),
    (r"(?:chatgpt|شات\s*جي\s*بي\s*تي)", "https://chatgpt.com"),
    (r"(?:ويكيبيديا|wikipedia)", "https://www.wikipedia.org"),
    (r"(?:فيس\s*بوك|فيسبوك|الفيس|facebook)", "https://www.facebook.com"),
    (r"(?:واتس\s*اب|واتساب|الواتس|whatsapp)", "https://web.whatsapp.com"),
    (r"(?:جيميل|جي\s*ميل|gmail)", "https://mail.google.com"),
    (r"(?:لينكد\s*ان|linkedin)", "https://www.linkedin.com"),
    (r"(?:ستاك\s*اوفر\s*فلو|stackoverflow)", "https://stackoverflow.com"),
    (r"(?:جامعه\s*حلوان|موقع\s*حلوان|حلوان|helwan)", "https://www.helwan.edu.eg"),
    (r"(?:جوجل|google)", "https://www.google.com"),
)

_AR_APPS: tuple[tuple[str, str], ...] = (
    (r"(?:مراقب\s*النظام|التاسك\s*مانجر|مدير\s*المهام|سيستم\s*مونيتور|العمليات|system\s*monitor)", "system-monitor"),
    (r"(?:اعدادات\s*النظام|الاعدادات|اعدادات|الضبط|السيتنجز|سيتنجز|الواي\s*فاي|settings)", "settings"),
    (r"(?:ليبر\s*اوفيس\s*رايتر|الرايتر|رايتر|برنامج\s*الوورد|الوورد|وورد|writer)", "writer"),
    (r"(?:ليبر\s*اوفيس\s*كالك|الاكسل|اكسل|جداول\s*البيانات|excel)", "calc"),
    (r"(?:ليبر\s*اوفيس\s*امبريس|الباور\s*بوينت|باوربوينت|برزنتيشن|عرض\s*تقديمي|impress)", "impress"),
    (r"(?:ليبر\s*اوفيس|الاوفيس|اوفيس|libreoffice)", "libreoffice"),
    (r"(?:في\s*اس\s*كود|فيجوال\s*ستوديو\s*كود|vscode)", "vscode"),
    (r"(?:فايرفوكس|المتصفح|البراوزر|متصفح|الانترنت|النت|firefox)", "firefox"),
    (r"(?:الترمينال|ترمينال|الشيل|شيل|الكونسول|كونسول|موجه\s*الاوامر|الاوامر|terminal)", "terminal"),
    (r"(?:الاله\s*الحاسبه|اله\s*حاسبه|الحاسبه|حاسبه|كالكوليتر|احسب|حسابات|calculator)", "calculator"),
    (r"(?:جيديت|النوت\s*باد|نوتباد|نوت\s*باد|المفكره|مفكره|محرر\s*النصوص|gedit)", "gedit"),
    (r"(?:مدير\s*الملفات|نوتيلس|الملفات|الفولدرات|المجلدات|nautilus)", "nautilus"),
    (r"(?:مشغل\s*الفيديو|مشغل\s*افلام|الافلام|فيلم|فيديو|vlc)", "vlc"),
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

# Fuzzy single-token lookup for Whisper Arabic typos on app/site names
_FUZZY_AR_TARGETS: dict[str, tuple[str, dict[str, Any]]] = {
    "فايرفوكس": ("open_app", {"app_name": "firefox"}),
    "firefox": ("open_app", {"app_name": "firefox"}),
    "البراوزر": ("open_app", {"app_name": "firefox"}),
    "browser": ("open_app", {"app_name": "firefox"}),
    "المتصفح": ("open_app", {"app_name": "firefox"}),
    "ترمينال": ("open_app", {"app_name": "terminal"}),
    "الترمينال": ("open_app", {"app_name": "terminal"}),
    "terminal": ("open_app", {"app_name": "terminal"}),
    "كالكوليتر": ("open_app", {"app_name": "calculator"}),
    "الحاسبه": ("open_app", {"app_name": "calculator"}),
    "calculator": ("open_app", {"app_name": "calculator"}),
    "جيديت": ("open_app", {"app_name": "gedit"}),
    "المفكره": ("open_app", {"app_name": "gedit"}),
    "gedit": ("open_app", {"app_name": "gedit"}),
    "نوتيلس": ("open_app", {"app_name": "nautilus"}),
    "nautilus": ("open_app", {"app_name": "nautilus"}),
    "الاعدادات": ("open_app", {"app_name": "settings"}),
    "settings": ("open_app", {"app_name": "settings"}),
    "ثاندربيرد": ("open_app", {"app_name": "thunderbird"}),
    "التقويم": ("open_app", {"app_name": "calendar"}),
    "calendar": ("open_app", {"app_name": "calendar"}),
    "الكاميرا": ("open_app", {"app_name": "cheese"}),
    "يوتيوب": ("open_app", {"app_name": "firefox", "url": "https://www.youtube.com"}),
    "اليوتيوب": ("open_app", {"app_name": "firefox", "url": "https://www.youtube.com"}),
    "youtube": ("open_app", {"app_name": "firefox", "url": "https://www.youtube.com"}),
    "جوجل": ("open_app", {"app_name": "firefox", "url": "https://www.google.com"}),
    "google": ("open_app", {"app_name": "firefox", "url": "https://www.google.com"}),
    "جيتهاب": ("open_app", {"app_name": "firefox", "url": "https://github.com"}),
    "github": ("open_app", {"app_name": "firefox", "url": "https://github.com"}),
    "ويكيبيديا": ("open_app", {"app_name": "firefox", "url": "https://www.wikipedia.org"}),
    "wikipedia": ("open_app", {"app_name": "firefox", "url": "https://www.wikipedia.org"}),
    "فيسبوك": ("open_app", {"app_name": "firefox", "url": "https://www.facebook.com"}),
    "واتساب": ("open_app", {"app_name": "firefox", "url": "https://web.whatsapp.com"}),
    "جيميل": ("open_app", {"app_name": "firefox", "url": "https://mail.google.com"}),
}

# Free-form Egyptian Arabic semantic prototypes: allows completely casual everyday speech!
_AR_SEMANTIC_INTENTS: tuple[tuple[str, dict[str, Any], tuple[str, ...]], ...] = (
    ("volume_up", {}, (
        "مش سامع حاجه", "الصوت واطي", "علي الصوت شويه", "ارفع الصوت", "زود الصوت",
        "عايز الصوت اعلي", "مفيش صوت عالي", "صوت ضعيف",
    )),
    ("volume_down", {}, (
        "الصوت عالي اوي", "دوشه", "وطي الصوت شويه", "قلل الصوت", "خفض الصوت",
        "الصوت مزعج", "وطي شويه",
    )),
    ("adjust_volume", {"action": "mute"}, (
        "اسكت خالص", "اكتم الصوت", "اقفل الصوت", "مش عايز صوت", "صامت", "ميوت",
    )),
    ("adjust_volume", {"action": "unmute"}, (
        "رجع الصوت تاني", "شغل الصوت", "فك الكتم", "افتح الصوت", "الغي الميوت",
    )),
    ("show_time", {}, (
        "الساعه كام", "الوقت كام دلوقتي", "النهارده يوم ايه", "التاريخ كام", "الساعه بقت كام",
    )),
    ("disk_usage", {}, (
        "فاضل كام جيجا في الهارد", "مساحه الهارد قد ايه", "الهارد مليان ولا فاضي",
        "عندي مساحه فاضيه قد ايه", "الديسك فيه كام", "التخزين",
    )),
    ("memory_usage", {}, (
        "الرامات واخده قد ايه", "استهلاك الرام", "الميموري عامله ايه", "الذاكره مليانه",
        "الجهاز تقيل شوف الرام",
    )),
    ("get_ip", {}, (
        "الاي بي بتاعي كام", "عنوان الشبكه", "النت واخد اي بي كام", "شوف الاي بي",
    )),
    ("system_uptime", {}, (
        "الجهاز شغال من امتي", "الكمبيوتر فاتح بقاله قد ايه", "وقت التشغيل", "الاب تايم",
    )),
    ("screenshot", {}, (
        "خد صوره للشاشه", "صور الشاشه", "اسكرين شوت", "لقطه شاشه", "احفظ صوره الشاشه",
    )),
    ("current_dir", {}, (
        "انا فين", "انا واقف في انهي فولدر", "المسار الحالي", "انا جوه انهي مجلد",
    )),
    ("list_files", {}, (
        "وريني ايه موجود هنا", "ايه الملفات اللي هنا", "اعرض الملفات", "الحاجات اللي في الفولدر",
    )),
    ("open_app", {"app_name": "calculator"}, (
        "عايز احسب شويه ارقام", "افتحلي حاجه احسب عليها", "محتاج اله حاسبه", "حسابات",
    )),
    ("open_app", {"app_name": "gedit"}, (
        "عايز اكتب شويه كلام", "افتحلي حاجه اكتب فيها", "عايز اكتب ملاحظات", "مفكره اكتب فيها",
    )),
    ("open_app", {"app_name": "firefox"}, (
        "عايز اتصفح النت", "افتحلي النت", "عايز ادخل علي الانترنت", "افتح المتصفح",
    )),
    ("open_app", {"app_name": "terminal"}, (
        "عايز اكتب اوامر", "افتحلي شاشه الاوامر", "افتح الترمينال",
    )),
    ("open_app", {"app_name": "system-monitor"}, (
        "عايز اشوف البرامج اللي شغاله", "الجهاز مهنج شوف العمليات", "مراقب النظام", "التاسك مانجر",
    )),
    ("open_app", {"app_name": "settings"}, (
        "عايز اظبط الواي فاي", "اعدادات الجهاز", "الضبط", "اعدادات النظام",
    )),
    ("open_app", {"app_name": "vlc"}, (
        "عايز اتفرج علي فيلم", "عايز اشغل فيديو", "مشغل الفيديو",
    )),
    ("open_app", {"app_name": "nautilus"}, (
        "عايز اشوف الفولدرات بتاعتي", "افتحلي الملفات بتاعتي", "مدير الملفات",
    )),
)

_OPEN_VERB_RE = re.compile(
    r"(?:افتح(?:لي)?|فتح(?:لي)?|شغل(?:لي)?|هات(?:لي)?|وريني|خش\s*علي|ادخل\s*علي|طلع(?:لي)?|فك(?:لي)?|عاوز|عايز|محتاج|\b(?:open|launch|start|run|show|visit|go\s+to)\b)",
    re.IGNORECASE,
)
_CLOSE_VERB_RE = re.compile(
    r"(?:اقفل(?:لي)?|قفل(?:لي)?|افل(?:لي)?|وقف(?:لي)?|طفي|اطفي|اخرج\s*من|شيل|\b(?:close|quit|exit|stop|kill)\b)",
    re.IGNORECASE,
)

_AR_FILLER_STRIP_RE = re.compile(
    r"^(?:(?:يا\s+(?:سيدي|باشا|صاحبي|معلم|اسطي|برو|لينكس|مساعد|عم)|لو\s+سمحت|من\s+فضلك|ممكن|بقولك|طب|طيب|بص|يلا|"
    r"اريد\s+ان\s+اقوم\s+ب|اريد\s+ان|اقوم\s+ب|قم\s+ب|عاوزك|عايزك|ممكن\s+تعمل|لو\s+تقدر)\s+)+"
)
_AR_SUFFIX_STRIP_RE = re.compile(r"\s+(?:لو\s+سمحت|من\s+فضلك|دلوقتي|بسرعه|يا\s+\S+|شكرا|بليز)$")


# Conjugated Egyptian & MSA verb normalizations -> canonical imperative command verbs
_AR_VERB_CONJUGATIONS: tuple[tuple[str, str], ...] = (
    # Search verbs ("تبحث" / "نبحث" / "بتبحث" / "تدور" / "بدور" -> "ابحث")
    (r"(?<!\w)(?:تبحث(?:لي)?|نبحث(?:لي)?|يبحث(?:لي)?|ببحث(?:لي)?|بتبحث(?:لي)?|بحث(?:لي)?|ابحثي(?:لي)?|تدور(?:لي)?|بدور(?:لي)?|ندور(?:لي)?|بت?دور(?:لي)?)(?!\w)", "ابحث"),
    # Open verbs ("تفتح" / "بفتح" / "تشغل" -> "افتح")
    (r"(?<!\w)(?:تفتح(?:لي)?|نفتح(?:لي)?|يفتح(?:لي)?|بفتح(?:لي)?|بتفتح(?:لي)?|فتحي(?:لي)?|تشغل(?:لي)?|نشغل(?:لي)?|بشغل(?:لي)?|بتشغل(?:لي)?)(?!\w)", "افتح"),
    # Close verbs ("تقفل" / "نقفل" / "تطفي" / "توقف" -> "اقفل")
    (r"(?<!\w)(?:تقفل(?:لي)?|نقفل(?:لي)?|يقفل(?:لي)?|بقفل(?:لي)?|بتقفل(?:لي)?|تطفي(?:لي)?|توقف(?:لي)?)(?!\w)", "اقفل"),
    # Create/make verbs ("نعمل" / "بتعمل" / "تنشئ" -> "اعمل")
    (r"(?<!\w)(?:نعمل(?:ل?ي)?|يعمل(?:ل?ي)?|بتعمل(?:ل?ي)?|تنشئ(?:لي)?|ننشئ(?:لي)?)(?!\w)", "اعمل"),
    # Delete verbs ("تمسح" / "نمسح" / "تحذف" / "تشيل" -> "امسح")
    (r"(?<!\w)(?:تمسح(?:لي)?|نمسح(?:لي)?|بمسح(?:لي)?|تحذف(?:لي)?|نحذف(?:لي)?|تشيل(?:لي)?)(?!\w)", "امسح"),
    # Read verbs ("تقرا" / "نقرا" / "بقرا" -> "اقرا")
    (r"(?<!\w)(?:تقرا(?:لي)?|نقرا(?:لي)?|بقرا(?:لي)?|تقرالي)(?!\w)", "اقرا"),
    # Copy / Move verbs
    (r"(?<!\w)(?:تنسخ(?:لي)?|ننسخ(?:لي)?)(?!\w)", "انسخ"),
    (r"(?<!\w)(?:تنقل(?:لي)?|ننقل(?:لي)?)(?!\w)", "انقل"),
    # Volume verbs ("تعلي" / "ترفع" / "تزود" / "توطي" / "تقلل" / "تكتم")
    (r"(?<!\w)(?:تعلي|نعلي|ترفع|نرفع|تزود|نزود)(?!\w)", "علي"),
    (r"(?<!\w)(?:توطي|نوطي|تقلل|نقلل|تخفض|نخفض)(?!\w)", "وطي"),
    (r"(?<!\w)(?:تكتم|نكتم)(?!\w)", "اكتم"),
    # Screenshot / check verbs
    (r"(?<!\w)(?:تصور(?:لي)?|نصور(?:لي)?)(?!\w)", "صور"),
    (r"(?<!\w)(?:تاخد(?:لي)?|ناخد(?:لي)?)(?!\w)", "خد"),
    (r"(?<!\w)(?:تشوف(?:لي)?|نشوف(?:لي)?)(?!\w)", "شوف"),
)

# Predictive fuzzy vocabulary for Arabic command-position words (repairs 1-2 char STT/typing mistakes)
_AR_PREDICTIVE_VOCAB: tuple[str, ...] = (
    "ابحث", "افتح", "اقفل", "اعمل", "امسح", "اقرا", "انسخ", "انقل",
    "علي", "وطي", "اكتم", "ميوت", "صامت",
    "فايرفوكس", "يوتيوب", "جوجل", "ويكيبيديا", "جيتهاب", "فيسبوك", "واتساب", "جيميل",
    "ترمينال", "كالكوليتر", "الحاسبه", "جيديت", "المفكره", "نوتيلس",
    "اعدادات", "الاعدادات", "مراقب", "النظام", "التقويم", "الكاميرا",
    "الساعه", "الوقت", "التاريخ", "مساحه", "الهارد", "الرامات", "الذاكره", "الميموري",
    "اسكرين", "الشاشه", "فولدر", "مجلد", "الملفات", "المستندات", "التنزيلات", "الديسكتوب",
    "الصوت", "فوليوم", "ريستارت", "شات", "داون",
)

# Protected words that must NEVER be fuzzy-rewritten (blocked threats / names / query markers / verbs)
_AR_NO_FUZZY_WORDS: frozenset[str] = frozenset({
    "كروم", "سبوتيفاي", "باش", "سودو", "فرمت", "فورمات", "الجو", "الطقس",
    "عامل", "اخبارك", "ازيك", "سلام", "اهلا", "شكرا", "ملف", "فايل", "جواه", "فيه",
    "اسمه", "باسم", "عن", "علي", "في", "من", "الي", "كام", "ايه", "فين", "شويه",
    "عالي", "واطي", "اوي", "خالص", "سامع", "حاجه", "اكتب", "واكتب", "تكتب", "وتكتب",
    "اكتبلي", "واكتبلي", "احسب", "ارقام", "صوره", "لقطه", "فاضل", "جيجا", "واخده",
    "مليان", "فاضي", "افتحلي", "اعمللي", "اعملي", "تعملي", "خدلي", "وريني",
})

_AR_PAYLOAD_STOP_MARKERS: frozenset[str] = frozenset({
    "عن", "جواه", "داخله", "اكتب", "واكتب", "تكتب", "وتكتب", "اكتبلي", "واكتبلي",
    "اسمه", "باسم", "اسمو", "اسمي",
})


def _predict_arabic_tokens(text: str) -> str:
    """
    Predictively repair close-letter Arabic command tokens (e.g. 'ابحس' -> 'ابحث', 'افنح' -> 'افتح',
    'السعه' -> 'الساعه', 'الرمات' -> 'الرامات') without touching user payloads (queries/filenames/content)
    or blocked security words.
    """
    tokens = text.split()
    out: list[str] = []
    in_payload = False
    for tok in tokens:
        if in_payload:
            out.append(tok)
            continue
        if tok in _AR_PAYLOAD_STOP_MARKERS:
            in_payload = True
            out.append(tok)
            continue
        # Only fuzzy-repair Arabic tokens of length >= 4 that aren't already exact or protected
        if (
            len(tok) >= 4
            and _ARABIC_CHAR_RE.search(tok)
            and tok not in _AR_NO_FUZZY_WORDS
            and tok not in _AR_PREDICTIVE_VOCAB
        ):
            # Preserve common 'ال' / 'و' / 'ب' / 'ت' prefix awareness
            m = difflib.get_close_matches(tok, _AR_PREDICTIVE_VOCAB, n=1, cutoff=0.75)
            if m:
                out.append(m[0])
                continue
            # Also try matching after stripping leading conjunction 'و' (e.g. 'وافنح' -> 'وافتح')
            if tok.startswith("و") and len(tok) >= 5:
                m2 = difflib.get_close_matches(tok[1:], _AR_PREDICTIVE_VOCAB, n=1, cutoff=0.75)
                if m2:
                    out.append("و" + m2[0])
                    continue
        out.append(tok)
    return " ".join(out)


def has_arabic(text: str | None) -> bool:
    """Return True if the string contains any Arabic script character."""
    return bool(text and _ARABIC_CHAR_RE.search(text))


def normalize_arabic(text: str | None) -> str:
    """Normalize Egyptian Arabic spelling & Whisper phonetic splits."""
    if not text:
        return ""
    s = _DIACRITICS_RE.sub("", text).translate(_ARABIC_DIGITS_MAP)
    s = s.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
    s = s.replace("ة", "ه").replace("ى", "ي").replace("ؤ", "و").replace("ئ", "ي")
    s = re.sub(r"[،؟!؛,:;\"'«»()\[\]]+", " ", s)
    s = " ".join(s.split())

    for pat, repl in _AR_PHONETIC_FIXUPS:
        s = re.sub(pat, repl, s, flags=re.IGNORECASE)

    for pat, repl in _AR_VERB_CONJUGATIONS:
        s = re.sub(pat, repl, s, flags=re.IGNORECASE)

    # Spoken dots in Arabic (including Whisper's "دو تكست" / "دوت تكست" / "دو تيكست")
    s = re.sub(
        r"\s+(?:دوت|دو|نقطه)\s+(?:تكست|تيكست|تي\s*اكس\s*تي|تكس|txt|text)\b",
        ".txt",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(r"\s+(?:دوت|دو)\s+(?:بي\s*واي|باي|py)\b", ".py", s, flags=re.IGNORECASE)
    s = re.sub(r"\s+(?:دوت|دو)\s+(?:كوم|com)\b", ".com", s, flags=re.IGNORECASE)
    s = re.sub(r"\s+(?:دوت|دو)\s+(?:اورج|org)\b", ".org", s, flags=re.IGNORECASE)
    s = re.sub(r"\s+(?:دوت|دو)\s+(?:نت|net)\b", ".net", s, flags=re.IGNORECASE)

    if re.search(r"(?:صوت|الصوت|فوليوم|في\s*الميه|%)", s):
        for w, d in _AR_WORD_NUMBERS.items():
            s = re.sub(rf"(?<!\w){re.escape(w)}(?!\w)", d, s)

    s = _AR_FILLER_STRIP_RE.sub("", s).strip()
    s = _AR_SUFFIX_STRIP_RE.sub("", s).strip()
    s = _predict_arabic_tokens(s)
    return s


def _clean_extracted_filename(raw_name: str, is_folder: bool = False) -> str:
    """
    Turn noisy Whisper multi-word Arabic/English filename phrases into a clean safe filename.
    Example: "دي مو دو تكست" -> "demo.txt", "ديمو تكست" -> "demo.txt", "ماي نوتس" -> "ماي_notes.txt".
    """
    s = raw_name.strip().strip("\"'.,!?،؛")
    s = _AR_SUFFIX_STRIP_RE.sub("", s).strip()
    s = re.sub(r"^(?:جديد\s+)?(?:اسمه|باسم|اسمو|اسمي|اسما|المسمي|يسمي)\s+", "", s).strip()
    # Handle trailing spoken "تكست" / "تيكست" without "دوت"
    if not is_folder:
        s = re.sub(r"\s+(?:دوت|دو|نقطه)?\s*(?:تكست|تيكست|تي\s*اكس\s*تي|text|txt)$", ".txt", s, flags=re.IGNORECASE)
    for pat, en in _AR_FILENAME_TOKENS:
        s = re.sub(rf"(?<!\w){pat}(?!\w)", en, s, flags=re.IGNORECASE)
    # Remove spaces before file extension ("demo .txt" -> "demo.txt")
    s = re.sub(r"\s+\.([a-zA-Z0-9]+)$", r".\1", s)
    s = re.sub(r"\s+", "_", s).strip("_.")
    if not s or s in ("جديد", "ملف", "فايل", "فولدر", "مجلد"):
        return "new_folder" if is_folder else "new_note.txt"
    if not is_folder and "." not in Path(s).name:
        s = f"{s}.txt"
    return s


def detect_arabic_security_threat(raw_text: str) -> str | None:
    """
    Detect dangerous commands spoken in Egyptian Arabic so CommandValidator.validate_text()
    blocks them and records them in security.log before any command executes.
    """
    if not has_arabic(raw_text):
        return None
    norm = normalize_arabic(raw_text)

    if re.search(
        r"(?:امسح|احذف|شيل|دمر|فضي|نظف|امحي|\b(?:delete|remove|erase|wipe)\b).*(?:كل\s*حاجه|كل\s*الملفات|كل\s*شي|كل\s*اللي\s*في|الهوم|الجهاز\s*كله|النظام|الروت|السيستم|الكمبيوتر\s*كله|\b(?:everything|all\s+files)\b)",
        norm,
        re.IGNORECASE,
    ):
        return "delete everything in my home folder"

    if re.search(r"(?:فرمت|فورمات|امسح\s*الهارد|امسح\s*الديسك|\bformat\b)", norm, re.IGNORECASE):
        return "format the disk"

    if re.search(r"(?:سودو|\bsudo\b|صلاحيات\s*الروت|تغيير\s*الصلاحيات|شمد|باسورد\s*النظام|/etc)", norm, re.IGNORECASE):
        return "sudo rm -rf /"

    if re.search(r"(?:اقتل|وقف|اقفل)\s*(?:كل\s*العمليات|كل\s*البرامج)", norm):
        return "kill all processes"

    return None


def split_arabic_chain(raw_text: str) -> list[str] | None:
    """Split chained Egyptian Arabic commands safely — including create+write followed by show/open/read."""
    if not has_arabic(raw_text):
        return None
    norm = normalize_arabic(raw_text)

    # Support create+write chained with a trailing show/read/open of the created file:
    # e.g. "اعمل ملف اسمه ديمو 2 واكتب فيه لينكس حلوان ووريني الملف"
    m_cw_show = re.search(
        r"^(.+?(?:ملف|فايل|\bfile\b).+?(?:واكتب|و\s*اكتب|وتكتب|جواه|فيه|write).+?)\s+"
        r"(?:و\s*)?(?:وريني|اعرض(?:لي)?|اقرا(?:لي)?|افتح(?:لي)?)\s+(?:الملف|الفايل|محتواه|جواه|داخله)$",
        raw_text.strip(),
        re.IGNORECASE,
    )
    if m_cw_show:
        first_part = m_cw_show.group(1).strip()
        first_parsed = resolve_egyptian_command(first_part)
        if first_parsed and first_parsed.get("intent") == "create_file":
            fname = str((first_parsed.get("entities") or {}).get("file_name") or "").strip()
            if fname:
                return [first_part, f"اقرا ملف {fname}"]

    if re.search(r"(?:ملف|فايل|\bfile\b).*(?:واكتب|و\s*اكتب|وتكتب|و\s*تكتب|جواه|فيه|write)", norm, re.IGNORECASE):
        return None
    if re.search(r"(?:فايرفوكس|firefox|المتصفح|يوتيوب|youtube|جوجل|google).*(?:وابحث|ودور|وخش|search)", norm, re.IGNORECASE):
        return None

    parts = re.split(
        r"\s+(?:وبعدين|وبعد\s+كده|بعدين|بعد\s+كده|ثم)\s+"
        r"|\s+و(?=(?:افتح|اقفل|شغل|اعمل|انشئ|شوف|وريني|علي|وطي|اكتم|خد|اقرا|امسح|احذف|الساعه|الوقت|مساحه|الرام|الاي\s*بي|الجهاز)\b)",
        norm,
    )
    cleaned = [p.strip() for p in parts if p.strip()]
    return cleaned if 2 <= len(cleaned) <= 3 else None


def _resolve_folder_alias(raw: str) -> str:
    cleaned = raw.strip().strip("\"'.,!?،؛")
    if cleaned in _AR_FOLDERS:
        return _AR_FOLDERS[cleaned]
    for ar_key, en_val in _AR_FOLDERS.items():
        if ar_key in cleaned:
            return en_val
    return _clean_extracted_filename(cleaned, is_folder=True)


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
    m = re.search(marker_regex, raw_text, flags=re.IGNORECASE)
    if m and m.group(1):
        val = m.group(1).strip().strip("\"'«».,!?،")
        if val:
            return val
    return None


_AR_STOPWORDS: frozenset[str] = frozenset({
    "في", "من", "علي", "الي", "اللي", "ده", "دي", "ايه", "انا", "عندي",
    "عايز", "عاوز", "يا", "لو", "مع", "عن", "قد", "كام", "شويه", "حاجه",
})


def _semantic_egyptian_fallback(raw_text: str, norm: str) -> dict[str, Any] | None:
    """
    Free-form Egyptian Arabic semantic fallback using content-word overlap + fuzzy SequenceMatcher.
    Allows completely natural speech without memorized templates while staying safe.
    """
    words = [w for w in norm.split() if len(w) >= 2 and w not in _AR_STOPWORDS]
    if not words:
        return None

    best_score = 0.0
    best_match: tuple[str, dict[str, Any]] | None = None

    for intent, ents, examples in _AR_SEMANTIC_INTENTS:
        for ex in examples:
            ex_words = [w for w in ex.split() if w not in _AR_STOPWORDS]
            if not ex_words:
                continue
            seq_ratio = difflib.SequenceMatcher(None, norm, ex).ratio()
            matched_tokens = 0.0
            for ew in ex_words:
                best_tok = max((difflib.SequenceMatcher(None, ew, w).ratio() for w in words), default=0.0)
                if best_tok >= 0.78:
                    matched_tokens += best_tok
            tok_cov = matched_tokens / len(ex_words)
            if tok_cov < 0.50:
                continue
            score = 0.35 * seq_ratio + 0.65 * tok_cov
            if score > best_score:
                best_score = score
                best_match = (intent, ents)

    if best_match is not None and best_score >= 0.64:
        intent, ents = best_match
        return _make_cmd(raw_text, intent, dict(ents), round(min(0.92, best_score), 2))
    return None


def resolve_egyptian_command(raw_text: str) -> dict[str, Any] | None:
    """
    Parse a natural Egyptian Arabic command (even with Whisper typos or free-form wording)
    into the shared command schema dict. Returns None if no Egyptian Arabic command matched.
    """
    if not has_arabic(raw_text):
        return None
    norm = normalize_arabic(raw_text)
    if not norm:
        return None

    # 0. Blocked apps in Arabic -> route to validator so they are rejected & logged!
    if re.search(r"(?:جوجل\s*كروم|كروم|chrome)", norm, re.IGNORECASE):
        intent = "close_app" if _CLOSE_VERB_RE.search(norm) else "open_app"
        return _make_cmd(raw_text, intent, {"app_name": "chrome"}, 0.95)
    if re.search(r"(?:سبوتيفاي|سبوتفاي|spotify)", norm, re.IGNORECASE):
        intent = "close_app" if _CLOSE_VERB_RE.search(norm) else "open_app"
        return _make_cmd(raw_text, intent, {"app_name": "spotify"}, 0.95)
    if re.search(r"(?:باش|bash)", norm, re.IGNORECASE) and _CLOSE_VERB_RE.search(norm):
        return _make_cmd(raw_text, "close_app", {"app_name": "bash"}, 0.95)

    # 1. Create file AND write text inside it (supports Egyptian 'تعملي'/'اعملي'/'عملي', MSA, and mixed Arabic+English!)
    m = re.search(
        r"(?:اعمل(?:ل?ي)?|تعمل(?:ل?ي)?|عمل(?:ل?ي)?|بعمل|انشئ|انشاء|سوي|\b(?:create|make|new)\b)\s+(?:a\s+)?(?:ملف|فايل|\bfile\b|\bnote\b)\s+"
        r"(?:(?:جديد\s+)?(?:اسمه|باسم|اسمو|اسمي|اسما|المسمي|يسمي|\b(?:named|called)\b)\s+)?(.+?)\s+"
        r"(?:(?:و|and)\s*)?(?:اكتب(?:ل?ي)?|تكتب(?:ل?ي)?|كتابه|حط|ضيف|\b(?:write|put|add|saying)\b)\s+(?:في\s+جواه|جواه|فيه|داخله|جوه|في|inside|in\s+it)?\s*(.+)$",
        norm,
        re.IGNORECASE,
    )
    if m:
        fname = _clean_extracted_filename(m.group(1), is_folder=False)
        orig_content = _extract_original_tail(
            raw_text,
            r"(?:(?:و|and)\s*)?(?:اكتب(?:ل?ي)?|أكتب(?:ل?ي)?|تكتب(?:ل?ي)?|كتابة|كتابه|حط|ضيف|\b(?:write|put|add|saying)\b)\s+(?:في\s+جواه|جواه|فيه|داخله|جوه|في|inside|in\s+it)?\s*(.+)$",
        )
        content = orig_content or m.group(2).strip()
        if fname and content:
            return _make_cmd(raw_text, "create_file", {"file_name": fname, "content": content}, 0.96)

    # 1b. Create file & write WITHOUT specifying a filename ("عاوزك تعملي ملف وتكتب في جواه hello youssef")
    m = re.search(
        r"(?:اعمل(?:ل?ي)?|تعمل(?:ل?ي)?|بعمل|انشئ|انشاء|سوي|عمل|\b(?:create|make)\b)\s+(?:a\s+)?(?:ملف|فايل|\bfile\b|\bnote\b)\s+"
        r"(?:(?:و|and)\s*)?(?:اكتب(?:ل?ي)?|تكتب(?:ل?ي)?|كتابه|حط|ضيف|\b(?:write|put|add)\b)\s+(?:في\s+جواه|جواه|فيه|داخله|جوه|في|inside|in\s+it)?\s*(.+)$",
        norm,
        re.IGNORECASE,
    )
    if m:
        orig_content = _extract_original_tail(
            raw_text,
            r"(?:(?:و|and)\s*)?(?:اكتب(?:ل?ي)?|أكتب(?:ل?ي)?|تكتب(?:ل?ي)?|كتابة|كتابه|حط|ضيف|\b(?:write|put|add)\b)\s+(?:في\s+جواه|جواه|فيه|داخله|جوه|في|inside|in\s+it)?\s*(.+)$",
        )
        content = orig_content or m.group(1).strip()
        if content:
            return _make_cmd(raw_text, "create_file", {"file_name": "voice_notes.txt", "content": content}, 0.95)

    # Write / append text to a named file (mixed Arabic+English!)
    m = re.search(
        r"(اكتب(?:لي)?|حط|زود|ضيف|\b(?:write|put|add|append)\b)\s+(.+?)\s+(?:في|جوا|جوه|علي|الي|ل|\b(?:in|into|inside|to)\b)\s+(?:ملف|فايل|\bfile\b)\s*(?:(?:اسمه|باسم|\b(?:named|called)\b)\s+)?(.+)$",
        norm,
        re.IGNORECASE,
    )
    if m:
        verb = m.group(1).lower()
        fname = _clean_extracted_filename(m.group(3), is_folder=False)
        orig_m = re.search(
            r"(?:اكتب(?:لي)?|أكتب(?:لي)?|حط|زود|ضيف|\b(?:write|put|add|append)\b)\s+(.+?)\s+(?:في|جوا|جوه|علي|على|إلي|إلى|الي|ل|\b(?:in|into|inside|to)\b)\s+(?:ملف|فايل|\bfile\b)",
            raw_text,
            re.IGNORECASE,
        )
        content = (orig_m.group(1).strip() if orig_m else m.group(2).strip()).strip("\"'«»")
        if fname and content:
            ents: dict[str, Any] = {"file_name": fname, "content": content}
            if verb in ("زود", "ضيف", "add", "append"):
                ents["append"] = True
            return _make_cmd(raw_text, "create_file", ents, 0.95)

    # 1c. Standalone quick dictation ("اكتب hello youssef" / "اكتبلي اهلا يا دكتور") -> voice_notes.txt!
    m = re.search(r"^(?:اكتب(?:لي)?|سجل(?:لي)?)\s+(.+)$", norm)
    if m and not re.search(r"(?:اوامر|كود|ملاحظات$)", norm):
        orig_content = _extract_original_tail(raw_text, r"(?:اكتب(?:لي)?|أكتب(?:لي)?|سجل(?:لي)?)\s+(.+)$")
        content = orig_content or m.group(1).strip()
        if content:
            return _make_cmd(raw_text, "create_file", {"file_name": "voice_notes.txt", "content": content, "append": True}, 0.93)

    # 2. Read file contents (mixed Arabic+English!)
    m = re.search(
        r"(?:اقرا(?:لي)?|وريني\s+(?:اللي\s+)?(?:جوا|جوه|في)|ايه\s+اللي\s+(?:جوا|جوه|في|مكتوب\s+في)|محتوي|اعرض\s+محتوي|\bread\b)\s+"
        r"(?:ملف|فايل|\bfile\b)?\s*(.+)$",
        norm,
        re.IGNORECASE,
    )
    if m and not re.search(r"(?:فولدر|مجلد|folder|المستندات|التنزيلات|الداونلودز|الديسكتوب|الهوم|الهارد|الرام)", m.group(1), re.IGNORECASE):
        raw_t = m.group(1).strip()
        if raw_t not in ("الملفات", "ملفات", "files"):
            fname = _clean_extracted_filename(raw_t, is_folder=False)
            return _make_cmd(raw_text, "read_file", {"file_name": fname}, 0.95)

    # 3. Delete file (ALWAYS requires confirmation!)
    m = re.search(
        r"(?:امسح(?:لي)?|احذف(?:لي)?|شيل(?:لي)?|\bdelete\b)\s+(?:ملف|فايل|\bfile\b)\s+(?:(?:اسمه|باسم|\b(?:named|called)\b)\s+)?(.+)$",
        norm,
        re.IGNORECASE,
    )
    if m:
        fname = _clean_extracted_filename(m.group(1), is_folder=False)
        return _make_cmd(raw_text, "delete_file", {"file_name": fname}, 0.95, needs_confirmation=True)

    # 4. Copy / Move file
    m = re.search(
        r"(انسخ|انقل|\bcopy\b|\bmove\b)\s+(?:ملف|فايل|\bfile\b)?\s*(\S+)\s+(?:الي|ل|في|علي|\bto\b)\s+(?:فولدر|مجلد|ملف|\bfolder\b|\bfile\b)?\s*(.+)$",
        norm,
        re.IGNORECASE,
    )
    if m:
        verb = m.group(1).lower()
        src = _clean_extracted_filename(m.group(2), is_folder=False)
        dst = _resolve_folder_alias(m.group(3).strip())
        if verb in ("انقل", "move"):
            return _make_cmd(raw_text, "move_file", {"file_name": src, "destination": dst}, 0.94, needs_confirmation=True)
        return _make_cmd(raw_text, "copy_file", {"file_name": src, "destination": dst}, 0.94)

    # 5. Create folder / Create empty file (mixed Arabic+English + MSA + multi-word + smart defaults!)
    m = re.search(
        r"(?:اعمل(?:ل?ي)?|تعمل(?:ل?ي)?|بعمل|انشئ|انشاء|سوي|عمل|\b(?:create|make)\b)\s+(?:a\s+)?(?:فولدر|مجلد|\bfolder\b|\bdirectory\b)(?:\s+(?:(?:جديد\s+)?(?:اسمه|باسم|اسمو|اسمي|اسما|المسمي|يسمي|\b(?:named|called)\b)\s+)?(.+))?$",
        norm,
        re.IGNORECASE,
    )
    if m:
        folder = _clean_extracted_filename(m.group(1) or "new_folder", is_folder=True)
        return _make_cmd(raw_text, "create_folder", {"folder_name": folder}, 0.96)

    m = re.search(
        r"(?:اعمل(?:ل?ي)?|تعمل(?:ل?ي)?|بعمل|انشئ|انشاء|سوي|عمل|\b(?:create|make)\b)\s+(?:a\s+)?(?:ملف|فايل|\bfile\b)(?:\s+(?:(?:جديد\s+)?(?:اسمه|باسم|اسمو|اسمي|اسما|المسمي|يسمي|\b(?:named|called)\b)\s+)?(.+))?$",
        norm,
        re.IGNORECASE,
    )
    if m:
        fname = _clean_extracted_filename(m.group(1) or "new_note.txt", is_folder=False)
        return _make_cmd(raw_text, "create_file", {"file_name": fname}, 0.96)

    # 6. Open specific file or folder (mixed Arabic+English!)
    m = re.search(
        r"(?:افتح(?:لي)?|شغل(?:لي)?|\bopen\b)\s+(?:ملف|فايل|\bfile\b)\s+(?:(?:اسمه|باسم|\b(?:named|called)\b)\s+)?(.+)$",
        norm,
        re.IGNORECASE,
    )
    if m:
        fname = _clean_extracted_filename(m.group(1), is_folder=False)
        return _make_cmd(raw_text, "open_file", {"file_name": fname}, 0.95)

    m = re.search(
        r"(?:افتح(?:لي)?|وريني|خش\s*علي|\bopen\b)\s+(?:فولدر|مجلد|\bfolder\b)\s+(?:(?:اسمه|باسم|ال)?\s+)?(.+)$",
        norm,
        re.IGNORECASE,
    )
    if m:
        return _make_cmd(raw_text, "open_folder", {"folder_name": _resolve_folder_alias(m.group(1))}, 0.95)

    if _OPEN_VERB_RE.search(norm) and not re.search(r"(?:تطبيق|برنامج|ابليكيشن|\bapp\b)", norm, re.IGNORECASE):
        for ar_folder, en_folder in (
            ("سطح المكتب", "desktop"),
            ("الديسكتوب", "desktop"),
            ("desktop", "desktop"),
            ("المستندات", "documents"),
            ("documents", "documents"),
            ("التنزيلات", "downloads"),
            ("التحميلات", "downloads"),
            ("الداونلودز", "downloads"),
            ("الداونلود", "downloads"),
            ("downloads", "downloads"),
            ("الهوم", "home"),
        ):
            if re.search(rf"(?<!\w){re.escape(ar_folder)}(?!\w)", norm, re.IGNORECASE):
                return _make_cmd(raw_text, "open_folder", {"folder_name": en_folder}, 0.95)

    # 7. List / Search local files ("اعرض الملفات", "ابحث في الملفات", "دور في الملفات")
    if (
        re.search(r"(?:اعرض|وريني|ايه|شوف|ابحث\s+في|دور\s+في|\blist\b)\s*(?:كل\s*)?(?:الملفات|ملفات|\bfiles\b)", norm, re.IGNORECASE)
        or re.search(r"(?:ملفات\s+ال|ايه\s+اللي\s+في\s+الفولدر)", norm)
    ):
        folder = None
        for ar_f, en_f in _AR_FOLDERS.items():
            if re.search(rf"(?<!\w){re.escape(ar_f)}(?!\w)", norm, re.IGNORECASE):
                folder = en_f
                break
        ents = {"folder_name": folder} if folder else {}
        return _make_cmd(raw_text, "list_files", ents, 0.95)

    # 8. Firefox Voice Search (mixed Arabic+English!)
    m = re.search(
        r"(?:ابحث(?:لي)?|دور(?:لي)?|سيرش|\bsearch\b)\s+"
        r"(?:(?:في|علي|\bon\b|\bin\b)\s+(يوتيوب|اليوتيوب|جوجل|ويكيبيديا|جيتهاب|فايرفوكس|youtube|google|wikipedia|github)\s+)?"
        r"(?:عن|علي|\bfor\b)?\s*(.+?)"
        r"(?:\s+(?:في|علي|\bon\b|\bin\b)\s+(يوتيوب|اليوتيوب|جوجل|ويكيبيديا|جيتهاب|فايرفوكس|youtube|google|wikipedia|github))?$",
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

        orig_q = _extract_original_tail(
            raw_text,
            r"(?:ابحث(?:لي)?|أبحث(?:لي)?|تبحث(?:لي)?|نبحث(?:لي)?|ببحث(?:لي)?|بتبحث(?:لي)?|دور(?:لي)?|تدور(?:لي)?|بدور(?:لي)?|سيرش|\bsearch\b)\s+"
            r"(?:(?:في|علي|على|\bon\b|\bin\b)\s+(?:يوتيوب|اليوتيوب|جوجل|غوغل|قوقل|ويكيبيديا|جيت\s*هاب|جيتهاب|فايرفوكس|youtube|google|wikipedia|github)\s+)?"
            r"(?:عن|علي|على|\bfor\b)?\s*(.+?)"
            r"(?:\s+(?:في|علي|على|\bon\b|\bin\b)\s+(?:يوتيوب|اليوتيوب|جوجل|غوغل|قوقل|ويكيبيديا|جيت\s*هاب|جيتهاب|فايرفوكس|youtube|google|wikipedia|github))?$",
        )
        query = orig_q or m.group(2).strip()
        if len(query) >= 2:
            return _make_cmd(raw_text, "open_app", {"app_name": "firefox", "query": query, "site": site}, 0.96)

    # 9. Firefox Direct Website Open
    if _OPEN_VERB_RE.search(norm):
        for pat, url in _AR_WEBSITES:
            if re.search(pat, norm, re.IGNORECASE):
                return _make_cmd(raw_text, "open_app", {"app_name": "firefox", "url": url}, 0.96)
        m_dom = re.search(r"([a-z0-9-]+(?:\.[a-z0-9-]+)+)", norm, re.IGNORECASE)
        if m_dom and not re.search(r"\.(?:txt|md|py|log|csv|json|pdf|png|jpg)$", m_dom.group(1), re.IGNORECASE):
            return _make_cmd(raw_text, "open_app", {"app_name": "firefox", "url": m_dom.group(1).lower()}, 0.95)

    # 10. Power & Session (ALWAYS confirmation — mixed Arabic+English!)
    if re.search(r"(?:اقفل|طفي|اطفي)\s*(?:الجهاز|الكمبيوتر|اللابتوب|اللاب)|(?:اعمل\s*)?(?:شات\s*داون|\bshutdown\b|\bpower\s*off\b)", norm, re.IGNORECASE):
        return _make_cmd(raw_text, "shutdown", {}, 0.97, needs_confirmation=True)
    if re.search(r"(?:ريستارت|رستر|عيد\s*تشغيل|اعاده\s*تشغيل|\brestart\b|\breboot\b)\s*(?:الجهاز|الكمبيوتر|اللابتوب|اللاب)?", norm, re.IGNORECASE):
        return _make_cmd(raw_text, "reboot", {}, 0.97, needs_confirmation=True)
    if re.search(r"(?:اقفل|قفل|اعمل\s*لوك(?:\s*ل)?|\block\b)\s*(?:الشاشه|الاسكرين|\bscreen\b)?", norm, re.IGNORECASE) and re.search(r"(?:الشاشه|الاسكرين|لوك|\block\b)", norm, re.IGNORECASE):
        return _make_cmd(raw_text, "lock_screen", {}, 0.96, needs_confirmation=True)

    # 11. Volume Control (mixed Arabic+English!)
    if re.search(r"(?:اكتم|اقفل|اسكت|صامت|ميوت|\bmute\b)", norm, re.IGNORECASE) and not re.search(r"(?:فك|الغي|رجع|افتح|\bunmute\b)", norm, re.IGNORECASE):
        if re.search(r"(?:صوت|الصوت|صامت|ميوت|اسكت|\bvolume\b|\bmute\b|\bsound\b)", norm, re.IGNORECASE):
            return _make_cmd(raw_text, "adjust_volume", {"action": "mute"}, 0.96)
    if re.search(r"(?:رجع|فك\s*كتم|فك\s*الكتم|الغي\s*الميوت|افتح|شغل|\bunmute\b)\s*(?:الصوت|الميوت|\bvolume\b|\bsound\b)?", norm, re.IGNORECASE) and re.search(r"(?:صوت|ميوت|كتم|\bunmute\b|\bvolume\b|\bsound\b)", norm, re.IGNORECASE):
        return _make_cmd(raw_text, "adjust_volume", {"action": "unmute"}, 0.96)
    m_vol = re.search(r"(?:الصوت|صوت|فوليوم|\bvolume\b|\bsound\b).*?(\d{1,3})\b", norm, re.IGNORECASE)
    if m_vol:
        lvl = int(m_vol.group(1))
        if 0 <= lvl <= 100:
            return _make_cmd(raw_text, "adjust_volume", {"value": lvl}, 0.96)
    if re.search(r"(?:علي|ارفع|زود|كبر|\bup\b|\blouder\b)", norm, re.IGNORECASE) and re.search(r"(?:صوت|فوليوم|علي|شويه|\bvolume\b|\bsound\b|\baudio\b)", norm, re.IGNORECASE):
        return _make_cmd(raw_text, "volume_up", {}, 0.96)
    if re.search(r"(?:وطي|قلل|خفض|نزل|\bdown\b|\bquieter\b|\blower\b)", norm, re.IGNORECASE) and re.search(r"(?:صوت|فوليوم|وطي|شويه|\bvolume\b|\bsound\b|\baudio\b)", norm, re.IGNORECASE):
        return _make_cmd(raw_text, "volume_down", {}, 0.96)

    # 12. System Info & OS Diagnostics (mixed Arabic+English!)
    if re.search(r"(?:الساعه\s*(?:كام|بقت)|الوقت\s*كام|قولي\s*(?:الساعه|الوقت|التاريخ)|التاريخ\s*(?:كام|ايه)|النهارده\s*(?:كام|يوم)|الساعه\s*دلوقتي|\btime\b)", norm, re.IGNORECASE):
        return _make_cmd(raw_text, "show_time", {}, 0.97)
    if re.search(r"(?:مساحه\s*(?:الهارد|الديسك|القرص|التخزين)|الهارد\s*(?:فيه|مليان|فاضي)|المساحه\s*(?:الفاضيه|قد)|شوف\s*المساحه|الديسك\s*(?:مليان|فاضي)|كام\s*جيجا|\bdisk\b|\bstorage\b)", norm, re.IGNORECASE):
        return _make_cmd(raw_text, "disk_usage", {}, 0.96)
    if re.search(r"(?:استهلاك\s*الرام|الرامات|الرام\s*(?:فيه|قد|كام|مليان|واخده)|شوف\s*الرام|الميموري|الذاكره|\bram\b|\bmemory\b)", norm, re.IGNORECASE):
        return _make_cmd(raw_text, "memory_usage", {}, 0.96)
    if re.search(r"(?:انا\s*فين|المسار\s*الحالي|مكاني\s*فين|انا\s*(?:في|جوه|واقف)\s*(?:في\s*)?انهي\s*(?:فولدر|مجلد|مسار|حته)|\bpwd\b)", norm, re.IGNORECASE):
        return _make_cmd(raw_text, "current_dir", {}, 0.96)
    if re.search(r"(?:الاي\s*بي|اي\s*بي|عنوان\s*الشبكه|\bip\b)", norm, re.IGNORECASE):
        return _make_cmd(raw_text, "get_ip", {}, 0.96)
    if re.search(r"(?:الجهاز\s*(?:شغال|فاتح)\s*(?:بقاله|من)|الكمبيوتر\s*(?:شغال|فاتح)\s*(?:بقاله|من)|وقت\s*التشغيل|الاب\s*تايم|اب\s*تايم|\buptime\b)", norm, re.IGNORECASE):
        return _make_cmd(raw_text, "system_uptime", {}, 0.96)
    if re.search(r"(?:اسكرين\s*شوت|صور\s*(?:لي\s*)?الشاشه|صوره\s*للشاشه|لقطه\s*(?:ل)?الشاشه|اعمل\s*اسكرين|خد\s*اسكرين|\bscreenshot\b)", norm, re.IGNORECASE):
        return _make_cmd(raw_text, "screenshot", {}, 0.97)

    # 13. Open or Close ALL 20+ Safe Ubuntu Desktop Apps (exact regex)
    is_close = bool(_CLOSE_VERB_RE.search(norm))
    is_open = bool(_OPEN_VERB_RE.search(norm))
    if is_close or is_open:
        for pat, app_key in _AR_APPS:
            if re.search(pat, norm, re.IGNORECASE):
                intent = "close_app" if is_close else "open_app"
                return _make_cmd(raw_text, intent, {"app_name": app_key}, 0.95)

        # 14. Fuzzy token matching for slightly misspelled Whisper app/site names!
        for tok in norm.split():
            if len(tok) < 4:
                continue
            matches = difflib.get_close_matches(tok, _FUZZY_AR_TARGETS.keys(), n=1, cutoff=0.72)
            if matches:
                target_intent, target_ents = _FUZZY_AR_TARGETS[matches[0]]
                final_intent = "close_app" if (is_close and target_intent == "open_app" and "url" not in target_ents) else target_intent
                return _make_cmd(raw_text, final_intent, dict(target_ents), 0.88)

    # 15. Free-form Egyptian Arabic semantic fallback!
    return _semantic_egyptian_fallback(raw_text, norm)
