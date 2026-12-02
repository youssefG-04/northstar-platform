"""Money in files (ADR-0021): amounts are stored in minor units; spreadsheets show major units."""

from decimal import Decimal, InvalidOperation

# ISO 4217 minor units that are not 2 (the common case).
MINOR_DIGITS = {"BHD": 3, "IQD": 3, "JOD": 3, "KWD": 3, "LYD": 3, "OMR": 3, "TND": 3, "JPY": 0, "KRW": 0, "VND": 0}


def digits(currency: str) -> int:
    return MINOR_DIGITS.get(currency, 2)


def to_minor(text: str, currency: str) -> int:
    """'15,000.50' in EGP -> 1500050. Raises ValueError for anything that isn't an exact, non-negative amount."""
    cleaned = text.replace(",", "").replace("٬", "").replace("٫", ".").strip()
    try:
        amount = Decimal(cleaned)
    except InvalidOperation:
        raise ValueError("invalid_amount") from None
    scaled = amount.scaleb(digits(currency))
    if not amount.is_finite() or amount < 0 or scaled != scaled.to_integral_value():
        raise ValueError("invalid_amount")
    return int(scaled)


def to_major(minor: int, currency: str) -> str:
    places = digits(currency)
    return f"{Decimal(minor).scaleb(-places):.{places}f}"
