"""Weekly capacity of many people at once, for the resource schedule (S1.6b). The same figures as
`profiles.capacity_of`, with a fixed number of queries however many people and weeks are shown."""

import uuid
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date

from ..domain.calendar import working_minutes
from ..infrastructure.models import EmployeeProfile, LeaveRequest
from . import calendar, leave, profiles


@dataclass(frozen=True)
class WeekCapacity:
    minutes: int  # what is left after approved leave (N-12)
    leave_minutes: int
    holidays: int  # working days lost to holidays


def weekly_capacity(
    membership_ids: Iterable[uuid.UUID], weeks: Sequence[tuple[date, date]]
) -> dict[uuid.UUID, list[WeekCapacity]]:
    ids = set(membership_ids)
    if not ids or not weeks:
        return {}
    profiles.ensure_profiles()
    people = {p.membership_id: p for p in EmployeeProfile.objects.filter(membership_id__in=ids)}
    first, last = weeks[0][0], weeks[-1][1]
    policies = calendar.policies()
    default_entity = profiles.default_entity() if any(not p.legal_entity_id for p in people.values()) else None
    entities = {m: (p.legal_entity_id or default_entity) for m, p in people.items()}
    holidays: dict[uuid.UUID | None, set[date]] = {
        e: calendar.holidays_between(first, last, e) for e in {None, *entities.values()}
    }
    requests: dict[uuid.UUID, list[LeaveRequest]] = defaultdict(list)
    for r in LeaveRequest.objects.filter(
        membership_id__in=ids, status="approved", start_date__lte=last, end_date__gte=first
    ):
        requests[r.membership_id].append(r)

    def minutes_fn(off: set[date], percent: int) -> Callable[[date, date], int]:
        return lambda start, end: working_minutes(policies, off, start, end, percent)

    out: dict[uuid.UUID, list[WeekCapacity]] = {}
    for m in ids:
        profile = people.get(m)
        off = holidays[entities.get(m)]
        minutes = minutes_fn(off, profile.capacity_percent if profile else 100)
        rows = []
        for start, end in weeks:
            lost = sum(1 for d in off if start <= d <= end and working_minutes(policies, (), d, d))
            begin = max(start, profile.start_date) if profile and profile.start_date else start
            finish = min(end, profile.end_date) if profile and profile.end_date else end
            if finish < begin:
                rows.append(WeekCapacity(0, 0, lost))
                continue
            away = leave.covered_minutes(requests[m], begin, finish, minutes)
            rows.append(WeekCapacity(max(minutes(begin, finish) - away, 0), away, lost))
        out[m] = rows
    return out
