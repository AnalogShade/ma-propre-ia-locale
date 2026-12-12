"""Choix d'une langue reconnue par le modèle de transcription."""

import re
import unicodedata
from tkinter import ttk

from ui import neon_theme as neon


_AUTOMATIC = "Automatique"
_LANGUAGE_TAG = re.compile(r"([a-z]{2,3})(?:[-_][a-z0-9]{2,8})+")

# Noms français, anglais et locaux de CLDR, obtenus via Intl.DisplayNames.
_LANGUAGE_NAMES = {
    "af": ("afrikaans", "Afrikaans", "Afrikaans"),
    "am": ("amharique", "Amharic", "አማርኛ"),
    "ar": ("arabe", "Arabic", "العربية"),
    "as": ("assamais", "Assamese", "assamais"),
    "az": ("azerbaïdjanais", "Azerbaijani", "azərbaycan"),
    "ba": ("ba", "ba", "ba"),
    "be": ("biélorusse", "Belarusian", "biélorusse"),
    "bg": ("bulgare", "Bulgarian", "български"),
    "bn": ("bengali", "Bangla", "বাংলা"),
    "bo": ("bo", "bo", "bo"),
    "br": ("breton", "Breton", "breton"),
    "bs": ("bosniaque", "Bosnian", "bosanski"),
    "ca": ("catalan", "Catalan", "català"),
    "cs": ("tchèque", "Czech", "čeština"),
    "cy": ("gallois", "Welsh", "gallois"),
    "da": ("danois", "Danish", "dansk"),
    "de": ("allemand", "German", "Deutsch"),
    "el": ("grec", "Greek", "Ελληνικά"),
    "en": ("anglais", "English", "English"),
    "es": ("espagnol", "Spanish", "español"),
    "et": ("estonien", "Estonian", "eesti"),
    "eu": ("basque", "Basque", "basque"),
    "fa": ("persan", "Persian", "فارسی"),
    "fi": ("finnois", "Finnish", "suomi"),
    "fo": ("féroïen", "Faroese", "féroïen"),
    "fr": ("français", "French", "français"),
    "gl": ("galicien", "Galician", "galicien"),
    "gu": ("goudjarati", "Gujarati", "ગુજરાતી"),
    "ha": ("haoussa", "Hausa", "haoussa"),
    "haw": ("hawaïen", "Hawaiian", "hawaïen"),
    "he": ("hébreu", "Hebrew", "עברית"),
    "hi": ("hindi", "Hindi", "हिन्दी"),
    "hr": ("croate", "Croatian", "hrvatski"),
    "ht": ("créole haïtien", "Haitian Creole", "créole haïtien"),
    "hu": ("hongrois", "Hungarian", "magyar"),
    "hy": ("arménien", "Armenian", "arménien"),
    "id": ("indonésien", "Indonesian", "Indonesia"),
    "is": ("islandais", "Icelandic", "islandais"),
    "it": ("italien", "Italian", "italiano"),
    "ja": ("japonais", "Japanese", "日本語"),
    "jw": ("javanais", "Javanese", "javanais"),
    "ka": ("géorgien", "Georgian", "géorgien"),
    "kk": ("kazakh", "Kazakh", "қазақ тілі"),
    "km": ("khmer", "Khmer", "khmer"),
    "kn": ("kannada", "Kannada", "ಕನ್ನಡ"),
    "ko": ("coréen", "Korean", "한국어"),
    "la": ("latin", "Latin", "latin"),
    "lb": ("luxembourgeois", "Luxembourgish", "luxembourgeois"),
    "ln": ("lingala", "Lingala", "lingala"),
    "lo": ("lao", "Lao", "lao"),
    "lt": ("lituanien", "Lithuanian", "lietuvių"),
    "lv": ("letton", "Latvian", "latviešu"),
    "mg": ("malgache", "Malagasy", "malgache"),
    "mi": ("maori", "Māori", "maori"),
    "mk": ("macédonien", "Macedonian", "macédonien"),
    "ml": ("malayalam", "Malayalam", "മലയാളം"),
    "mn": ("mongol", "Mongolian", "mongol"),
    "mr": ("marathi", "Marathi", "मराठी"),
    "ms": ("malais", "Malay", "Melayu"),
    "mt": ("maltais", "Maltese", "maltais"),
    "my": ("birman", "Burmese", "birman"),
    "ne": ("népalais", "Nepali", "népalais"),
    "nl": ("néerlandais", "Dutch", "Nederlands"),
    "nn": ("norvégien nynorsk", "Norwegian Nynorsk", "norvégien nynorsk"),
    "no": ("norvégien", "Norwegian", "norsk"),
    "oc": ("occitan", "Occitan", "occitan"),
    "pa": ("pendjabi", "Punjabi", "ਪੰਜਾਬੀ"),
    "pl": ("polonais", "Polish", "polski"),
    "ps": ("pachto", "Pashto", "pachto"),
    "pt": ("portugais", "Portuguese", "português"),
    "ro": ("roumain", "Romanian", "română"),
    "ru": ("russe", "Russian", "русский"),
    "sa": ("sanskrit", "Sanskrit", "sanskrit"),
    "sd": ("sindhi", "Sindhi", "سنڌي"),
    "si": ("cingalais", "Sinhala", "cingalais"),
    "sk": ("slovaque", "Slovak", "slovenčina"),
    "sl": ("slovène", "Slovenian", "slovenščina"),
    "sn": ("shona", "Shona", "shona"),
    "so": ("somali", "Somali", "somali"),
    "sq": ("albanais", "Albanian", "albanais"),
    "sr": ("serbe", "Serbian", "српски"),
    "su": ("soundanais", "Sundanese", "soundanais"),
    "sv": ("suédois", "Swedish", "svenska"),
    "sw": ("swahili", "Swahili", "Kiswahili"),
    "ta": ("tamoul", "Tamil", "தமிழ்"),
    "te": ("télougou", "Telugu", "తెలుగు"),
    "tg": ("tadjik", "Tajik", "tadjik"),
    "th": ("thaï", "Thai", "ไทย"),
    "tk": ("turkmène", "Turkmen", "turkmène"),
    "tl": ("filipino", "Filipino", "Filipino"),
    "tr": ("turc", "Turkish", "Türkçe"),
    "tt": ("tatar", "Tatar", "tatar"),
    "uk": ("ukrainien", "Ukrainian", "українська"),
    "ur": ("ourdou", "Urdu", "اردو"),
    "uz": ("ouzbek", "Uzbek", "o‘zbek"),
    "vi": ("vietnamien", "Vietnamese", "Tiếng Việt"),
    "yi": ("yiddish", "Yiddish", "yiddish"),
    "yo": ("yoruba", "Yoruba", "yoruba"),
    "zh": ("chinois", "Chinese", "中文"),
    "yue": ("cantonais", "Cantonese", "cantonais"),
}


