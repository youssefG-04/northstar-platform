"""Permission catalogue (USER_ROLES_AND_PERMISSIONS §2-§6; ADR-0014).

ROLE_MATRIX is the default role x capability matrix, cell for cell as written in USER_ROLES §6, so the document and the
code cannot drift: tests/test_policy_matrix.py parses the document table and compares. parse_cell() turns a cell into
permission grants, using the legend of §6:

  A D T P C O   scope: organization, department, team, assigned projects, assigned client accounts, own records
  R / R:X       read-only (bare R = read the whole organization)
  +CLS  *       sensitive class granted by default; configurable per tenant
  a / b / c     one part per action of a split row ("Invoices: draft / issue / credit note")
  (note)        qualifier kept with the grant; when it names an action of the row, the grant is limited to it
  per SOD-4     evaluation rights follow SOD-4 (scope SOD4), resolved by the evaluation module
  Client column every non-empty cell is a portal grant (scope PORTAL), interpreted by the portal router (SOD-8)
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

SCOPES = ("A", "D", "T", "P", "C", "O")
SPECIAL_SCOPES = ("PORTAL", "SOD4")
CLASSES = ("COMP", "PERS", "HLTH", "PERF", "COST")


@dataclass(frozen=True)
class Capability:
    code: str
    title: str
    actions: tuple[str, ...] = ("manage",)


# Order and titles follow the rows of USER_ROLES §6.
CAPABILITIES: dict[str, Capability] = {
    c.code: c
    for c in (
        Capability("org.settings", "Organization settings, security, subscription"),
        Capability("iam.users", "Users and ordinary roles"),
        Capability("iam.privileged_grants", "Privileged role grants (SOD-2)"),
        Capability("integrations", "Integrations"),
        Capability("crm.pipeline", "Leads, deals, activities"),
        Capability("crm.companies", "Companies and contacts"),
        Capability("crm.settings", "Sales settings: pipelines, stages, sources, custom fields"),
        Capability("crm.reassign", "Reassign sales records (owner and team)"),
        Capability("crm.export", "Export sales records (CSV)"),
        Capability("sales.structure", "Sales structure: units, members, leaders, delegation"),
        Capability("sales.targets", "Sales targets (never one's own)"),
        Capability("sales.reports", "Sales performance reports"),
        Capability("catalogue", "Service catalogue and rate cards"),
        Capability("commercial.proposals", "Proposals: create / approve discount", ("create", "approve_discount")),
        Capability("commercial.contracts", "Contracts: draft / approve", ("draft", "approve")),
        Capability("commercial.change_orders", "Change orders"),
        Capability("delivery.projects", "Projects: create and manage"),
        Capability("delivery.tasks", "Tasks: assign / work", ("assign", "work")),
        Capability("resourcing.schedule", "Resource schedule"),
        Capability("time", "Time: own entry / approve timesheets", ("entry", "approve")),
        Capability("finance.settings", "Legal entities, tax codes and numbering"),
        Capability("finance.cost", "Budgets, cost, margin (`COST`)"),
        Capability("finance.invoices", "Invoices: draft / issue / credit note", ("draft", "issue", "credit_note")),
        Capability("finance.payments", "Payments and receipts allocation"),
        Capability("finance.expenses", "Expenses: submit / approve", ("submit", "approve")),
        Capability("results.reports", "Client results and reports: build / publish", ("build", "publish")),
        Capability("portal.approvals", "Client portal approvals (request)"),
        Capability("people.profiles", "Employee profiles (non-sensitive)"),
        Capability("people.structure", "Organization structure: departments, teams, members, leaders"),
        Capability("people.compensation", "Compensation (`COMP`)"),
        Capability("people.leave", "Leave: request / approve", ("request", "approve")),
        Capability(
            "people.evaluations",
            "Evaluations: write / approve / publish / decide appeal",
            ("write", "approve", "publish", "decide_appeal"),
        ),
        Capability("people.development", "Skills and development plans"),
        Capability("audit.log", "Audit log"),
        Capability("data.export_org", "Organization-wide data export"),
        Capability(
            "ai.assistant",
            "AI assistant (reads limited to the user's own rights) / confirm AI proposals",
            ("use", "confirm"),
        ),
    )
}


@dataclass(frozen=True)
class Role:
    key: str
    column: str  # header of USER_ROLES §6
    name_en: str
    name_ar: str  # pending native-speaker review (ACCEPTANCE_CRITERIA, Localization)
    member_type: str  # staff | contractor | client
    privileged: bool = False  # SOD-2: only an Owner grants it; shorter idle sessions


ROLES: dict[str, Role] = {
    r.key: r
    for r in (
        Role("owner", "Owner", "Organization Owner", "مالك المؤسسة", "staff", privileged=True),
        Role("agency_admin", "Admin", "Agency Admin", "مسؤول الوكالة", "staff", privileged=True),
        Role("executive", "Exec", "Executive", "تنفيذي", "staff"),
        Role("operations_manager", "Ops Mgr", "Operations Manager", "مدير العمليات", "staff"),
        Role("sales_director", "Sales Dir", "Sales Director", "مدير إدارة المبيعات", "staff", privileged=True),
        Role("sales_manager", "Sales Mgr", "Sales Manager", "مدير المبيعات", "staff"),
        Role("sales_team_lead", "Sales TL", "Sales Team Leader", "قائد فريق المبيعات", "staff"),
        Role("sales_rep", "Sales Rep", "Sales Representative", "مندوب مبيعات", "staff"),
        Role("account_manager", "Acct Mgr", "Account Manager", "مدير حسابات العملاء", "staff"),
        Role("project_manager", "PM", "Project Manager", "مدير مشروع", "staff"),
        Role("department_head", "Dept Head", "Department Head", "رئيس قسم", "staff"),
        Role("team_lead", "Team Lead", "Team Lead", "قائد فريق", "staff"),
        Role("team_member", "Member", "Team Member", "عضو فريق", "staff"),
        Role("finance_manager", "Fin Mgr", "Finance Manager", "المدير المالي", "staff", privileged=True),
        Role("finance_staff", "Fin Staff", "Finance Staff", "موظف مالية", "staff"),
        Role("hr_manager", "HR Mgr", "HR Manager", "مدير الموارد البشرية", "staff", privileged=True),
        Role("contractor", "Contractor", "Contractor", "متعاقد", "contractor"),
        Role("client_user", "Client", "Client User", "مستخدم العميل", "client"),
    )
}
PRIVILEGED_ROLES = frozenset(k for k, r in ROLES.items() if r.privileged)
# USER_ROLES §5: privileged permissions (only an Owner may add them to a template or grant them; SOD-2/SOD-3).
PRIVILEGED_PERMISSIONS = frozenset(
    {
        "iam.privileged_grants:manage",
        "finance.invoices:credit_note",
        "data.export_org:manage",
        "people.compensation:manage",
        "people.compensation:read",
        "people.evaluations:publish",
    }
)
# SECURITY_ARCHITECTURE §4: holders of these classes, like privileged roles, have the shorter idle session.
SENSITIVE_CLASSES = frozenset({"COMP", "HLTH"})
# SOD-7: what a Northstar operator with support access may read: the organization's records at organization scope,
# never a sensitive class (no class is granted), compensation, evaluations, the audit log, the organization's export
# or the AI assistant (which acts and costs). Nothing that changes data: the session refuses every write
# (iam/session.py).
SUPPORT_EXCLUDED = frozenset(
    {"people.compensation", "people.evaluations", "audit.log", "data.export_org", "ai.assistant"}
)
SUPPORT_GRANTS: dict[str, frozenset[str]] = {
    f"{code}:read": frozenset({"A"}) for code in CAPABILITIES if code not in SUPPORT_EXCLUDED
}

ROLE_MATRIX: dict[str, dict[str, str]] = {
    "owner": {
        "org.settings": "A",
        "iam.users": "A",
        "iam.privileged_grants": "A",
        "integrations": "A",
        "crm.pipeline": "A",
        "crm.companies": "A",
        "crm.settings": "A",
        "crm.reassign": "A",
        "crm.export": "A",
        "sales.structure": "A",
        "sales.targets": "A",
        "sales.reports": "R:A",
        "catalogue": "A",
        "commercial.proposals": "A / A",
        "commercial.contracts": "A / A",
        "commercial.change_orders": "A",
        "delivery.projects": "A",
        "delivery.tasks": "A",
        "resourcing.schedule": "A",
        "time": "— / A",
        "finance.settings": "A",
        "finance.cost": "A +COST",
        "finance.invoices": "A/A/A",
        "finance.payments": "A",
        "finance.expenses": "O / A",
        "results.reports": "A",
        "portal.approvals": "A",
        "people.profiles": "R:A",
        "people.structure": "A",
        "people.compensation": "A +COMP",
        "people.leave": "— / A",
        "people.evaluations": "per SOD-4",
        "people.development": "R:A",
        "audit.log": "A",
        "data.export_org": "A",
        "ai.assistant": "✓/✓",
    },
    "agency_admin": {
        "org.settings": "A (no billing)",
        "iam.users": "A",
        "integrations": "A",
        "crm.companies": "A",
        "crm.settings": "A",
        "crm.reassign": "A",
        "crm.export": "A",
        "sales.structure": "A",
        "catalogue": "A",
        "finance.expenses": "O",
        "people.profiles": "R:A",
        "people.structure": "A",
        "people.leave": "O",
        "audit.log": "A (config events)",
        "ai.assistant": "✓/✓",
    },
    "executive": {
        "crm.pipeline": "R:A",
        "crm.companies": "R:A",
        "sales.targets": "R:A",
        "sales.reports": "R:A",
        "catalogue": "R:A",
        "commercial.proposals": "R",
        "commercial.contracts": "R",
        "commercial.change_orders": "R",
        "delivery.projects": "R:A",
        "delivery.tasks": "R",
        "resourcing.schedule": "R:A",
        "finance.cost": "A +COST",
        "finance.invoices": "R",
        "finance.payments": "R",
        "finance.expenses": "O",
        "results.reports": "R:A",
        "people.profiles": "R:A",
        "people.leave": "O",
        "people.development": "R:A",
        "audit.log": "R:A (business)",
        "ai.assistant": "✓/✓",
    },
    "operations_manager": {
        "crm.pipeline": "R:A",
        "crm.companies": "R:A",
        "sales.reports": "R:A",
        "catalogue": "R:A",
        "commercial.proposals": "R",
        "commercial.contracts": "R",
        "commercial.change_orders": "A",
        "delivery.projects": "A",
        "delivery.tasks": "A",
        "resourcing.schedule": "A",
        "time": "— / A",
        "finance.cost": "A +COST",
        "finance.invoices": "R",
        "finance.expenses": "O / D",
        "results.reports": "R:A",
        "portal.approvals": "A",
        "people.profiles": "R:A",
        "people.leave": "O / A",
        "people.development": "R:A",
        "ai.assistant": "✓/✓",
    },
    "sales_director": {
        "crm.pipeline": "D",
        "crm.companies": "D",
        "crm.settings": "A",
        "crm.reassign": "D",
        "crm.export": "D",
        "sales.structure": "D",
        "sales.targets": "D",
        "sales.reports": "R:D",
        "catalogue": "R:A",
        "commercial.proposals": "D / D",
        "commercial.contracts": "D / D",
        "commercial.change_orders": "D",
        "resourcing.schedule": "R:A",
        "finance.expenses": "O / D",
        "people.profiles": "R:D",
        "people.leave": "O / D",
        "people.evaluations": "per SOD-4",
        "people.development": "R:D",
        "ai.assistant": "✓/✓",
    },
    "sales_manager": {
        "crm.pipeline": "T",
        "crm.companies": "T",
        "crm.reassign": "T",
        "crm.export": "T",
        "sales.structure": "T",
        "sales.targets": "T",
        "sales.reports": "R:T",
        "catalogue": "R:A",
        "commercial.proposals": "T / T",
        "commercial.contracts": "T / T",
        "commercial.change_orders": "T",
        "resourcing.schedule": "R:A",
        "finance.expenses": "O / T",
        "people.profiles": "R:T",
        "people.leave": "O / T",
        "people.evaluations": "per SOD-4",
        "people.development": "R:T",
        "ai.assistant": "✓/✓",
    },
    "sales_team_lead": {
        "crm.pipeline": "T",
        "crm.companies": "T",
        "crm.reassign": "T",
        "crm.export": "T",
        "sales.targets": "R:T",
        "sales.reports": "R:T",
        "catalogue": "R:A",
        "commercial.proposals": "T / —",
        "commercial.contracts": "T / —",
        "resourcing.schedule": "R:A",
        "time": "O / —",
        "finance.expenses": "O / T",
        "people.profiles": "R:T",
        "people.leave": "O / T",
        "people.evaluations": "write (T)",
        "people.development": "T (propose)",
        "ai.assistant": "✓/✓",
    },
    "sales_rep": {
        "crm.pipeline": "O",
        "crm.companies": "O",
        "sales.targets": "R:O",
        "sales.reports": "R:O",
        "catalogue": "R:A (prices only)",
        "commercial.proposals": "O / —",
        "commercial.contracts": "O / —",
        "time": "O / —",
        "finance.expenses": "O",
        "people.leave": "O",
        "people.development": "O",
        "ai.assistant": "✓/✓",
    },
    "account_manager": {
        "crm.pipeline": "C",
        "crm.companies": "C",
        "catalogue": "R:A",
        "commercial.proposals": "C / —",
        "commercial.contracts": "C / —",
        "commercial.change_orders": "C",
        "delivery.projects": "C",
        "delivery.tasks": "C",
        "resourcing.schedule": "R:C",
        "time": "O / C",
        "finance.cost": "C +COST*",
        "finance.invoices": "R:C",
        "finance.payments": "R:C",
        "finance.expenses": "O / C",
        "results.reports": "C / C",
        "portal.approvals": "C",
        "people.leave": "O",
        "people.development": "O",
        "ai.assistant": "✓/✓",
    },
    "project_manager": {
        "crm.companies": "R:P",
        "catalogue": "R:A",
        "commercial.contracts": "R:P",
        "commercial.change_orders": "P",
        "delivery.projects": "P",
        "delivery.tasks": "P",
        "resourcing.schedule": "P",
        "time": "O / P",
        "finance.cost": "P +COST*",
        "finance.invoices": "R:P",
        "finance.expenses": "O / P",
        "results.reports": "P / —",
        "portal.approvals": "P",
        "people.profiles": "R:P",
        "people.leave": "O",
        "people.development": "O",
        "ai.assistant": "✓/✓",
    },
    "department_head": {
        "delivery.projects": "R:D",
        "delivery.tasks": "D",
        "resourcing.schedule": "D",
        "time": "O / D",
        "finance.cost": "R:D",
        "finance.expenses": "O / D",
        "people.profiles": "R:D",
        "people.structure": "D",
        "people.leave": "O / D",
        "people.evaluations": "approve (D)",
        "people.development": "D (approve)",
        "ai.assistant": "✓/✓",
    },
    "team_lead": {
        "delivery.projects": "R:T",
        "delivery.tasks": "T",
        "resourcing.schedule": "T",
        "time": "O / T",
        "finance.expenses": "O / T",
        "portal.approvals": "T",
        "people.profiles": "R:T",
        "people.leave": "O / T",
        "people.evaluations": "write (T)",
        "people.development": "T (propose)",
        "ai.assistant": "✓/✓",
    },
    "team_member": {
        "delivery.projects": "R:P",
        "delivery.tasks": "O (work)",
        "resourcing.schedule": "R:O",
        "time": "O / —",
        "finance.expenses": "O",
        "people.profiles": "R:O",
        "people.leave": "O",
        "people.evaluations": "view own published; appeal",
        "people.development": "O",
        "ai.assistant": "✓/✓",
    },
    "finance_manager": {
        "integrations": "A (finance)",
        "crm.companies": "R:A",
        "catalogue": "A",
        "commercial.proposals": "R:A",
        "commercial.contracts": "A / A",
        "commercial.change_orders": "A",
        "delivery.projects": "R:A",
        "time": "— / R:A",
        "finance.settings": "A",
        "finance.cost": "A +COST",
        "finance.invoices": "A/A/A",
        "finance.payments": "A",
        "finance.expenses": "O / A",
        "results.reports": "R:A",
        "portal.approvals": "A (invoices)",
        "people.profiles": "R:A",
        "people.compensation": "A +COMP",
        "people.leave": "O",
        "audit.log": "R:A (finance)",
        "ai.assistant": "✓/✓",
    },
    "finance_staff": {
        "crm.companies": "R:A",
        "catalogue": "R:A",
        "commercial.contracts": "R:A",
        "finance.cost": "R:A +COST",
        "finance.invoices": "A / — / —",
        "finance.payments": "A",
        "finance.expenses": "O",
        "people.leave": "O",
        "ai.assistant": "✓/✓",
    },
    "hr_manager": {
        "iam.users": "R:A",
        "integrations": "A (HR)",
        "resourcing.schedule": "R:A",
        "finance.expenses": "O",
        "people.profiles": "A +PERS",
        "people.structure": "A",
        "people.compensation": "A +COMP",
        "people.leave": "O / A +HLTH",
        "people.evaluations": "publish, cycles +PERF",
        "people.development": "A (approve)",
        "audit.log": "R:A (HR)",
        "ai.assistant": "✓/✓",
    },
    "contractor": {
        "delivery.projects": "R:P",
        "delivery.tasks": "O (work)",
        "resourcing.schedule": "R:O",
        "time": "O / —",
        "finance.expenses": "O (P) / —",
        "ai.assistant": "✓/—",
    },
    "client_user": {
        "commercial.proposals": "Accept (portal)",
        "commercial.contracts": "View (portal)",
        "commercial.change_orders": "Approve (portal)",
        "delivery.projects": "Published items",
        "finance.invoices": "View and pay (portal)",
        "results.reports": "View published",
        "portal.approvals": "Respond",
    },
}


@dataclass(frozen=True)
class Grant:
    permission: str  # "<capability>:<action>", e.g. "finance.invoices:issue"; every capability also has ":read"
    scope: str
    configurable: bool = False
    note: str = ""


@dataclass(frozen=True)
class ParsedCell:
    grants: tuple[Grant, ...] = ()
    classes: frozenset[str] = field(default_factory=frozenset)


class CellSyntaxError(ValueError):
    pass


_PART = re.compile(
    r"^(?:(?P<verb>[a-z]+) \((?P<verb_scope>[ADTPCO])\)"
    r"|(?P<read>R)(?::(?P<read_scope>[ADTPCO]))?"
    r"|(?P<check>✓)"
    r"|(?P<scope>[ADTPCO]))"
    r"(?P<classes>(?: \+(?:COMP|PERS|HLTH|PERF|COST))*)(?P<star>\*)?(?: \((?P<note>[^)]+)\))?$"
)
# Free-text cells of the evaluation row (USER_ROLES §6), mapped explicitly rather than guessed.
_PHRASES: dict[str, tuple[tuple[Grant, ...], frozenset[str]]] = {
    "view own published; appeal": ((Grant("people.evaluations:read", "O", note="published; appeal"),), frozenset()),
    "publish, cycles +PERF": (
        (Grant("people.evaluations:publish", "A", note="cycles"), Grant("people.evaluations:read", "A")),
        frozenset({"PERF"}),
    ),
}


def parse_cell(capability: str, cell: str, *, portal: bool = False) -> ParsedCell:
    """Parse one §6 cell into grants. Raises CellSyntaxError on anything outside the legend (fail closed)."""
    cap = CAPABILITIES[capability]
    cell = " ".join(cell.split())
    if cell in ("", "—"):
        return ParsedCell()
    if portal:
        return ParsedCell((Grant(f"{capability}:portal", "PORTAL", note=cell),))
    if cell == "per SOD-4":
        return ParsedCell(tuple(Grant(f"{capability}:{a}", "SOD4") for a in (*cap.actions, "read")))
    if cell in _PHRASES:
        phrase_grants, phrase_classes = _PHRASES[cell]
        return ParsedCell(phrase_grants, phrase_classes)
    parts = [p.strip() for p in cell.split("/")]
    if len(parts) not in (1, len(cap.actions)):
        raise CellSyntaxError(f"{capability}: {cell!r} has {len(parts)} parts for actions {cap.actions}")
    grants: list[Grant] = []
    classes: set[str] = set()
    for index, part in enumerate(parts):
        if part == "—":
            continue
        m = _PART.match(part)
        if not m:
            raise CellSyntaxError(f"{capability}: cannot parse {part!r}")
        classes.update(c for c in m["classes"].split(" +") if c)
        configurable, note = bool(m["star"]), m["note"] or ""
        if len(parts) > 1:
            actions: tuple[str, ...] = (cap.actions[index],)
        elif note in cap.actions:
            actions, note = (note,), ""
        else:
            actions = cap.actions
        if m["verb"]:
            if m["verb"] not in cap.actions:
                raise CellSyntaxError(f"{capability}: unknown action {m['verb']!r}")
            actions, scope = (m["verb"],), m["verb_scope"]
        elif m["read"]:
            actions, scope = (), m["read_scope"] or "A"
        else:
            scope = "A" if m["check"] else m["scope"]
        for action in actions:
            grants.append(Grant(f"{capability}:{action}", scope, configurable, note))
        grants.append(Grant(f"{capability}:read", scope, configurable, note))
    unique = tuple(dict.fromkeys(grants))
    return ParsedCell(unique, frozenset(classes))


@dataclass(frozen=True)
class TemplateDefinition:
    role: Role
    grants: tuple[Grant, ...]
    classes: frozenset[str]

    @property
    def permissions(self) -> frozenset[str]:
        return frozenset(g.permission for g in self.grants)


_EXTRA_GRANTS: dict[str, dict[str, str]] = {}


def register_capability(capability: Capability, cells: dict[str, str]) -> None:
    """Modules outside the §6 matrix (for example test-only modules) register their capability and default cells."""
    if capability.code in CAPABILITIES and capability.code not in _EXTRA_GRANTS:
        raise ValueError(f"{capability.code} is defined by the USER_ROLES §6 matrix")
    unknown = set(cells) - set(ROLES)
    if unknown:
        raise ValueError(f"unknown roles {sorted(unknown)}")
    CAPABILITIES[capability.code] = capability
    _EXTRA_GRANTS[capability.code] = dict(cells)


def default_templates() -> dict[str, TemplateDefinition]:
    templates = {}
    for key, role in ROLES.items():
        cells = {**ROLE_MATRIX[key], **{c: cells[key] for c, cells in _EXTRA_GRANTS.items() if key in cells}}
        grants: list[Grant] = []
        classes: set[str] = set()
        for capability, cell in cells.items():
            parsed = parse_cell(capability, cell, portal=role.member_type == "client")
            grants.extend(parsed.grants)
            classes |= parsed.classes
        templates[key] = TemplateDefinition(role, tuple(dict.fromkeys(grants)), frozenset(classes))
    return templates


def all_permissions(capabilities: Iterable[Capability] | None = None) -> list[str]:
    caps = list(capabilities or CAPABILITIES.values())
    return [f"{c.code}:{a}" for c in caps for a in (*c.actions, "read")]
