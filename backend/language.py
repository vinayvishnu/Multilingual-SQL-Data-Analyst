import unicodedata
from typing import Dict

# Major-10 Eighth-Schedule languages in scope (+ English + romanized).
LANGUAGES: Dict[str, dict] = {
    "hi": {"name": "Hindi", "native": "हिन्दी", "script_ranges": [(0x0900, 0x097F)], "rtl": False},
    "mr": {"name": "Marathi", "native": "मराठी", "script_ranges": [(0x0900, 0x097F)], "rtl": False},
    "bn": {"name": "Bengali", "native": "বাংলা", "script_ranges": [(0x0980, 0x09FF)], "rtl": False},
    "ta": {"name": "Tamil", "native": "தமிழ்", "script_ranges": [(0x0B80, 0x0BFF)], "rtl": False},
    "te": {"name": "Telugu", "native": "తెలుగు", "script_ranges": [(0x0C00, 0x0C7F)], "rtl": False},
    "kn": {"name": "Kannada", "native": "ಕನ್ನಡ", "script_ranges": [(0x0C80, 0x0CFF)], "rtl": False},
    "ml": {"name": "Malayalam", "native": "മലയാളം", "script_ranges": [(0x0D00, 0x0D7F)], "rtl": False},
    "gu": {"name": "Gujarati", "native": "ગુજરાતી", "script_ranges": [(0x0A80, 0x0AFF)], "rtl": False},
    "pa": {"name": "Punjabi", "native": "ਪੰਜਾਬੀ", "script_ranges": [(0x0A00, 0x0A7F)], "rtl": False},
    "ur": {"name": "Urdu", "native": "اردو", "script_ranges": [(0x0600, 0x06FF), (0x0750, 0x077F)], "rtl": True},
    "en": {"name": "English", "native": "English", "script_ranges": [(0x0041, 0x005A), (0x0061, 0x007A)], "rtl": False},
}

ROMANIZED_HINTS = {
    "pichle", "mahine", "bikri", "dikhao", "batao", "mujhe", "kitna", "kitni",
    "kitne", "hisab", "sabse", "zyada", "jyada", "pehle", "saal", "kaun",
    "kahan", "kya", "kul", "becha", "kharida", "grahak", "shehar", "rajya",
    "har", "mahina", "hafta", "din", "kamai", "munafa",
}


def detect_language_script(text: str) -> str:
    """Cheap Unicode-script detection. Returns a language code or 'romanized'/'en'."""
    counts: Dict[str, int] = {}
    has_ascii_letters = False
    has_non_ascii_letters = False
    for ch in text:
        if not ch.isalpha():
            continue
        cp = ord(ch)
        if cp < 128:
            has_ascii_letters = True
        else:
            has_non_ascii_letters = True
        for code, meta in LANGUAGES.items():
            if code == "en":
                continue
            for lo, hi in meta["script_ranges"]:
                if lo <= cp <= hi:
                    counts[code] = counts.get(code, 0) + 1
                    break

    if counts:
        ranked = sorted(counts.items(), key=lambda kv: -kv[1])
        top_code, _ = ranked[0]
        if top_code in ("hi", "mr"):
            return "hi"
        return top_code

    if has_ascii_letters and not has_non_ascii_letters:
        words = set(text.lower().split())
        if words & ROMANIZED_HINTS:
            return "romanized"
        return "en"
    if has_ascii_letters:
        return "en"
    return "en"


def language_label(code: str) -> str:
    meta = LANGUAGES.get(code)
    if meta:
        return f"{meta['name']} ({meta['native']})"
    if code == "romanized":
        return "Hinglish / Romanized Indian Language"
    return "English"
