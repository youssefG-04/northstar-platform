"""Plans and what they include (S1.12 part 1; FR-TEN-03). Pure Python.

In R1 plans are set by hand for the pilots (plan approved 7 Dec 2026): there is one plan, "pilot", with everything,
and the platform operator may narrow it for one organization (fewer seats or storage, a feature left out). Prices and
the plans sold after the pilot are decided at the R1 pilot review; self-service subscriptions come in R2.
"""

from dataclasses import dataclass

AI = "ai"
PORTAL = "portal"
FEATURES = (AI, PORTAL)  # what a plan may leave out; everything else is in every plan

SEATS = "seats"  # active staff and contractors, with their open invitations; client users are free
STORAGE = "storage"  # bytes of files kept
LIMITS = (SEATS, STORAGE)

GB = 1024**3
STATUSES = ("trial", "active")


@dataclass(frozen=True)
class Plan:
    key: str
    features: tuple[str, ...]
    seats: int
    storage_bytes: int


PLANS = {"pilot": Plan("pilot", FEATURES, seats=25, storage_bytes=50 * GB)}
DEFAULT_PLAN = "pilot"


@dataclass(frozen=True)
class Entitlements:
    plan: str
    status: str
    features: tuple[str, ...]
    seats: int
    storage_bytes: int

    def room(self, limit: str, used: int, adding: int) -> bool:
        cap = self.seats if limit == SEATS else self.storage_bytes
        return used + adding <= cap


def entitlements(
    plan_key: str, status: str, *, seats: int | None, storage_gb: int | None, without: list[str]
) -> Entitlements:
    """The plan, narrowed or widened for one organization by the operator's overrides."""
    plan = PLANS.get(plan_key, PLANS[DEFAULT_PLAN])
    return Entitlements(
        plan=plan.key,
        status=status,
        features=tuple(f for f in plan.features if f not in without),
        seats=plan.seats if seats is None else seats,
        storage_bytes=plan.storage_bytes if storage_gb is None else storage_gb * GB,
    )