def _supported_codes():
    try:
        from faster_whisper.tokenizer import _LANGUAGE_CODES
    except ImportError:
        # Permet de préparer les réglages avant l'installation des dépendances vocales.
        return _LANGUAGE_NAMES
    return _LANGUAGE_CODES


def _search_key(value):
    decomposed = unicodedata.normalize("NFKD", value.strip().casefold())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


class SpeechLanguagePicker(ttk.Combobox):
    """Liste consultable par nom, nom local ou code de langue."""

    def __init__(self, parent, language):
        choices = {}
        for code in _supported_codes():
            localized, english, native = _LANGUAGE_NAMES.get(code, (code, code, code))
            label = localized[0].upper() + localized[1:]
            if _search_key(native) != _search_key(localized):
                label = f"{label} ({native})"
            choices[label] = (code, tuple(map(_search_key, (label, localized, english, native, code))))
        self._choices = {_AUTOMATIC: (None, ("automatique", "automatic", "auto"))}
        self._choices.update(sorted(choices.items(), key=lambda choice: _search_key(choice[0])))

        style = ttk.Style(parent)
        style.configure(
            "SpeechLanguage.TCombobox", fieldbackground=neon.FIELD, background=neon.PANEL,
            foreground=neon.TEXT, bordercolor=neon.BORDER, arrowcolor=neon.BLUE, insertcolor=neon.TEXT,
        )
        super().__init__(
            parent, style="SpeechLanguage.TCombobox", values=tuple(self._choices),
            width=34, height=10, postcommand=self._filter,
        )
        self.set(next((label for label, (code, _) in self._choices.items() if code == language), _AUTOMATIC))

    def _filter(self):
        query = self.get().strip()
        choices = tuple(self._choices) if not query or query in self._choices else self._matches(query)
        self.configure(values=choices)

    def _matches(self, query):
        key = _search_key(query)
        locale = _LANGUAGE_TAG.fullmatch(key)
        exact = []
        partial = []
        for label, (code, names) in self._choices.items():
            if key in names or (locale and code == locale.group(1)):
                exact.append(label)
            elif any(
                name.startswith(key) or (len(name) > 2 and key.startswith(name + " "))
                for name in names
            ):
                partial.append(label)
        return exact or partial

    def get_language(self) -> str | None:
        query = self.get().strip()
        if not query:
            return None
        if query in self._choices:
            return self._choices[query][0]
        matches = self._matches(query)
        if len(matches) == 1:
            return self._choices[matches[0]][0]
        raise ValueError("Sélectionnez une langue proposée ou « Automatique ».")
