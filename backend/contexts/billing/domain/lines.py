"""Invoice line amounts (N-6): each line is rounded half-up to the currency's minor unit; invoice totals are sums of
lines, so the line taxes always add up to the invoice's tax.

Two kinds of price exist. Work is priced before tax (quantity x unit price). Scheduled instalments of an agreement are
agreed including tax, so their total is kept exactly and the tax is taken out of it.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

MAX_QUANTITY = Decimal("1000000")
MAX_MINOR = 10**13
QUANTITY_STEP = Decimal("0.00001")


class LineError(ValueError):
    """The message is the error code; `field` names the part that is wrong."""

    def __init__(self, field: str, code: str) -> None:
        super().__init__(code)
        self.field = field


def half_up(value: Decimal) -> int:
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))


@dataclass(frozen=True)
class Amounts:
    net_minor: int
    tax_minor: int
    total_minor: int


def before_tax(quantity: Decimal, unit_price_minor: int, tax_bp: int) -> Amounts:
    if not 0 < quantity <= MAX_QUANTITY or quantity != quantity.quantize(QUANTITY_STEP):
        raise LineError("quantity", "invalid_quantity")
    if not 0 <= unit_price_minor <= MAX_MINOR:
        raise LineError("unit_price_minor", "invalid_price")
    net = half_up(quantity * unit_price_minor)
    if net > MAX_MINOR:
        raise LineError("unit_price_minor", "invalid_price")
    tax = half_up(Decimal(net) * tax_bp / 10_000)
    return Amounts(net, tax, net + tax)


def including_tax(total_minor: int, tax_bp: int) -> Amounts:
    net = half_up(Decimal(total_minor) * 10_000 / (10_000 + tax_bp))
    return Amounts(net, total_minor - net, total_minor)


def share(amount: int, weights: Sequence[int]) -> list[int]:
    """Split an amount in proportion to the weights; the parts add up to it exactly (largest remainder)."""
    whole = sum(weights)
    if whole <= 0:
        return [amount, *[0] * (len(weights) - 1)]
    parts = [amount * w // whole for w in weights]
    by_remainder = sorted(range(len(weights)), key=lambda i: -(amount * weights[i] % whole))
    for i in by_remainder[: amount - sum(parts)]:
        parts[i] += 1
    return parts


def hours(minutes: int) -> Decimal:
    return (Decimal(minutes) / 60).quantize(QUANTITY_STEP, rounding=ROUND_HALF_UP)


def part_of(left: Amounts, total_minor: int, tax_bp: int) -> Amounts:
    """The net and tax in part of what is left of a line. Parts that use the line up add up to it exactly."""
    tax = including_tax(total_minor, tax_bp).tax_minor
    tax = max(min(tax, left.tax_minor), total_minor - left.net_minor)
    return Amounts(total_minor - tax, tax, total_minor)
