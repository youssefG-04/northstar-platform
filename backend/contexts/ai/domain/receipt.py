"""Reading a receipt (S1.11 part 3; F15): what a model, or the text printed on a receipt, suggests for an expense.

Pure Python. Nothing read is trusted: a model's reading and a receipt's text are both checked here. A value that fails
a check is left out, so the person types it; it is never guessed or corrected.

- **The model's reading** follows `SCHEMA`. Each value is checked: a total that is a positive amount with at most two
  decimals, a date that is neither in the future nor more than a year old, a currency the organization uses, a
  category the expense form offers, and a merchant name as plain text.
- **A receipt's text** (when no model reads it, Tesseract does): rules find the total on the line that says so
  ("Total", "الإجمالي", ...; not the subtotal or the tax), the first date written as a date (day first, as in Egypt),
  and a currency by its code or sign. They never pick a category.
"""

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

MAX_AMOUNT = Decimal("10000000")
OLDEST = timedelta(days=366)
MERCHANT_LENGTH = 120

SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "readable": {"type": "boolean", "description": "false when this is not a receipt or cannot be read"},
        "merchant": {"type": "string", "description": "the shop or company name as printed; empty if none"},
        "date": {"type": "string", "description": "the date of purchase, YYYY-MM-DD; empty if none"},
        "total": {"type": "string", "description": "the total paid, tax included, digits with a dot: 1250.50"},
        "currency": {"type": "string", "description": "ISO 4217 code such as EGP; empty if not shown"},
        "category": {"type": "string", "description": "one of the categories given, or empty when unsure"},
    },
    "required": ["readable", "merchant", "date", "total", "currency", "category"],
    "additionalProperties": False,
}


@dataclass(frozen=True)
class Reading:
    merchant: str = ""
    spent_on: date | None = None
    amount: Decimal | None = None
    currency: str = ""
    category: str = ""

    @property
    def useful(self) -> bool:
        """Worth showing: it has the total or the date. A name alone saves nobody any typing."""
        return self.amount is not None or self.spent_on is not None


# shared checks ----------------------------------------------------------------------------------------------------

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫٬", "01234567890123456789.,")


def latin_digits(text: str) -> str:
    """Arabic-Indic and Persian digits, and the Arabic decimal and thousands signs, as Latin ones."""
    return text.translate(_DIGITS)


def amount(value: str) -> Decimal | None:
    """A positive amount with at most two decimals ("1,250.50", "١٬٢٥٠٫٥٠"), or None."""
    text = latin_digits(value).strip().replace(",", "").replace(" ", "")
    if not re.fullmatch(r"\d+(\.\d{1,2})?", text):
        return None
    try:
        n = Decimal(text)
    except InvalidOperation:
        return None
    return n.quantize(Decimal("0.01")) if Decimal(0) < n <= MAX_AMOUNT else None


def plausible(day: date | None, today: date) -> date | None:
    return day if day is not None and today - OLDEST <= day <= today + timedelta(days=1) else None


def plain(text: str) -> str:
    """One line of printable text: control and format characters (bidi overrides included) removed."""
    kept = "".join(" " if unicodedata.category(c)[0] in "CZ" else c for c in text)
    return " ".join(kept.split())[:MERCHANT_LENGTH]


# the model's reading ----------------------------------------------------------------------------------------------


def _iso_day(value: str) -> date | None:
    try:
        return date.fromisoformat(latin_digits(value).strip())
    except ValueError:
        return None


def checked(raw: Any, *, today: date, currencies: Sequence[str], categories: Sequence[str]) -> Reading:
    """The model's reading, keeping only the values that pass their checks. Anything else is an empty reading."""
    if not isinstance(raw, dict) or raw.get("readable") is not True:
        return Reading()

    def text(key: str) -> str:
        value = raw.get(key)
        return value if isinstance(value, str) else ""

    currency = text("currency").strip().upper()
    category = text("category").strip().lower()
    return Reading(
        merchant=plain(text("merchant")),
        spent_on=plausible(_iso_day(text("date")), today),
        amount=amount(text("total")),
        currency=currency if currency in currencies else "",
        category=category if category in categories else "",
    )


