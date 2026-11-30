"""Shared helpers for the Northstar legacy migration toolkit (stdlib only; never imports legacy application code).
Sources are always opened read-only (sqlite URI mode=ro) and must be COPIES of production files."""
import hashlib, json, re, sqlite3, unicodedata, uuid
from datetime import date, datetime, timezone, timedelta
from zoneinfo import ZoneInfo

# ---------------------------------------------------------------------------
# Disposition of EVERY legacy table (schema v1..v15 + demo marker). Validation fails if a source table is unlisted.
#   migrate:<target entities>   archive:<reason>   exclude:<reason>
# ---------------------------------------------------------------------------
DISPOSITION = {
 # identity, org, settings
 'settings': 'migrate:iam.organizations,iam.legal_entities,tenancy.policies',
 'users': 'migrate:iam.identities,iam.memberships,iam.membership_roles',
 'roles': 'exclude:replaced by role templates (ROLE_MAP)', 'permissions': 'exclude:replaced by role templates',
 'role_permissions': 'exclude:replaced by role templates', 'team_access': 'migrate:iam.membership_roles(scope team)',
 'sessions': 'exclude:security - sessions are never migrated', 'departments': 'migrate:people.departments',
 'teams': 'migrate:people.teams', 'positions': 'migrate:people.positions,people.position_skills',
 'seniorities': 'migrate:people.seniorities', 'career_paths': 'migrate:people.career_paths',
 # people (HR-lite)
 'employees': 'migrate:people.employee_profiles,people.compensation_records,people.personal_details',
 'contracts': 'migrate:people.employment_terms (+archive)', 'employee_skills': 'migrate:people.skill_assessments',
 'leave_types': 'migrate:people.leave_types', 'leave_requests': 'migrate:people.leave_requests,people.leave_request_days',
 'leave_balances': 'migrate:people.leave_ledger_entries', 'holidays': 'migrate:people.holidays',
 'leave_approval_steps': 'archive:leave approval history', 'approval_history': 'archive:leave approval history',
 'documents': 'migrate:files.files (employee/candidate documents)',
 'kpi_templates': 'migrate:people.kpi_templates (load in R3)', 'kpis': 'migrate:people.kpis (load in R3)',
 'performance_periods': 'migrate:people.evaluation_cycles (load in R3)',
 'evaluations': 'migrate:people.evaluations (load in R3)', 'evaluation_appeals': 'migrate:people.evaluation_appeals (load in R3)',
 'performance_notes': 'archive:performance history', 'review_discussions': 'archive:performance history',
 'reports': 'archive:monthly reports module out of scope (Gate 3)', 'report_templates': 'archive:monthly reports out of scope',
 'courses': 'archive:learning module deferred', 'learning_plans': 'archive:learning module deferred',
 'training_attendance': 'archive:learning module deferred', 'development_plans': 'archive:development plans load in R3',
 'jobs': 'archive:ATS out of scope (restricted)', 'candidates': 'archive:ATS out of scope (restricted PERS)',
 'interviews': 'archive:ATS out of scope (restricted)', 'checklists': 'archive:onboarding history',
 'onboarding_exceptions': 'archive:onboarding history', 'employee_history': 'archive:HR history (restricted)',
 'resignations': 'archive:HR history (restricted)', 'termination_requests': 'archive:HR history (restricted)',
 'complaints': 'archive:confidential cases (restricted, encrypted)', 'case_history': 'archive:confidential cases',
 'case_access': 'archive:confidential cases', 'complaint_bookmarks': 'exclude:security - bearer token hashes',
 'surveys': 'archive:engagement out of scope', 'survey_responses': 'archive:engagement (anonymous aggregates)',
 'survey_receipts': 'archive:engagement', 'monthly_survey_receipts': 'archive:engagement',
 'recognition': 'archive:content', 'articles': 'archive:knowledge content', 'announcements': 'archive:content',
 'attendance': 'archive:attendance out of scope (Gate 3)', 'attendance_reviews': 'archive:attendance',
 'attendance_corrections': 'archive:attendance', 'payroll': 'archive:payroll out of scope (restricted COMP, legal retention)',
 'salary_components': 'archive:payroll (restricted COMP)',
 'notifications': 'exclude:transient', 'notification_keys': 'exclude:transient',
 # CRM & commercial
 'accounts': 'migrate:crm.companies', 'contacts': 'migrate:crm.contacts', 'lead_sources': 'migrate:crm.lead_sources',
 'lead_statuses': 'migrate:crm.lead_statuses', 'leads': 'migrate:crm.leads', 'pipeline_stages': 'migrate:crm.stages',
 'deals': 'migrate:crm.opportunities', 'activities': 'migrate:crm.activities', 'services': 'migrate:commercial.services',
 'quotations': 'migrate:commercial.proposals', 'quotation_lines': 'migrate:commercial.proposal_lines',
 'client_contracts': 'migrate:commercial.agreements', 'sales_targets': 'migrate:crm.sales_targets',
 'forecast_snapshots': 'archive:forecast history', 'crm_custom_fields': 'migrate:crm.custom_field_definitions',
 'custom_values': 'migrate:crm.custom_field_values', 'saved_views': 'exclude:UI-specific; columns differ in new UI',
 # delivery
 'project_templates': 'migrate:delivery.project_templates', 'delivery_workflows': 'migrate:delivery.deliverable_types',
 'projects': 'migrate:delivery.projects', 'project_members': 'migrate:delivery.project_members',
 'project_departments': 'exclude:derived from members in the new model', 'milestones': 'migrate:delivery.milestones',
 'project_risks': 'migrate:delivery.risks', 'campaigns': 'migrate:results.campaigns', 'tasks': 'migrate:delivery.tasks',
 'task_dependencies': 'migrate:delivery.task_dependencies', 'task_comments': 'migrate:collab.comments',
 'deliverables': 'migrate:delivery.deliverables', 'deliverable_reviews': 'migrate:delivery.deliverable_reviews',
 'client_feedback': 'archive:no target module (kept as history)', 'time_records': 'migrate:resourcing.time_entries,resourcing.timesheets',
 # finance
 'invoices': 'migrate:finance.invoices,finance.invoice_lines', 'payments': 'migrate:finance.payments,finance.payment_allocations',
 'project_costs': 'migrate:finance.project_costs', 'vendor_bills': 'migrate:finance.vendor_bills',
 'expense_claims': 'migrate:finance.expenses', 'bank_transactions': 'archive:reconciliation not in scope until R2',
 'business_attachments': 'migrate:files.files (record attachments)',
 # intelligence layer (v15)
 'document_categories': 'archive:configuration reference', 'document_intake': 'archive:intake history',
 'ai_interactions': 'exclude:privacy minimisation (AI logs not carried over)', 'ai_messages': 'exclude:privacy minimisation',
 'ai_tool_calls': 'exclude:privacy minimisation', 'ai_actions': 'exclude:privacy minimisation', 'ai_usage': 'exclude:usage metering restarts',
 'automations': 'exclude:built-in automations re-created by the platform', 'automation_runs': 'exclude:transient',
 'recommendations': 'exclude:transient', 'audit_logs': 'archive:legacy audit trail (read-only evidence)',
 # technical
 'schema_versions': 'exclude:technical', 'demo_company_meta': 'exclude:technical',
}

