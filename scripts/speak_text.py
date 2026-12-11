"""Speech-text normalization for audiobook rendering (imported into build_audio).

Two views of every sentence:
- read_text: display words for alignment + manifest. These are the page's
  words by design: both come from reader_text.read_text (P14, 2026-10-06).
- speak_text: expanded words (citations, abbreviations) actually sent to TTS.
"""
import re

import reader_text

BIBLE_BOOKS = {
    "gen": "Genesis", "genesis": "Genesis",
    "exod": "Exodus", "ex": "Exodus", "exodus": "Exodus",
    "lev": "Leviticus", "leviticus": "Leviticus",
    "num": "Numbers", "numbers": "Numbers",
    "deut": "Deuteronomy", "deuteronomy": "Deuteronomy",
    "josh": "Joshua", "joshua": "Joshua",
    "judg": "Judges", "judges": "Judges",
    "ruth": "Ruth",
    "sam": "Samuel", "samuel": "Samuel",
    "kgs": "Kings", "kings": "Kings",
    "chr": "Chronicles", "chronicles": "Chronicles",
    "ezra": "Ezra", "neh": "Nehemiah", "nehemiah": "Nehemiah",
    "est": "Esther", "esther": "Esther",
    "job": "Job",
    "ps": "Psalm", "psa": "Psalm", "psalm": "Psalm", "psalms": "Psalm",
    "prov": "Proverbs", "proverbs": "Proverbs",
    "eccl": "Ecclesiastes", "ecclesiastes": "Ecclesiastes",
    "song of songs": "Song of Songs",
    "isa": "Isaiah", "isaiah": "Isaiah",
    "jer": "Jeremiah", "jeremiah": "Jeremiah",
    "lam": "Lamentations", "lamentations": "Lamentations",
    "ezek": "Ezekiel", "ezk": "Ezekiel", "ezekiel": "Ezekiel",
    "dan": "Daniel", "daniel": "Daniel",
    "hos": "Hosea", "hosea": "Hosea",
    "joel": "Joel", "amos": "Amos", "am": "Amos",
    "obad": "Obadiah", "obadiah": "Obadiah",
    "jon": "Jonah", "jonah": "Jonah",
    "mic": "Micah", "micah": "Micah",
    "nah": "Nahum", "nahum": "Nahum",
    "hab": "Habakkuk", "habakkuk": "Habakkuk",
    "zeph": "Zephaniah", "zephaniah": "Zephaniah",
    "hag": "Haggai", "haggai": "Haggai",
    "zech": "Zechariah", "zechariah": "Zechariah",
    "mal": "Malachi", "malachi": "Malachi",
    "mt": "Matthew", "matt": "Matthew", "matthew": "Matthew",
    "mk": "Mark", "mark": "Mark",
    "lk": "Luke", "luke": "Luke",
    "jn": "John", "john": "John",
    "acts": "Acts", "ac": "Acts",
    "rom": "Romans", "romans": "Romans",
    "cor": "Corinthians", "corinthians": "Corinthians",
    "gal": "Galatians", "galatians": "Galatians",
    "eph": "Ephesians", "ephesians": "Ephesians",
    "phil": "Philippians", "philippians": "Philippians",
    "col": "Colossians", "colossians": "Colossians",
    "thess": "Thessalonians", "thessalonians": "Thessalonians",
    "tim": "Timothy", "timothy": "Timothy",
    "tit": "Titus", "titus": "Titus",
    "phlm": "Philemon", "philemon": "Philemon",
    "heb": "Hebrews", "hebrews": "Hebrews",
    "jas": "James", "james": "James",
    "pet": "Peter", "peter": "Peter",
    "jude": "Jude", "jud": "Jude",
    "rev": "Revelation", "revelation": "Revelation",
    # Deuterocanonical books (QC gate repair spec 2026-12-05 class F4; 11 Dec 2026): without them
    # "(Sirach 13:1)" was spoken "thirteen,one" and the listeners wrote "Sirach 131" (NUMBER_MERGED).
    # Full names only: "Wisdom" and short forms are ordinary words in prose.
    "sirach": "Sirach", "ecclesiasticus": "Ecclesiasticus", "baruch": "Baruch",
    "tobit": "Tobit", "judith": "Judith", "maccabees": "Maccabees",
}
ORDINALS = {"1": "First", "2": "Second", "3": "Third"}

_BOOK_ALT = "|".join(sorted((re.escape(k) for k in BIBLE_BOOKS), key=len, reverse=True))
REF_RE = re.compile(
    r"\b((?:[123]|First|Second|Third)\s+)?(" + _BOOK_ALT + r")\.?\s+(\d+)(?:\s*:\s*(\d+(?:\s*-\s*\d+)?))?",
    re.IGNORECASE,
)

BRACKET_RE = re.compile(r"\[\[(.*?)\s*>>.*?(\]\])")