# a receipt's text -------------------------------------------------------------------------------------------------

_NUMBER = re.compile(r"(?<![\d.])(\d{1,3}(?:,\d{3})+|\d+)(\.\d{1,2})?(?![\d])")


def _words(*words: str) -> re.Pattern[str]:
    """Latin words match whole; Arabic ones anywhere, since Arabic joins prefixes to its words (بالإجمالي)."""
    parts = [rf"(?<![a-z]){re.escape(w)}(?![a-z])" if w.isascii() else re.escape(w) for w in words]
    return re.compile("|".join(parts))


_TOTALS = (  # strongest first: the first kind of line found decides
    _words("grand total", "total due", "amount due", "balance due", "net total", "المستحق", "صافي المبلغ"),
    _words("total", "الإجمالي", "الاجمالي", "إجمالي", "اجمالي", "الإجمالى", "الاجمالى", "المجموع", "الصافي", "المطلوب"),
)
_NOT_TOTALS = _words(
    *("subtotal", "sub total", "sub-total", "tax", "vat", "service", "discount", "tip", "change", "cash"),
    *("الفرعي", "ضريبة", "الضريبة", "خدمة", "الخدمة", "خصم", "الخصم", "الباقي", "نقدا"),
)
_CURRENCIES = (  # (code, how it is printed); checked in this order
    ("EGP", _words("egp", "le", "l.e", "l.e.", "e£", "ج.م", "جم", "جنيه")),
    ("SAR", _words("sar", "ر.س", "ريال سعودي", "ريال", "﷼")),
    ("AED", _words("aed", "د.إ", "درهم")),
    ("KWD", _words("kwd", "د.ك")),
    ("QAR", _words("qar", "ر.ق")),
    ("USD", _words("usd", "us$", "$")),
    ("EUR", _words("eur", "€")),
    ("GBP", _words("gbp", "£")),
)
_DAY_FIRST = re.compile(r"(?<!\d)(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4}|\d{2})(?!\d)")
_YEAR_FIRST = re.compile(r"(?<!\d)(\d{4})[/.\-](\d{1,2})[/.\-](\d{1,2})(?!\d)")


def _total(lines: Sequence[str]) -> Decimal | None:
    for kind in _TOTALS:
        found = None
        for line in lines:
            low = line.casefold()
            if kind.search(low) and not _NOT_TOTALS.search(low):
                numbers = [n for m in _NUMBER.finditer(line) if (n := amount(m.group(0))) is not None]
                if numbers:
                    found = numbers[-1]  # the amount ends its line; the last such line is the total
        if found is not None:
            return found
    return None


def _day(text: str, today: date) -> date | None:
    for m in _YEAR_FIRST.finditer(text):
        try:
            if found := plausible(date(int(m[1]), int(m[2]), int(m[3])), today):
                return found
        except ValueError:
            continue
    for m in _DAY_FIRST.finditer(text):
        year = int(m[3]) + (2000 if len(m[3]) == 2 else 0)
        try:
            if found := plausible(date(year, int(m[2]), int(m[1])), today):
                return found
        except ValueError:
            continue
    return None


def _currency(text: str, currencies: Sequence[str]) -> str:
    low = text.casefold()
    return next((code for code, signs in _CURRENCIES if code in currencies and signs.search(low)), "")


def _merchant(lines: Sequence[str]) -> str:
    """The first line that reads as a name: mostly letters, not a date, a number or a total."""
    for line in lines[:5]:
        letters = sum(c.isalpha() for c in line)
        named = letters >= 3 and letters >= len(line.replace(" ", "")) / 2 and not _DAY_FIRST.search(line)
        if named and not any(kind.search(line.casefold()) for kind in _TOTALS):
            return plain(line)
    return ""


def from_text(text: str, *, today: date, currencies: Sequence[str]) -> Reading:
    """What the rules find in a receipt's text (Tesseract's output)."""
    normal = latin_digits(text)
    lines = [plain(line) for line in normal.splitlines()]
    lines = [line for line in lines if line]
    return Reading(
        merchant=_merchant(lines),
        spent_on=_day(normal, today),
        amount=_total(lines),
        currency=_currency(normal, currencies),
    )
