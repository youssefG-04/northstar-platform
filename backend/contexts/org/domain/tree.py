"""Rules of the organization tree (ADR-0029; DOMAIN_MODEL: a team belongs to one department).

Departments are roots. Groups sit under a department or another group (a Sales Manager's span). Teams sit under a
department or a group. A department may carry a function ("sales"); its whole subtree is then the Sales Department.
Each unit stores its materialized path ("/<root>/<child>/.../<self>/"), so a subtree is one prefix match.
"""

import uuid
from datetime import datetime, timedelta

KINDS = ("department", "group", "team")
FUNCTIONS = ("", "sales")
ALLOWED_PARENTS: dict[str, tuple[str, ...]] = {
    "department": (),
    "group": ("department", "group"),
    "team": ("department", "group"),
}
LEADERSHIP_KINDS = ("lead", "delegate")
MAX_DEPTH = 8
MAX_DELEGATION = timedelta(days=30)


class TreeError(ValueError):
    """A structure change that the rules forbid; the message is the error code."""


def path_for(parent_path: str | None, unit_id: uuid.UUID) -> str:
    return f"{parent_path or '/'}{unit_id}/"


def depth_of(path: str) -> int:
    return path.strip("/").count("/") + 1


def check_parent(kind: str, parent_kind: str | None, parent_depth: int = 0) -> None:
    if kind not in KINDS:
        raise TreeError("invalid_choice")
    allowed = ALLOWED_PARENTS[kind]
    if parent_kind is None and allowed:
        raise TreeError("parent_required")
    if parent_kind is not None and parent_kind not in allowed:
        raise TreeError("invalid_parent")
    if parent_depth + 1 > MAX_DEPTH:
        raise TreeError("too_deep")


def check_function(kind: str, function: str) -> None:
    if function not in FUNCTIONS:
        raise TreeError("invalid_choice")
    if function and kind != "department":
        raise TreeError("function_on_department_only")


def check_move(unit_path: str, new_parent_path: str) -> None:
    """A unit can never move under itself or one of its descendants (no cycles)."""
    if new_parent_path.startswith(unit_path):
        raise TreeError("cycle")


def in_subtree(path: str, roots: list[str]) -> bool:
    return any(path.startswith(root) for root in roots)


def check_delegation(starts_at: datetime, ends_at: datetime) -> None:
    if ends_at <= starts_at:
        raise TreeError("ends_before_start")
    if ends_at - starts_at > MAX_DELEGATION:
        raise TreeError("delegation_too_long")
