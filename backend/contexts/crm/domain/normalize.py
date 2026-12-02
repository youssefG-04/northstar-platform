"""Normalization for duplicate detection and search (ADR-0016; DOMAIN_MODEL §3.4; rule L-1).

Every key is computed here, in one place, for stored values and for search queries alike, so "Nile Foods",
"NILE FOODS LLC" and "nile  foods" meet, and so do "شركة النيل للأغذية" and "النيل للاغذيه".
"""

import re
import unicodedata
from urllib.parse import urlsplit

# Arabic letters folded to one form: alef variants, alef maqsura, taa marbuta, hamza carriers.
_ARABIC_FOLD = str.maketrans(
    {
        "أ": "ا",
        "إ": "ا",
        "آ": "ا",
        "ٱ": "ا",
        "ى": "ي",
        "ة": "ه",
        "ؤ": "و",
        "ئ": "ي",
        "ـ": None,  # tatweel (kashida)
    }
)
# Harakat, tanween, shadda, sukun, superscript alef and Quranic marks.
_ARABIC_MARKS = re.compile("[ؐ-ًؚ-ٰٟۖ-ۭ]")
_NON_WORD = re.compile(r"[\W_]+", re.UNICODE)
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")

# Legal-form words that do not tell two companies apart (after punctuation is removed: "S.A.E." -> "sae").
LEGAL_FORMS = frozenset(
    {
        "co",
        "company",
        "corp",
        "corporation",
        "inc",
        "incorporated",
        "llc",
        "ltd",
        "limited",
        "plc",
        "sae",
        "sa",
        "gmbh",
        "شركه",  # "company" (after folding taa marbuta)
        "شمم",  # ش.م.م (limited liability)
        "ذمم",  # ذ.م.م
        "شم",  # ش.م (joint stock)
    }
)


def fold_digits(text: str) -> str:
    """Arabic-Indic and Eastern Arabic-Indic digits become ASCII digits (NFKC alone does not do this)."""
    return "".join(str(unicodedata.digit(ch)) if ch.isdigit() and not ch.isascii() else ch for ch in text)


def fold(text: str) -> str:
    """Case-, width-, diacritic- and letter-form-insensitive form of any text."""
    text = unicodedata.normalize("NFKC", text).casefold()
    text = _ARABIC_MARKS.sub("", text).translate(_ARABIC_FOLD)
    return fold_digits(text)


def search_key(text: str) -> str:
    """Words only, single-spaced: what search matches against."""
    return " ".join(_NON_WORD.sub(" ", fold(text)).split())


def _compact_punctuation(text: str) -> str:
    # "S.A.E." and "ش.م.م" are single legal-form tokens: drop dots between letters before splitting into words.
    return re.sub(r"(?<=\w)\.(?=\w)", "", text)


def company_name_key(name: str) -> str:
    """Duplicate key for a company name: the folded words without legal-form words."""
    words = search_key(_compact_punctuation(fold(name))).split()
    meaningful = [w for w in words if w not in LEGAL_FORMS]
    return " ".join(meaningful or words)


def normalize_email(value: str) -> str:
    """Lower-cased e-mail. Raises ValueError when it is not an e-mail address."""
    email = unicodedata.normalize("NFKC", value).strip().lower()
    if not _EMAIL.match(email) or len(email) > 254:
        raise ValueError("invalid_email")
    return email


def normalize_phone(value: str) -> str:
    """Digits only, keeping an international "+" ("00" counts as "+"). Raises ValueError outside 6-15 digits.

    No country is assumed: "+20 100 123 4567" and "0100 123 4567" stay different keys.
    """
    text = fold_digits(unicodedata.normalize("NFKC", value)).strip()
    international = text.startswith(("+", "00"))
    digits = re.sub(r"\D", "", text)
    if text.startswith("00"):
        digits = digits[2:]
    if not 6 <= len(digits) <= 15:
        raise ValueError("invalid_phone")
    return ("+" if international else "") + digits


def normalize_website(value: str) -> tuple[str, str]:
    """(URL to store and link to, domain key). Only http and https are accepted, so a stored link can never run
    script. Raises ValueError otherwise."""
    text = unicodedata.normalize("NFKC", value).strip()
    if "://" not in text:
        text = "https://" + text
    parts = urlsplit(text)
    host = (parts.hostname or "").lower().rstrip(".")
    if parts.scheme.lower() not in {"http", "https"} or "." not in host or parts.username or parts.password:
        raise ValueError("invalid_url")
    if not re.fullmatch(r"[\w.-]+", host) or host.startswith(("-", ".")):
        raise ValueError("invalid_url")
    domain = host.removeprefix("www.")
    return parts.geturl(), domain


def normalize_tax_id(value: str) -> str:
    """Upper-case letters and digits only: "123-456-789" and "123 456 789" are the same registration."""
    return re.sub(r"[^0-9A-Z]", "", fold_digits(unicodedata.normalize("NFKC", value)).upper())
