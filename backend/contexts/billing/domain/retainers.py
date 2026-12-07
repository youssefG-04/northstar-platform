"""How a retainer's allowance was used, period by period (N-1, N-2). Hours are exact until a line is priced."""

from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from decimal import Decimal

from .periods import Period


@dataclass(frozen=True)
class Usage:
    period: Period
    available: Decimal  # the period's allowance and what rolled over
    used: Decimal

    @property
    def over(self) -> Decimal:
        return max(Decimal(0), self.used - self.available)


def usage(
    periods: Iterable[Period],
    allowance: Callable[[Period], Decimal],
    used: Callable[[Period], Decimal],
    rollover: Callable[[Decimal], Decimal],
) -> Iterator[Usage]:
    carried = Decimal(0)
    for period in periods:
        row = Usage(period, allowance(period) * period.portion + carried, used(period))
        carried = rollover(max(Decimal(0), row.available - row.used))
        yield row
