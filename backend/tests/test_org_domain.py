"""Organization tree rules without a database (ADR-0029)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from contexts.org.domain.tree import (
    TreeError,
    check_delegation,
    check_function,
    check_move,
    check_parent,
    depth_of,
    in_subtree,
    path_for,
)


def test_paths_nest_and_subtrees_are_prefixes() -> None:
    a, b, c = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    pa = path_for(None, a)
    pb = path_for(pa, b)
    pc = path_for(pb, c)
    assert (depth_of(pa), depth_of(pb), depth_of(pc)) == (1, 2, 3)
    assert in_subtree(pc, [pa])
    assert not in_subtree(pa, [pb])


@pytest.mark.parametrize(
    ("kind", "parent", "code"),
    [
        ("department", "group", "invalid_parent"),
        ("team", None, "parent_required"),
        ("group", "team", "invalid_parent"),
        ("squad", "department", "invalid_choice"),
    ],
)
def test_units_sit_only_under_allowed_parents(kind: str, parent: str | None, code: str) -> None:
    with pytest.raises(TreeError, match=code):
        check_parent(kind, parent)


def test_valid_shapes() -> None:
    check_parent("department", None)
    check_parent("group", "department")
    check_parent("group", "group")
    check_parent("team", "group")
    check_parent("team", "department")


def test_depth_is_bounded() -> None:
    with pytest.raises(TreeError, match="too_deep"):
        check_parent("group", "group", parent_depth=8)


def test_only_departments_carry_a_function() -> None:
    check_function("department", "sales")
    with pytest.raises(TreeError, match="function_on_department_only"):
        check_function("team", "sales")


def test_a_unit_cannot_move_under_its_own_subtree() -> None:
    a, b = uuid.uuid4(), uuid.uuid4()
    pa = path_for(None, a)
    with pytest.raises(TreeError, match="cycle"):
        check_move(pa, path_for(pa, b))
    with pytest.raises(TreeError, match="cycle"):
        check_move(pa, pa)


def test_delegations_last_at_most_thirty_days() -> None:
    start = datetime(2027, 1, 1, tzinfo=UTC)
    check_delegation(start, start + timedelta(days=30))
    with pytest.raises(TreeError, match="delegation_too_long"):
        check_delegation(start, start + timedelta(days=30, seconds=1))
    with pytest.raises(TreeError, match="ends_before_start"):
        check_delegation(start, start)