# Legacy single role -> new role templates (USER_ROLES_AND_PERMISSIONS §3). 'review' marks mappings a human must confirm.
ROLE_MAP = {
 'owner': ('organization_owner', None), 'hr': ('hr_manager', None), 'manager': ('department_head', None),
 'leader': ('team_lead', None), 'employee': ('team_member', None), 'sales': ('sales_representative', None),
 'sales_leader': ('sales_manager', 'legacy sales leader managed one team; scope set to team'),
 'sales_manager': ('sales_manager', None), 'accountant': ('finance_staff', 'confirm whether Finance Manager is intended'),
 'project_manager': ('project_manager', None), 'executive': ('executive', None), 'admin': ('agency_admin', None),
}
TASK_STATUS = {'To do': 'todo', 'In progress': 'in_progress', 'Under Review': 'in_review', 'Revision Required': 'changes_requested',
               'Blocked': 'blocked', 'Done': 'done', 'Completed': 'done', 'Approved': 'done'}

def open_ro(path):
    db = sqlite3.connect(f'file:{path}?mode=ro', uri=True)
    db.row_factory = sqlite3.Row
    return db

def tables(db):
    return [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]

def rows(db, table):
    return [dict(r) for r in db.execute(f'SELECT * FROM "{table}" ORDER BY rowid')] if table in tables(db) else []

