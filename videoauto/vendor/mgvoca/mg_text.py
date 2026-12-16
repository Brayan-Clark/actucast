"""Malagasy front end: text -> letter tokens with a stress feature (mg-voca fork of tiny-voca).

Malagasy spelling is close to one letter per sound, so a token is one letter of the normalized text
(lowercase, accents kept where they change the sound: ô, ñ). The model's transformer learns the few
context rules (ao -> [o], final weak -y/-a, o -> [u]) from data. Stress is a parallel feature from rules:
grave accents mark it explicitly; otherwise the penultimate vowel nucleus, or the antepenultimate before
a weak final syllable (-ka, -tra, -na). Numbers are spelled out in Malagasy (units first).

Every token remembers the index of its letter in ``Phonemized.align_text`` so the character-level CTC
recogniser (fine-tuned Omnilingual ASR) can align letters directly; see align.py.
"""

from dataclasses import dataclass
import hashlib
import json
import re
import unicodedata

FRONTEND_VERSION = "mg-4"
FRONTENDS = ("mg",)
FRONTEND_VARIABLE = "TINY_VOCA_FRONTEND"
PAD, BOS, EOS, SP, UNK = "<pad>", "<bos>", "<eos>", "<sp>", "<unk>"
SPECIALS = (PAD, BOS, EOS, SP, UNK)
PUNCTUATION = (",", ".", "?", "!", ";", ":", '"', "'", "(", ")", "—", "…")
VOWELS = ("a", "e", "i", "y", "o", "ô", "u")
CONSONANTS = ("b", "d", "f", "g", "h", "j", "k", "l", "m", "n", "ñ", "p", "r", "s", "t", "v", "z",
              "c", "q", "w", "x")
PHONES = CONSONANTS + VOWELS
SYMBOLS = SPECIALS + PUNCTUATION + PHONES          # append-only
SYMBOL_TO_ID = {symbol: index for index, symbol in enumerate(SYMBOLS)}
PHONE_SET = frozenset(PHONES)
PHONE_IDS = frozenset(SYMBOL_TO_ID[p] for p in PHONES) | {SYMBOL_TO_ID[UNK]}
VOICELESS = frozenset(("p", "t", "k", "f", "s", "h", "c", "q", "x"))
VOWEL_SET = frozenset(VOWELS)
# letter -> (token, stress from the accent). Grave = stress mark in Malagasy; ô is a different vowel.
LETTERS = {**{c: (c, 0) for c in PHONES},
           "à": ("a", 1), "á": ("a", 1), "â": ("a", 0), "ä": ("a", 0), "è": ("e", 1), "é": ("e", 0), "ê": ("e", 0),
           "ë": ("e", 0), "ì": ("i", 1), "í": ("i", 1), "î": ("i", 0), "ï": ("i", 0), "ỳ": ("y", 1), "ý": ("y", 1),
           "ò": ("o", 1), "ó": ("o", 1), "ö": ("o", 0), "ù": ("u", 1), "ú": ("u", 1), "û": ("u", 0), "ü": ("u", 0),
           "ç": ("s", 0), "ŋ": ("ñ", 0)}
_QUOTES = str.maketrans({"‘": "'", "’": "'", "‚": "'", "‛": "'", "`": "'", "´": "'",
                         "“": '"', "”": '"', "„": '"', "‟": '"', "«": '"', "»": '"',
                         "–": "—", "―": "—", "[": "(", "{": "(", "]": ")", "}": ")"})
_PUNCT = frozenset(PUNCTUATION)
WEAK_ENDINGS = ("ka", "tra", "na")


class NothingToPronounce(ValueError):
    """The text has no word, number or letter to say."""


@dataclass(frozen=True)
class Phonemized:
    symbols: tuple
    ids: tuple
    stress: tuple
    unknown: tuple
    align_text: str = ""     # lowercase letters, spaces and apostrophes: the CTC recogniser's target
    char_index: tuple = ()   # per symbol: index of its letter in align_text, -1 for non-phones

    def __len__(self):
        return len(self.ids)


def frontend():
    return "mg"


def set_frontend(name):
    if name not in FRONTENDS:
        raise ValueError(f"front end must be one of {FRONTENDS}")


def frontend_identity():
    return {"frontend_version": FRONTEND_VERSION, "symbols": list(SYMBOLS), "letters": sorted(LETTERS.items()),
            "weak_endings": WEAK_ENDINGS, "respell": sorted(RESPELL.items()), "abbrev": sorted(ABBREV.items()), "abbrev_keep": sorted(ABBREV_KEEP_DOT.items())}


def frontend_runtime():
    return {"phonemizer": "mg-rules"}


def frontend_fingerprint():
    return hashlib.sha256(json.dumps(frontend_identity(), sort_keys=True, ensure_ascii=False).encode()).hexdigest()


