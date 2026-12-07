"""ST-AUTHZ-01: the policy matrix, generated from USER_ROLES_AND_PERMISSIONS §6.

1. The default role templates in code equal the §6 table in the document, cell for cell (no drift).
2. Every cell parses under the documented legend; the grammar is pinned by examples.
3. For every protected API operation and every role, the operation is allowed exactly when the role's default
   template grants the declared permission (403 policy.forbidden otherwise).
"""

import json
import pathlib
from typing import Any

import pytest
from django.test import Client

from contexts.iam.catalogue import CAPABILITIES, ROLE_MATRIX, ROLES, Grant, default_templates, parse_cell
from tests.routes import PUBLIC, ROUTES, operation_policies, operations
from tests.support import World, problem_code, sign_in_as

DOC = pathlib.Path(__file__).resolve().parents[2] / "docs/product/USER_ROLES_AND_PERMISSIONS.md"


def document_matrix() -> dict[str, dict[str, str]]:
    section = DOC.read_text().split("## 6. Default permission matrix")[1].split("## 7.")[0]
    rows = [line for line in section.splitlines() if line.startswith("| ")]
    start = next(i for i, line in enumerate(rows) if line.startswith("| Capability"))
    header = [c.strip() for c in rows[start].strip().strip("|").split("|")][1:]
    by_column = {r.column: r.key for r in ROLES.values()}
    titles = {c.title: c.code for c in CAPABILITIES.values()}
    matrix: dict[str, dict[str, str]] = {by_column[h]: {} for h in header}
    for line in rows[start + 2 :]:
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        capability = titles[cells[0]]
        for column, cell in zip(header, cells[1:], strict=True):
            if cell != "—":
                matrix[by_column[column]][capability] = cell
    return matrix


def test_code_matrix_equals_the_document() -> None:
    doc = document_matrix()
    assert set(doc) == set(ROLES)
    for role in ROLES:
        assert ROLE_MATRIX[role] == doc[role], f"{role}: code and USER_ROLES §6 differ"


def test_every_cell_parses_and_grants_known_permissions() -> None:
    templates = default_templates()
    for key, template in templates.items():
        for grant in template.grants:
            capability, _, action = grant.permission.partition(":")
            assert action in (*CAPABILITIES[capability].actions, "read", "portal"), (key, grant)
    assert templates["owner"].classes == {"COMP", "COST"}
    assert templates["hr_manager"].classes == {"COMP", "HLTH", "PERF", "PERS"}
    assert templates["agency_admin"].classes == frozenset()  # "no sensitive classes by default" (§3)


@pytest.mark.parametrize(
    ("capability", "cell", "portal", "expected"),
    [
        ("crm.pipeline", "T", False, {("crm.pipeline:manage", "T"), ("crm.pipeline:read", "T")}),
        ("crm.pipeline", "R:A", False, {("crm.pipeline:read", "A")}),
        ("commercial.proposals", "R", False, {("commercial.proposals:read", "A")}),
        (
            "commercial.proposals",
            "O / —",
            False,
            {("commercial.proposals:create", "O"), ("commercial.proposals:read", "O")},
        ),
        ("time", "— / R:A", False, {("time:read", "A")}),
        ("delivery.tasks", "O (work)", False, {("delivery.tasks:work", "O"), ("delivery.tasks:read", "O")}),
        (
            "people.evaluations",
            "write (T)",
            False,
            {("people.evaluations:write", "T"), ("people.evaluations:read", "T")},
        ),
        ("finance.cost", "C +COST*", False, {("finance.cost:manage", "C"), ("finance.cost:read", "C")}),
        ("commercial.proposals", "Accept (portal)", True, {("commercial.proposals:portal", "PORTAL")}),
    ],
)
def test_cell_grammar(capability: str, cell: str, portal: bool, expected: set[tuple[str, str]]) -> None:
    assert {(g.permission, g.scope) for g in parse_cell(capability, cell, portal=portal).grants} == expected


def test_cell_grammar_flags_classes_and_configurable() -> None:
    parsed = parse_cell("finance.cost", "C +COST*")
    assert parsed.classes == {"COST"}
    assert all(isinstance(g, Grant) and g.configurable for g in parsed.grants)


def test_every_operation_declares_a_policy() -> None:
    policies = operation_policies()
    assert set(policies) == set(operations())
    missing = sorted(op for op, p in policies.items() if p is None)
    assert missing == [], f"operations that bypass the policy layer (ADR-0014): {missing}"
    public = sorted(op for op, p in policies.items() if p.kind == "public")
    assert set(public) == PUBLIC


@pytest.mark.django_db
@pytest.mark.parametrize(("method", "path"), [op for op in operations() if op not in PUBLIC])
def test_ST_AUTHZ_01_role_matrix_per_operation(worlds: tuple[World, World], method: str, path: str) -> None:
    policy = operation_policies()[(method, path)]
    case = ROUTES[(method, path)]
    templates = default_templates()
    world, _ = worlds
    for role in ROLES:
        client: Client
        client, _ = sign_in_as(world, role)
        body: Any = case.body(world) if case.body else None
        response = client.generic(
            method,
            path.format(**case.params(world)),
            json.dumps(body) if body is not None else "",
            content_type="application/json",
            headers=case.headers(world),
        )
        code = problem_code(response)
        if policy.kind == "permission":
            allowed = any(p in templates[role].permissions for p in policy.permissions)
            if allowed:
                assert code != "policy.forbidden", f"{role} should be allowed {policy.permissions} on {method} {path}"
            else:
                assert (response.status_code, code) == (403, "policy.forbidden"), (role, method, path, response.content)
        else:
            client_role = ROLES[role].member_type == "client"
            if (policy.kind == "client" and not client_role) or (
                policy.kind == "member" and client_role and not policy.clients
            ):  # SOD-8: client users have the portal, and only they do
                assert (response.status_code, code) == (403, "policy.forbidden"), (role, method, path, response.content)
            else:
                assert code != "policy.forbidden", (role, method, path)
