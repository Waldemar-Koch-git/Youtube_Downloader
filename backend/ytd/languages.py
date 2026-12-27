"""The fixed language list of the settings and the matching of language codes."""

# code: (ISO 639-2 tag written into the files, name in the language itself).
# ui/languages.js carries the same codes and names (checked by the tests).
LANGUAGES = {
    'en': ('eng', 'English'), 'de': ('ger', 'Deutsch'), 'fr': ('fre', 'Français'),
    'es': ('spa', 'Español'), 'it': ('ita', 'Italiano'), 'pt': ('por', 'Português'),
    'nl': ('dut', 'Nederlands'), 'pl': ('pol', 'Polski'), 'ru': ('rus', 'Русский'),
    'uk': ('ukr', 'Українська'), 'tr': ('tur', 'Türkçe'), 'ar': ('ara', 'العربية'),
    'fa': ('per', 'فارسی'), 'he': ('heb', 'עברית'), 'ur': ('urd', 'اردو'),
    'hi': ('hin', 'हिन्दी'), 'bn': ('ben', 'বাংলা'), 'pa': ('pan', 'ਪੰਜਾਬੀ'),
    'gu': ('guj', 'ગુજરાતી'), 'mr': ('mar', 'मराठी'), 'ne': ('nep', 'नेपाली'),
    'ta': ('tam', 'தமிழ்'), 'te': ('tel', 'తెలుగు'), 'kn': ('kan', 'ಕನ್ನಡ'),
    'ml': ('mal', 'മലയാളം'), 'si': ('sin', 'සිංහල'), 'zh-Hans': ('chi', '简体中文'),
    'zh-Hant': ('chi', '繁體中文'), 'ja': ('jpn', '日本語'), 'ko': ('kor', '한국어'),
    'vi': ('vie', 'Tiếng Việt'), 'th': ('tha', 'ไทย'), 'id': ('ind', 'Bahasa Indonesia'),
    'ms': ('may', 'Bahasa Melayu'), 'fil': ('fil', 'Filipino'), 'my': ('bur', 'မြန်မာ'),
    'km': ('khm', 'ខ្មែរ'), 'sv': ('swe', 'Svenska'), 'no': ('nor', 'Norsk'),
    'da': ('dan', 'Dansk'), 'fi': ('fin', 'Suomi'), 'is': ('ice', 'Íslenska'),
    'cs': ('cze', 'Čeština'), 'sk': ('slo', 'Slovenčina'), 'hu': ('hun', 'Magyar'),
    'ro': ('rum', 'Română'), 'bg': ('bul', 'Български'), 'el': ('gre', 'Ελληνικά'),
    'sr': ('srp', 'Српски'), 'hr': ('hrv', 'Hrvatski'), 'sl': ('slv', 'Slovenščina'),
    'et': ('est', 'Eesti'), 'lv': ('lav', 'Latviešu'), 'lt': ('lit', 'Lietuvių'),
    'ca': ('cat', 'Català'), 'eu': ('baq', 'Euskara'), 'gl': ('glg', 'Galego'),
    'az': ('aze', 'Azərbaycanca'), 'ka': ('geo', 'ქართული'), 'hy': ('arm', 'Հայերեն'),
    'kk': ('kaz', 'Қазақша'), 'uz': ('uzb', 'Oʻzbek'), 'sw': ('swa', 'Kiswahili'),
    'am': ('amh', 'አማርኛ'), 'af': ('afr', 'Afrikaans'), 'zu': ('zul', 'isiZulu'),
}
_ALIASES = {'iw': 'he', 'in': 'id', 'tl': 'fil', 'nb': 'no'}


def key(code: str) -> str:
    """Comparable form of a language code: 'de-DE' -> 'de', 'zh-TW' -> 'zh-Hant'."""
    if not code:
        return ''
    base, *rest = code.replace('_', '-').split('-')
    base = base.lower()
    if base == 'zh':
        traditional = {'hant', 'tw', 'hk', 'mo'} & {part.lower() for part in rest}
        return 'zh-Hant' if traditional else 'zh-Hans'
    return _ALIASES.get(base, base)


def tag(code: str) -> str:
    """Language tag for the media file, 'und' if unknown."""
    return LANGUAGES[code][0] if code in LANGUAGES else (code if len(code) == 3 else 'und')


def name(code: str) -> str:
    """Name of a language, the code itself if it is not in the list."""
    return LANGUAGES[code][1] if code in LANGUAGES else code


def parse_list(text: str) -> list:
    """'de,en' -> ['de', 'en']; unknown codes and duplicates are dropped."""
    codes = [part.strip() for part in str(text or '').split(',')]
    return list(dict.fromkeys(c for c in codes if c in LANGUAGES))
