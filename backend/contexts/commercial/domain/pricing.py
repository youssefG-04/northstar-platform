"""Line pricing (user decision, S1.4): per line, half-up to the currency's minor unit; totals are sums of rounded
lines. This matches the line-level computation of Egyptian e-invoices and the legacy half-up rounding.

    gross    = round(quantity * unit price)
    discount = round(gross * discount_bp / 10 000)
    net      = gross - discount
    tax      = round(net * tax_bp / 10 000)
    total    = net + tax
"""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

MAX_QUANTITY = Decimal("1000000")
MAX_UNIT_MINOR = 10**13


def half_up(value: Decimal) -> int:
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))


@dataclass(frozen=True)
class LineInput:
    quantity: Decimal
    unit_price_minor: int
    discount_bp: int
    tax_bp: int


@dataclass(frozen=True)
class LineTotals:
    gross_minor: int
    discount_minor: int
    net_minor: int
    tax_minor: int
    total_minor: int


def price_line(line: LineInput) -> LineTotals:
    if line.quantity <= 0 or line.quantity > MAX_QUANTITY:
        raise ValueError("invalid_quantity")
    if not 0 <= line.unit_price_minor <= MAX_UNIT_MINOR:
        raise ValueError("invalid_price")
    if not 0 <= line.discount_bp <= 10_000:
        raise ValueError("invalid_discount")
    if not 0 <= line.tax_bp <= 10_000:
        raise ValueError("invalid_rate")
    gross = half_up(line.quantity * line.unit_price_minor)
    discount = half_up(Decimal(gross) * line.discount_bp / 10_000)
    net = gross - discount
    tax = half_up(Decimal(net) * line.tax_bp / 10_000)
    return LineTotals(gross, discount, net, tax, net + tax)


@dataclass(frozen=True)
class DocumentTotals:
    gross_minor: int
    discount_minor: int
    net_minor: int
    tax_minor: int
    total_minor: int
    taxes: dict[int, int]  # tax rate (bp) -> tax amount, for the document summary
    effective_discount_bp: int  # overall discount as a share of gross (drives L-7)


def total(lines: Sequence[LineTotals], rates: Sequence[int]) -> DocumentTotals:
    gross = sum(li.gross_minor for li in lines)
    discount = sum(li.discount_minor for li in lines)
    taxes: dict[int, int] = {}
    for li, rate in zip(lines, rates, strict=True):
        if li.tax_minor:
            taxes[rate] = taxes.get(rate, 0) + li.tax_minor
    effective = half_up(Decimal(discount) * 10_000 / gross) if gross else 0
    return DocumentTotals(
        gross, discount, gross - discount, sum(li.tax_minor for li in lines), sum(li.total_minor for li in lines),
        taxes, effective,
    )  # fmt: skip