def _expand_ref(m: "re.Match") -> str:
    num, book, chap, verse = m.group(1), m.group(2), m.group(3), m.group(4)
    full = BIBLE_BOOKS[book.lower()]
    out = ""
    if num:
        num = num.strip()
        out += ORDINALS.get(num, num) + " "
    out += full + " " + chap
    if verse:
        out += " verse " + re.sub(r"\s*-\s*", " to ", verse)
    return out


def read_text(text: str) -> str:
    """Display words: the reader page's words for one paragraph."""
    return reader_text.read_text(text)


def legacy_read_text(text: str) -> str:
    """The pre-2026-10-06 cleaner (link markup and every '<' '>' dropped).
    Only for callers whose cache keys hang on the old words (doctrine_map)."""
    text = BRACKET_RE.sub(lambda m: m.group(1), text)
    text = text.replace("<", "").replace(">", "")
    return re.sub(r"\s+", " ", text).strip()


# A source chunk that splits a sentence ends "...for one must follow…" and the next
# chunk opens "Cyril: …the good record". On the page the label and ellipsis mark the seam;
# read aloud, the listener heard the speaker label in the middle of a sentence (video audit
# 9 Dec 2026, 42 high rows on 11 public videos). A label followed by "…" is never a change
# of speaker, so it is not spoken. The trailing "…" stays: in fragment collections it marks
# a real break in the text. Spoken text only; the page and manifest keep both.
CONT_LABEL_RE = re.compile(r"^\s*[A-Z][\w’'.-]*(?:\s+[A-Z][\w’'.-]*){0,2}\s*:\s*(?:…|\.\.\.)\s*")


def spoken_seam(text: str) -> str:
    """Drop a continuation's leading "Speaker: …", so a sentence split across two chunks
    is not interrupted by the speaker's name."""
    return CONT_LABEL_RE.sub("", text, count=1)


# Greek script reached the engine as letters: Origen, On Prayer read "εὐχή" as "Epsilon
# letter 1 F 5 0 Chi Eta" (video audit 9 Dec 2026, 5 high rows on -EHXnbXYCHs). Spoken text
# gets a plain transliteration (εὐχή -> euche, προσευχή -> proseuche); the page keeps the Greek.
_GREEK_PAIRS = [("γγ", "ng"), ("γκ", "nk"), ("γξ", "nx"), ("γχ", "nch"),
                ("αυ", "au"), ("ευ", "eu"), ("ηυ", "eu"), ("ου", "ou"), ("υι", "ui")]
_GREEK_ONE = dict(zip("αβγδεζηθικλμνξοπρσςτυφχψω",
                      ["a", "b", "g", "d", "e", "z", "e", "th", "i", "k", "l", "m", "n", "x", "o",
                       "p", "r", "s", "s", "t", "y", "ph", "ch", "ps", "o"]))
GREEK_WORD_RE = re.compile(r"[\u0370-\u03ff\u1f00-\u1fff\u0300-\u036f]+")


def _greek_word(word: str) -> str:
    import unicodedata
    d = unicodedata.normalize("NFD", word)
    rough = "\u0314" in d[:4]
    base = "".join(c for c in d if not unicodedata.combining(c))
    cap = base[:1].isupper()
    low = base.lower()
    out, i = "", 0
    while i < len(low):
        pair = low[i:i + 2]
        hit = next((lat for gr, lat in _GREEK_PAIRS if gr == pair), None)
        if hit:
            out += hit; i += 2; continue
        out += _GREEK_ONE.get(low[i], "" if low[i] in "\u0374\u0375\u037e\u0387" else low[i]); i += 1
    if out.startswith("r") and rough:
        out = "rh" + out[1:]
    elif rough:
        out = "h" + out
    return out.capitalize() if cap else out


def spoken_greek(text: str) -> str:
    """Transliterate Greek-script words for the engine (spoken text only)."""
    return GREEK_WORD_RE.sub(lambda m: _greek_word(m.group(0)) if re.search(r"[\u0370-\u03ff\u1f00-\u1fff]", m.group(0)) else m.group(0), text)


def speak_text(text: str) -> str:
    """Spoken words: read_text plus citation/abbreviation expansion."""
    text = read_text(text)
    text = spoken_seam(text)
    text = spoken_greek(text)
    text = REF_RE.sub(_expand_ref, text)
    text = re.sub(r"\bSt\.", "Saint", text)
    text = re.sub(r"\be\.g\.", "for example", text)
    text = re.sub(r"\bi\.e\.", "that is", text)
    text = re.sub(r"\bcf\.", "compare", text)
    text = re.sub(r"\bvv\.", "verses", text)
    text = re.sub(r"\bv\.", "verse", text)
    text = re.sub(r"\bAD\b", "A D", text)
    text = re.sub(r"\bBC\b", "B C", text)
    text = re.sub(r"\bc\.(?=\s*\d)", "circa", text)
    # A lone "<" or ">" is a word on the page ("certainty < knowledge").
    text = text.replace(" < ", " less than ").replace(" > ", " more than ")
    text = text.replace(":", ",")
    return re.sub(r"\s+", " ", text).strip()
