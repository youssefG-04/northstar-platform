"""Currency conversion (FR-FIN-07, N-7). A rate says how much of the base currency one unit of a currency is worth."""

from decimal import ROUND_HALF_UP, Decimal

MINOR_DIGITS = {"BHD": 3, "IQD": 3, "JOD": 3, "KWD": 3, "LYD": 3, "OMR": 3, "TND": 3, "JPY": 0, "KRW": 0}
MAX_RATE = Decimal("1000000")


def minor_digits(currency: str) -> int:
    return MINOR_DIGITS.get(currency, 2)


def convert(amount_minor: int, currency: str, base: str, rate: Decimal) -> int:
    value = Decimal(amount_minor).scaleb(minor_digits(base) - minor_digits(currency)) * rate
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))