def schema_version(db):
    return db.execute('SELECT MAX(version) FROM schema_versions').fetchone()[0]

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''): h.update(chunk)
    return h.hexdigest()

def uuid7_det(namespace, *parts, when=None):
    """Deterministic UUIDv7: 48-bit ms timestamp (record date, for index locality) + 74 bits from SHA-256 of the
    identity. Re-running the migration yields identical IDs, so loads are idempotent and reconcilable."""
    ms = int((when or datetime(2026, 1, 1, tzinfo=timezone.utc)).timestamp() * 1000) & ((1 << 48) - 1)
    digest = int.from_bytes(hashlib.sha256('|'.join(map(str, (namespace,) + parts)).encode()).digest()[:10], 'big')
    rand_a = (digest >> 62) & 0xFFF; rand_b = digest & ((1 << 62) - 1)
    value = (ms << 80) | (0x7 << 76) | (rand_a << 64) | (0b10 << 62) | rand_b
    return str(uuid.UUID(int=value))

def parse_date(value):
    if value in (None, ''): return None
    try: return date.fromisoformat(str(value)[:10])
    except ValueError: return 'INVALID'

def parse_ts_utc(value, local_zone=None):
    """Legacy CURRENT_TIMESTAMP values are UTC 'YYYY-MM-DD HH:MM:SS'; check-in style values are naive local time."""
    if value in (None, ''): return None
    try: dt = datetime.fromisoformat(str(value).replace(' ', 'T'))
    except ValueError: return 'INVALID'
    if dt.tzinfo is None: dt = dt.replace(tzinfo=local_zone or timezone.utc)
    return dt.astimezone(timezone.utc)

def iso(v):
    return v.isoformat().replace('+00:00', 'Z') if isinstance(v, datetime) else (v.isoformat() if isinstance(v, date) else v)

def json_list(value):
    if value in (None, ''): return []
    try:
        v = json.loads(value)
        return v if isinstance(v, list) else 'INVALID'
    except (TypeError, ValueError): return 'INVALID'

def norm_email(v): return (v or '').strip().lower() or None
def norm_name(v):
    v = unicodedata.normalize('NFKC', v or '').casefold()
    v = re.sub(r'[ً-ٰٟ]', '', v)                     # Arabic diacritics
    v = v.replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا').replace('ة', 'ه').replace('ى', 'ي')
    v = re.sub(r'\b(llc|ltd|s\.?a\.?e\.?|inc|co|company|شركة)\b', '', v)
    return re.sub(r'[^\w]+', ' ', v).strip()
def norm_phone(v):
    d = re.sub(r'\D', '', v or '')
    return d[-10:] if len(d) >= 10 else (d or None)

def week_start(d, first_weekday):
    """first_weekday uses Python weekday numbering (Mon=0 … Sun=6); legacy Egyptian work week starts Sunday (6)."""
    return d - timedelta(days=(d.weekday() - first_weekday) % 7)

def local_zone(name):
    try: return ZoneInfo(name)
    except Exception: return timezone.utc
