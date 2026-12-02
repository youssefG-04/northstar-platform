"""Retainer allowances: rollover (N-2) and overage eligibility (N-1). Amounts in minor units; quantities exact."""

from decimal import Decimal

from .pricing import half_up


def rollover(unused: Decimal, rule: str, cap: Decimal | None) -> Decimal:
    """N-2: what carries into the next period. none -> 0; full -> all; cap -> at most `cap`."""
    if unused <= 0 or rule == "none":
        return Decimal(0)
    if rule == "full":
        return unused
    if rule == "cap":
        return min(unused, cap or Decimal(0))
    raise ValueError("invalid_rollover_rule")


def billable_overage(
    consumed: Decimal, allowance: Decimal, overage_rate_minor: int | None, covered_by_change_orders: Decimal
) -> tuple[Decimal, int]:
    """N-1: (billable quantity, amount). Overage is billed only under overage terms in the agreement; quantity
    covered by an approved change order is billed there, never twice; without terms nothing is billed (the excess
    is reported for a change order instead)."""
    excess = max(Decimal(0), consumed - allowance - covered_by_change_orders)
    if overage_rate_minor is None or excess == 0:
        return Decimal(0), 0
    return excess, half_up(excess * overage_rate_minor)
