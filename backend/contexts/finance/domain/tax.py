"""Tax rates are effective-dated: a document uses the rate in force on its date (N-21 style)."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

MAX_RATE_BP = 10_000  # 100%


@dataclass(frozen=True)
class RateSpec:
    rate_bp: int  # basis points: 14% = 1400
    valid_from: date


def rate_on(rates: Sequence[RateSpec], when: date) -> int | None:
    """The rate in force on `when`: the latest one that started on or before it."""
    current = [r for r in rates if r.valid_from <= when]
    return max(current, key=lambda r: r.valid_from).rate_bp if current else None


def check_rates(rates: Sequence[RateSpec]) -> list[str]:
    errors = []
    if not rates:
        errors.append("rate_required")
    if any(not 0 <= r.rate_bp <= MAX_RATE_BP for r in rates):
        errors.append("invalid_rate")
    if len({r.valid_from for r in rates}) != len(rates):
        errors.append("duplicate_date")
    return errors
