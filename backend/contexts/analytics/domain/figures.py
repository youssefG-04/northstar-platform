"""Figures that are either known or unavailable with a reason, never an invented number (L-15, N-17).

Money is in minor units of the reporting currency (EGP: standard costs are kept in EGP, S1.5a decision 5). Time is in
minutes. Percentages are basis points (1% = 100), so they stay integers.
"""

from collections.abc import Iterable
from dataclasses import dataclass

# Why a figure is unavailable. The interface explains each one in the user's language.
MISSING_COST_RATES = "missing_cost_rates"  # approved time on a task whose job role had no standard cost that day
SHARED_AGREEMENT = "shared_agreement"  # revenue billed to an agreement that funds several projects (L-15)
MISSING_EXCHANGE_RATE = "missing_exchange_rate"  # money in another currency with no rate to EGP
NO_REVENUE = "no_revenue"  # nothing billed in the period: a margin percentage needs revenue
NO_CAPACITY = "no_capacity"  # nobody expected to work in the period (all leave, holidays or no work week)
NO_BUDGET = "no_budget"  # no budget or allowance to burn against
NO_CLOSED_DEALS = "no_closed_deals"  # nothing won or lost in the period: a win rate needs closed deals
NO_TARGET = "no_target"  # no sales target set for the people and months
REASONS = (MISSING_COST_RATES, SHARED_AGREEMENT, MISSING_EXCHANGE_RATE, NO_REVENUE, NO_CAPACITY, NO_BUDGET,
           NO_CLOSED_DEALS, NO_TARGET)  # fmt: skip

THRESHOLDS = (8000, 10000)  # FR-ANA-02: alerts at 80% and 100% of a budget or an allowance


@dataclass(frozen=True)
class Figure:
    value: int | None
    reasons: tuple[str, ...] = ()

    @property
    def available(self) -> bool:
        return self.value is not None

    @classmethod
    def known(cls, value: int) -> "Figure":
        return cls(value)

    @classmethod
    def unavailable(cls, *reasons: str) -> "Figure":
        return cls(None, tuple(dict.fromkeys(reasons)))


def total(figures: Iterable[Figure]) -> Figure:
    """A sum is known only when every part is; otherwise it carries every reason."""
    items = list(figures)
    reasons = [r for f in items for r in f.reasons if not f.available]
    if reasons:
        return Figure.unavailable(*reasons)
    return Figure.known(sum(f.value or 0 for f in items))


def money(amount: int, unconverted: int) -> Figure:
    """Money summed in EGP; any amount without a rate to EGP makes the sum unknown."""
    return Figure.unavailable(MISSING_EXCHANGE_RATE) if unconverted else Figure.known(amount)


def cost(cost_minor: int, uncosted_minutes: int, direct: Figure) -> Figure:
    """Approved time at standard cost plus direct costs. Time without a standard cost makes cost unknown (N-17)."""
    time = Figure.unavailable(MISSING_COST_RATES) if uncosted_minutes else Figure.known(cost_minor)
    return total([time, direct])


def margin(revenue: Figure, cost_: Figure) -> Figure:
    """Revenue minus cost, only when both are known (L-15)."""
    if not (revenue.available and cost_.available):
        return Figure.unavailable(*revenue.reasons, *cost_.reasons)
    return Figure.known((revenue.value or 0) - (cost_.value or 0))


def ratio_bp(part: Figure, whole: Figure, *, empty: str) -> Figure:
    """part / whole in basis points; `empty` is the reason when the whole is zero."""
    if not (part.available and whole.available):
        return Figure.unavailable(*part.reasons, *whole.reasons)
    if not whole.value:
        return Figure.unavailable(empty)
    return Figure.known(round((part.value or 0) * 10000 / whole.value))


def margin_bp(revenue: Figure, cost_: Figure) -> Figure:
    return ratio_bp(margin(revenue, cost_), revenue, empty=NO_REVENUE)


def utilization_bp(billable_minutes: int, capacity_minutes: int) -> Figure:
    """Billable time over capacity; leave and holidays are already out of capacity (FR-ANA-03)."""
    return ratio_bp(Figure.known(billable_minutes), Figure.known(capacity_minutes), empty=NO_CAPACITY)


def burn_bp(used: int, budget: int) -> Figure:
    return ratio_bp(Figure.known(used), Figure.known(budget), empty=NO_BUDGET)


def crossed(previous_bp: int, current_bp: int) -> list[int]:
    """The thresholds a burn has newly reached, lowest first (FR-ANA-02)."""
    return [t for t in THRESHOLDS if previous_bp < t <= current_bp]
