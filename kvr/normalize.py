"""Bring Uzbek (latin/cyrillic) and Russian text to one simple latin form, so one pattern covers every spelling."""
import re
import unicodedata

_CY = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo", "ж": "j", "з": "z", "и": "i", "й": "y",
    "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f",
    "х": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sh", "ъ": "", "ы": "i", "ь": "", "э": "e", "ю": "yu", "я": "ya",
    "ў": "o", "қ": "k", "ғ": "g", "ҳ": "h", "і": "i",
}
_LAT = {"q": "k", "x": "h", "w": "sh", "ç": "ch", "ş": "sh", "ı": "i", "ö": "o", "ğ": "g", "ü": "u"}
_TABLE = str.maketrans({**_CY, **_LAT})
_APOS = re.compile(r"[’‘'`ʻʼ´ʹ]")
_INVISIBLE = re.compile(r"[​-‏⁠-⁯﻿️­]")


def clean(text: str) -> str:
    """Readable text without invisible characters (some bots hide tracking codes in them)."""
    text = _INVISIBLE.sub("", text.replace(" ", " "))
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n\s*\n\s*(\n\s*)*", "\n\n", text).strip()


def norm(text: str) -> str:
    # NFKC turns fancy letters (𝗡𝗮𝗿𝘅𝗶) and keycap digits into plain ones
    text = unicodedata.normalize("NFKC", _INVISIBLE.sub("", text)).replace("⃣", "").replace("💲", "$").replace("💵", " ").lower()
    text = _APOS.sub("", text).translate(_TABLE)
    return re.sub(r"[ \t ]+", " ", text)