# ---- numbers (units first: 21 = iraika amby roapolo) -------------------------------------------------------
UNITS = ["aotra", "iray", "roa", "telo", "efatra", "dimy", "enina", "fito", "valo", "sivy"]
UNITS_JOIN = ["", "iraika", "roa", "telo", "efatra", "dimy", "enina", "fito", "valo", "sivy"]
TENS = ["", "folo", "roapolo", "telopolo", "efapolo", "dimampolo", "enimpolo", "fitopolo", "valopolo", "sivifolo"]
HUNDREDS = ["", "zato", "roanjato", "telonjato", "efajato", "dimanjato", "eninjato", "fitonjato", "valonjato", "sivinjato"]
BIG = [(10 ** 9, "lavitrisa"), (10 ** 6, "tapitrisa"), (10 ** 5, "hetsy"), (10 ** 4, "alina"), (1000, "arivo")]


def number_words(n):
    if n < 10:
        return UNITS[n]
    parts = []                                   # smallest first
    u, t, h = n % 10, (n // 10) % 10, (n // 100) % 10
    low = ""                                     # units + tens, joined with "amby"
    if t == 1 and u:
        low = f"{UNITS_JOIN[u]} ambin'ny folo"
    else:
        low = " amby ".join(x for x in [UNITS_JOIN[u] if u and (t or h or n >= 1000) else (UNITS[u] if u else ""), TENS[t]] if x)
    if low: parts.append(low)
    if h: parts.append(HUNDREDS[h])
    rest = n // 1000
    big = []
    if rest:
        k = rest % 10                            # thousands digit
        if k: big.append("arivo" if k == 1 else f"{UNITS[k]} arivo")
        for value, word in ((10, "alina"), (100, "hetsy")):
            d = (rest // value) % 10
            if d: big.append(f"{UNITS[d] if d > 1 else 'iray'} {word}")
        m = n // 10 ** 6
        if m: big.append(f"{number_words(m)} tapitrisa")
    joined = " amby ".join(parts) if n < 1000 else " sy ".join(parts)
    pieces = [p for p in [joined] + big if p]
    return " sy ".join(pieces)


MONTHS = ["Janoary", "Febroary", "Martsa", "Aprily", "Mey", "Jona", "Jolay", "Aogositra", "Septambra", "Oktobra",
          "Novambra", "Desambra"]   # CLDR mg locale


def _date(m):
    d, mo, y = int(m[1]), int(m[2]), m[3]
    if not (1 <= d <= 31 and 1 <= mo <= 12):
        return m[0]
    y = int(y) + (2000 if len(y) == 2 else 0) if y else None
    day = "voalohany" if d == 1 else number_words(d)
    return f"{day} {MONTHS[mo - 1]}" + (f" {number_words(y)}" if y else "")


def _phone(m):
    groups = m[0].split()
    return ", ".join(" ".join(UNITS[int(c)] for c in g) if g.startswith("0") else number_words(int(g)) for g in groups)


def ordinal(n):
    """faha- + number words; vowel-initial numbers elide (fahefatra, fahenina, fahiraika); 1st = voalohany."""
    if n == 1: return "voalohany"
    w = number_words(n)
    return "fah" + w if w[0] in "aeiouy" else "faha" + w


ABBREV = {"atoa": "Andriamatoa", "rtoa": "Ramatoa", "rtsk": "Ramatoakely", "dr": "Dokotera", "pr": "Profesora"}   # titles: drop their dot
ABBREV_KEEP_DOT = {"sns": "sy ny sisa"}                                                                          # may end a sentence


def expand_numbers(text):
    def repl(m):
        s = m.group(0).replace(" ", "")
        if "," in s or "." in s:
            a, b = re.split(r"[.,]", s, 1)
            return f"{number_words(int(a))} faingo {' '.join(UNITS[int(c)] for c in b)}"
        return number_words(int(s)) if len(s) <= 12 else " ".join(UNITS[int(c)] for c in s)
    text = re.sub(r"\b0\d{2}(?: \d{2,3}){2,4}\b", _phone, text)                         # 034 12 345 67
    text = re.sub(r"\bfaha-?\s?(\d+)\b", lambda m: ordinal(int(m[1])), text, flags=re.IGNORECASE)   # faha-3 -> fahatelo
    text = re.sub(r"\b(" + "|".join(ABBREV) + r")\.?(?=\s|$)", lambda m: ABBREV[m[1].lower()], text, flags=re.IGNORECASE)
    text = re.sub(r"\b(" + "|".join(ABBREV_KEEP_DOT) + r")\b", lambda m: ABBREV_KEEP_DOT[m[1].lower()], text, flags=re.IGNORECASE)
    text = re.sub(r"\b(?:Ar|MGA)\.?\s?(\d[\d .,]*\d|\d)", lambda m: m[1] + " Ar", text)   # Ar 2500 -> 2500 Ar
    text = re.sub(r"\b\d{1,3}(?:[ .]\d{3})+\b", lambda m: re.sub(r"[ .]", "", m[0]), text)     # 2 500 / 25.000 -> 2500 / 25000
    text = re.sub(r"\b(\d{1,2})[/.](\d{1,2})[/.](\d{2}|\d{4})\b", _date, text)       # 18/11/2026
    text = re.sub(r"(\d)\s?(?:Ar|MGA)\b", r"\1 ariary", text)
    text = re.sub(r"(\d{1,2})[:h](\d{2})", lambda m: f"{number_words(int(m[1]))} ora sy {number_words(int(m[2]))} minitra", text)
    text = re.sub(r"(\d+)\s?%", lambda m: f"{number_words(int(m[1]))} isan-jato", text)
    return re.sub(r"\d+(?:[.,]\d+)?", repl, text)


# French/English app words respelled in Malagasy orthography (read as Malagasy speakers say them). Keys lowercase.
RESPELL = {
    "paramètres": "paramètra", "paramètre": "paramètra", "parametres": "paramètra", "wifi": "waify", "wi-fi": "waify",
    "bluetooth": "blotota", "email": "imely", "e-mail": "imely", "mail": "mely", "whatsapp": "watsapy", "facebook": "fesboky",
    "messenger": "mesenjera", "mvola": "emvola", "orange": "oranjy", "money": "mony", "airtel": "ertely", "telma": "telma",
    "crédit": "kredy", "credit": "kredy", "code": "kaody", "pin": "piny", "promo": "pirômô", "panier": "panie",
    "ok": "okey", "okay": "okey", "internet": "internety", "application": "aplikasiô", "app": "apy", "mode": "môda",
    "bonjour": "bonjora", "merci": "mersy", "taxi": "taksy", "gps": "jy py esy", "sms": "esy emy esy", "pdf": "py dy efa",
    "selfie": "selfy", "video": "vidéo", "vidéo": "videô", "photo": "fôtô", "contact": "kôntakta", "menu": "meny",
    "kg": "kilao", "km": "kilometatra", "cm": "santimetatra", "mn": "minitra",
}
_RESPELL_RE = re.compile(r"(?<![\w-])(" + "|".join(sorted(map(re.escape, RESPELL), key=len, reverse=True)) + r")(?![\w-])", re.IGNORECASE)


def respell(text):
    return _RESPELL_RE.sub(lambda m: RESPELL[m[0].lower()], text)


def normalize_text(text):
    text = unicodedata.normalize("NFC", unicodedata.normalize("NFKC", text)).translate(_QUOTES)
    text = re.sub(r"\.{3,}", "…", text)
    text = re.sub(r"-{2,}|\s-\s", "—", text)
    text = expand_numbers(text)
    text = respell(text)
    return re.sub(r"\s+", " ", text).strip()


def word_stress(letters):
    """letters: list of (token, accent_stress). Returns per-letter stress (1 on one vowel)."""
    if any(s for _, s in letters):
        return [s for _, s in letters]
    toks = [t for t, _ in letters]
    nuclei = [i for i, t in enumerate(toks) if t in VOWEL_SET]   # every vowel letter counts as a syllable
    out = [0] * len(toks)
    if len(nuclei) < 2:                          # monosyllables (ny, sy, no, fa...) stay unstressed
        return out
    word = "".join(toks)
    pick = -2 if len(nuclei) >= 2 else -1
    if len(nuclei) >= 3 and word.endswith(WEAK_ENDINGS):
        pick = -3
    out[nuclei[pick]] = 1
    return out


def phonemize(text):
    if not isinstance(text, str) or not text.strip():
        raise ValueError("text must not be empty")
    text = normalize_text(text)
    symbols, stress, unknown, cidx = [BOS], [0], [], [-1]
    align = []
    words = re.findall(r"[^\W\d_]+(?:['-][^\W\d_]+)*|[%s]" % re.escape("".join(PUNCTUATION)), text)
    for w in words:
        if w in _PUNCT:
            if symbols[-1] != w:
                symbols.append(w); stress.append(0); cidx.append(-1)
            continue
        if symbols[-1] in PHONE_SET or symbols[-1] == UNK:
            symbols.append(SP); stress.append(0); cidx.append(-1)
        if align: align.append(" ")
        letters, pos = [], []
        for ch in w.lower():
            if ch in "'-":
                align.append(ch if ch == "'" else " "); continue
            tok = LETTERS.get(ch)
            if tok is None:
                base = "".join(c for c in unicodedata.normalize("NFD", ch) if not unicodedata.combining(c))
                tok = LETTERS.get(base)
            if tok is None:
                unknown.append(ch); continue
            pos.append(len(align)); align.append(ch); letters.append(tok)
        for (t, _), s, p in zip(letters, word_stress(letters), pos):
            symbols.append(t); stress.append(s); cidx.append(p)
    symbols.append(EOS); stress.append(0); cidx.append(-1)
    if not any(s in PHONE_SET for s in symbols):
        raise NothingToPronounce("the text has nothing to pronounce")
    return Phonemized(tuple(symbols), tuple(SYMBOL_TO_ID[s] for s in symbols), tuple(stress), tuple(unknown),
                      "".join(align), tuple(cidx))


def is_phone(token_ids):
    return [int(i) in PHONE_IDS for i in token_ids]
