"""Transform a COPY of a legacy Northstar SQLite database into the versioned interchange format consumed by the new
platform's importer (FR-MIG-01). Read-only on the source; never executes legacy application code.

Usage: python3 transform.py <copy.sqlite3> <legacy_data_dir> <out_dir> <tenant_slug> <migration_date YYYY-MM-DD>

Output (<out_dir>):
  entities/<context.entity>.ndjson   records in the target model (one JSON object per line)
  archive/<legacy_table>.ndjson      rows kept as read-only history (classification tagged)
  external_ids.ndjson                legacy (table,id) -> new UUID map  (DATABASE_ARCHITECTURE §10)
  rejects.ndjson                     rows that could not be transformed, with reasons (never silently dropped)
  review.ndjson                      items requiring human confirmation before production load
  manifest.json                      counts, hashes, parameters
"""
import json, pathlib, re, sys, collections, shutil
from datetime import date, datetime, timedelta, timezone
from common import *

FORMAT_VERSION = '1.0'
RESTRICTED_ARCHIVE = {'payroll', 'salary_components', 'complaints', 'case_history', 'case_access', 'candidates', 'interviews', 'jobs',
                      'termination_requests', 'resignations', 'employee_history', 'attendance', 'attendance_reviews', 'attendance_corrections',
                      'audit_logs', 'performance_notes', 'review_discussions'}

class Ctx:
    def __init__(self, src, data_dir, out, slug, mig_date):
        self.db = open_ro(src); self.src = src; self.data_dir = pathlib.Path(data_dir); self.out = pathlib.Path(out); self.slug = slug
        self.mig_date = date.fromisoformat(mig_date); self.T = set(tables(self.db))
        self.settings = {r['key']: json.loads(r['value']) for r in rows(self.db, 'settings')}
        self.tz = local_zone(self.settings.get('timezone', 'UTC')); self.currency = self.settings.get('currency', 'EGP')
        self.org = uuid7_det(slug, 'organization')
        self.ids = {}; self.files = collections.defaultdict(list); self.counts = collections.Counter()
        self.migrated = collections.defaultdict(set); self.rejected = collections.Counter()
        if self.out.exists(): shutil.rmtree(self.out)
        (self.out / 'entities').mkdir(parents=True); (self.out / 'archive').mkdir()

    def rows(self, t): return rows(self.db, t)
    def nid(self, table, legacy_id, when=None):
        """Stable new ID for a legacy row (timestamp part from the record date when available)."""
        key = (table, legacy_id)
        if key not in self.ids: self.ids[key] = uuid7_det(self.slug, table, legacy_id, when=when)
        return self.ids[key]
    def ref(self, table, legacy_id):
        return None if legacy_id in (None, '') else self.nid(table, legacy_id)
    def write(self, name, rec):
        with open(self.out / name, 'a', encoding='utf-8') as f: f.write(json.dumps(rec, ensure_ascii=False, sort_keys=True, default=iso) + '\n')
    def emit(self, entity, rec, table=None, legacy_id=None, primary=True):
        rec = {'entity': entity, 'organization_id': self.org, **rec}
        if table is not None:
            rec['legacy'] = {'table': table, 'id': legacy_id}
            self.write('external_ids.ndjson', {'source': 'legacy_northstar', 'table': table, 'legacy_id': legacy_id, 'entity': entity, 'id': rec['id']})
            if primary: self.migrated[table].add(legacy_id)
        self.write(f'entities/{entity}.ndjson', rec); self.counts[entity] += 1
    def reject(self, table, legacy_id, reason):
        self.write('rejects.ndjson', {'table': table, 'legacy_id': legacy_id, 'reason': reason}); self.rejected[table] += 1
    def review(self, entity, record_id, kind, detail):
        self.write('review.ndjson', {'entity': entity, 'id': record_id, 'kind': kind, 'detail': detail})
    def when(self, r, *cols):
        for c in cols:
            v = r.get(c)
            if v:
                t = parse_ts_utc(v, self.tz) if len(str(v)) > 10 else parse_date(v)
                if isinstance(t, datetime): return t
                if isinstance(t, date): return datetime(t.year, t.month, t.day, tzinfo=timezone.utc)
        return None
    def d(self, v, table, lid, col):
        x = parse_date(v)
        if x == 'INVALID': raise ValueError(f'invalid date in {col}: {v!r}')
        return x
    def ts(self, v):
        x = parse_ts_utc(v, timezone.utc)
        if x == 'INVALID': raise ValueError(f'invalid timestamp {v!r}')
        return x

def run(c):
    S = c.settings; today = c.mig_date
    roles_by_emp = {u['employee_id']: u['role'] for u in c.rows('users')}
    admin_shell = {eid for eid, r in roles_by_emp.items() if r == 'admin'}

    # ---------------- tenancy ----------------
    c.emit('iam.organizations', {'id': c.org, 'name': S.get('company_name', 'Legacy organization'), 'default_currency': c.currency,
           'timezone': S.get('timezone', 'UTC'), 'default_locale': 'en', 'status': 'migrating'}, 'settings', 'company')
    c.review('iam.organizations', c.org, 'confirm', 'default locale (ar/en) not stored in legacy; set during onboarding')
    country = {'Africa/Cairo': 'EG', 'Asia/Riyadh': 'SA', 'Asia/Dubai': 'AE'}.get(S.get('timezone'), None)
    le = uuid7_det(c.slug, 'legal_entity', 1)
    c.emit('iam.legal_entities', {'id': le, 'legal_name_en': S.get('company_name'), 'legal_name_ar': None, 'country': country,
           'base_currency': c.currency, 'tax_registration': None, 'einvoice_profile': None, 'invoice_series': 'INV'}, 'settings', 'legal_entity', primary=False)
    c.review('iam.legal_entities', le, 'needs_input', f'tax registration, Arabic legal name and e-invoicing profile required; country inferred from timezone = {country}')
    workdays = S.get('workdays', [6, 0, 1, 2, 3])
    first_day = next((d for d in workdays if (d - 1) % 7 not in workdays), workdays[0])
    hours_day = int(S.get('end_hour', 18)) - int(S.get('start_hour', 9))
    joined = [parse_date(e['joined']) for e in c.rows('employees') if parse_date(e['joined']) not in (None, 'INVALID')]
    eff = min(joined) if joined else today
    for kind, value in [('work_week', {'workdays_python_weekday': workdays, 'first_day': first_day, 'hours_per_day': hours_day}),
                        ('leave', {'count_mode': S.get('leave_count_mode', 'calendar')}),
                        ('approvals', {'leave_chain': S.get('approval_chain', ['leader'])})]:
        c.emit('tenancy.policies', {'id': uuid7_det(c.slug, 'policy', kind), 'kind': kind, 'effective_from': eff, 'value': value}, 'settings', kind, primary=False)
    # Every settings row is consumed into the organization, legal entity or policies above (key-value table, not 1:1).
    c.migrated['settings'] = {r['key'] for r in c.rows('settings')}
    c.migrated['settings'].discard(None)

    # ---------------- organization structure ----------------
    for r in c.rows('departments'): c.emit('people.departments', {'id': c.nid('departments', r['id']), 'name_en': r['name'], 'name_ar': None}, 'departments', r['id'])
    for r in c.rows('seniorities'): c.emit('people.seniorities', {'id': c.nid('seniorities', r['id']), 'name_en': r['name'], 'target_factor': r['target_factor']}, 'seniorities', r['id'])
    for r in c.rows('positions'):
        pid = c.nid('positions', r['id']); c.emit('people.positions', {'id': pid, 'title_en': r['title'], 'title_ar': None}, 'positions', r['id'])
        skills = json_list(r['required_skills'])
        for s in (skills if isinstance(skills, list) else []):
            c.emit('people.position_skills', {'id': uuid7_det(c.slug, 'position_skill', r['id'], s), 'position_id': pid, 'skill': s})
        if skills == 'INVALID': c.review('people.positions', pid, 'data_quality', 'required_skills JSON invalid; skills dropped')
    for r in c.rows('teams'):
        c.emit('people.teams', {'id': c.nid('teams', r['id']), 'name_en': r['name'], 'department_id': c.ref('departments', r['department_id']),
               'team_lead_id': None if r.get('leader_id') in admin_shell else c.ref('employees', r.get('leader_id')),
               'manager_id': None if r.get('manager_id') in admin_shell else c.ref('employees', r.get('manager_id'))}, 'teams', r['id'])
    for r in c.rows('career_paths'):
        c.emit('people.career_paths', {'id': c.nid('career_paths', r['id']), 'from_position_id': c.ref('positions', r['from_position_id']),
               'to_position_id': c.ref('positions', r['to_position_id']), 'required_skills': json_list(r['required_skills']),
               'minimum_proficiency': r['minimum_proficiency'], 'minimum_months': r['minimum_months'], 'notes': r['notes']}, 'career_paths', r['id'])

    # ---------------- people + identity ----------------
    users_by_emp = {u['employee_id']: u for u in c.rows('users')}
    status_map = {'Active': 'active', 'Onboarding': 'onboarding', 'Notice': 'notice', 'Archived': 'ended'}
    for e in c.rows('employees'):
        try:
            when = c.when(e, 'joined'); u = users_by_emp.get(e['id'])
            ident = uuid7_det(c.slug, 'identity', norm_email(u['email'] if u else e['email']))
            c.emit('iam.identities', {'id': ident, 'email': norm_email(u['email'] if u else e['email']), 'password_migrated': False,
                   'status': 'invitation_required', 'mfa_enrolled': False}, 'users' if u else 'employees', (u or e)['id'], primary=bool(u))
            mid = c.nid('memberships', e['id'], when)
            emp_status = status_map.get(e['status'])
            if emp_status is None: raise ValueError(f'unknown employee status {e["status"]!r}')
            c.emit('iam.memberships', {'id': mid, 'identity_id': ident, 'type': 'staff', 'status': 'invited' if emp_status != 'ended' else 'deactivated',
                   'employee_profile_id': None if e['id'] in admin_shell else c.nid('employees', e['id'], when)}, 'employees', e['id'], primary=False)
            legacy_role = u['role'] if u else 'employee'
            template, note = ROLE_MAP.get(legacy_role, (None, None))
            if template is None: raise ValueError(f'no role mapping for {legacy_role!r}')
            scope = {'team_lead': ('team', c.ref('teams', e['team_id'])), 'department_head': ('department', c.ref('departments', e['department_id'])),
                     'sales_manager': ('team', c.ref('teams', e['team_id']))}.get(template, ('organization' if template in ('organization_owner', 'executive', 'hr_manager', 'finance_staff', 'agency_admin') else 'own', None))
            classes = {'organization_owner': ['COMP', 'COST'], 'hr_manager': ['COMP', 'PERS', 'HLTH', 'PERF'], 'finance_staff': ['COST'], 'executive': ['COST']}.get(template, [])
            mr = uuid7_det(c.slug, 'membership_role', e['id'], template)
            c.emit('iam.membership_roles', {'id': mr, 'membership_id': mid, 'role_template': template, 'scope': scope[0], 'scope_target_id': scope[1],
                   'sensitive_classes': classes, 'legacy_role': legacy_role}, 'users' if u else 'employees', (u or e)['id'], primary=False)
            if note: c.review('iam.membership_roles', mr, 'confirm_role', f'legacy role {legacy_role!r} -> {template}: {note}')
            if e['id'] in admin_shell:
                c.review('iam.memberships', mid, 'info', 'legacy admin had a placeholder employee row; migrated as Agency Admin membership without HR profile or compensation')
                c.migrated['employees'].add(e['id']); continue
            pid = c.nid('employees', e['id'], when)
            c.emit('people.employee_profiles', {'id': pid, 'membership_id': mid, 'employee_number': e['code'], 'full_name_en': e['name'], 'full_name_ar': None,
                   'department_id': c.ref('departments', e['department_id']), 'team_id': c.ref('teams', e['team_id']), 'position_id': c.ref('positions', e['position_id']),
                   'seniority_id': c.ref('seniorities', e.get('seniority_id')), 'manager_id': c.ref('employees', e['manager_id']),
                   'team_lead_id': c.ref('employees', e['leader_id']), 'employment_type': e['employment_type'], 'work_mode': (e['work_mode'] or '').lower() or None,
                   'start_date': c.d(e['joined'], 'employees', e['id'], 'joined'), 'status': emp_status,
                   'weekly_capacity_minutes': hours_day * len(workdays) * 60, 'annual_leave_days': e['annual_days']}, 'employees', e['id'])
            c.emit('people.compensation_records', {'id': uuid7_det(c.slug, 'compensation', e['id']), 'employee_profile_id': pid, 'class': 'COMP',
                   'amount_minor': e['salary_cents'], 'currency': c.currency, 'period': 'monthly', 'effective_from': c.d(e['joined'], 'employees', e['id'], 'joined'),
                   'source_note': 'current salary at migration; earlier changes remain in archived employee_history'}, 'employees', e['id'], primary=False)
            c.emit('people.personal_details', {'id': uuid7_det(c.slug, 'personal', e['id']), 'employee_profile_id': pid, 'class': 'PERS',
                   'work_email': norm_email(e['email']), 'phone': e['phone'] or None, 'certifications': e.get('certifications') or None}, 'employees', e['id'], primary=False)
            skills = json_list(e['skills'])
            if isinstance(skills, list):
                seen = {}; [seen.setdefault(x.strip().casefold(), x.strip()) for x in skills if isinstance(x, str) and x.strip()]
                if len(seen) != len(skills): c.review('people.employee_profiles', pid, 'data_quality', f'duplicate/blank skills removed from legacy list {skills}')
                skills = list(seen.values())
            for s in (skills if isinstance(skills, list) else []):
                c.emit('people.skill_assessments', {'id': uuid7_det(c.slug, 'declared_skill', e['id'], s), 'employee_profile_id': pid, 'skill': s, 'level': None,
                       'evidence': 'declared on legacy profile (unassessed)', 'assessed_at': None}, 'employees', e['id'], primary=False)
        except (ValueError, TypeError) as ex: c.reject('employees', e['id'], str(ex))
    for r in c.rows('employee_skills'):
        c.emit('people.skill_assessments', {'id': c.nid('employee_skills', r['id']), 'employee_profile_id': c.ref('employees', r['employee_id']), 'skill': r['name'],
               'level': r['proficiency'], 'evidence': 'legacy assessment', 'assessed_at': c.d(r['assessed_at'], 'employee_skills', r['id'], 'assessed_at')}, 'employee_skills', r['id'])
    for r in c.rows('team_access'):
        lid = f"{r['user_id']}-{r['team_id']}"
        emp_id = next((u['employee_id'] for u in c.rows('users') if u['id'] == r['user_id']), None)
        c.emit('iam.membership_roles', {'id': uuid7_det(c.slug, 'team_access', lid), 'membership_id': c.ref('memberships', emp_id), 'role_template': 'team_supervision_grant',
               'scope': 'team', 'scope_target_id': c.ref('teams', r['team_id']), 'sensitive_classes': []}, 'team_access', lid)
    for r in c.rows('contracts'):
        c.emit('people.employment_terms', {'id': c.nid('contracts', r['id']), 'employee_profile_id': c.ref('employees', r['employee_id']), 'title': r['title'],
               'start_date': c.d(r['start'], 'contracts', r['id'], 'start'), 'end_date': c.d(r['end'], 'contracts', r['id'], 'end'),
               'probation_end': c.d(r['probation_end'], 'contracts', r['id'], 'probation_end'), 'notice_days': r['notice_days'], 'status': (r['status'] or '').lower()}, 'contracts', r['id'])

    # ---------------- leave ----------------
    types = {r['id']: r for r in c.rows('leave_types')}
    for r in types.values():
        c.emit('people.leave_types', {'id': c.nid('leave_types', r['id']), 'name_en': r['name'], 'unit': r['unit'], 'deducts_balance': bool(r['deduct_balance']),
               'unpaid_fraction': r['payroll_factor']}, 'leave_types', r['id'])
    mode = S.get('leave_count_mode', 'calendar'); usage = collections.Counter()
    hol = {r['day'] for r in c.rows('holidays')}
    for r in c.rows('leave_requests'):
        try:
            start, end = c.d(r['start'], 'leave_requests', r['id'], 'start'), c.d(r['end'], 'leave_requests', r['id'], 'end')
            lt = types[r['type_id']]; rid = c.nid('leave_requests', r['id'], c.when(r, 'created_at'))
            st = {'Pending': 'pending', 'Approved': 'approved', 'Rejected': 'rejected'}.get(r['status'])
            if st is None: raise ValueError(f'unknown leave status {r["status"]!r}')
            c.emit('people.leave_requests', {'id': rid, 'employee_profile_id': c.ref('employees', r['employee_id']), 'leave_type_id': c.ref('leave_types', r['type_id']),
                   'start_date': start, 'end_date': end, 'units': r['units'], 'unit': lt['unit'], 'status': st, 'reason': r['reason'],
                   'decision_reason': r['decision_reason'] or None, 'class': 'HLTH' if 'sick' in lt['name'].lower() else None}, 'leave_requests', r['id'])
            days = [start + timedelta(n) for n in range((end - start).days + 1)]
            if lt['unit'] == 'days' and mode == 'workdays': days = [x for x in days if x.weekday() in workdays and x.isoformat() not in hol]
            for x in days:
                c.emit('people.leave_request_days', {'id': uuid7_det(c.slug, 'leave_day', r['id'], x), 'leave_request_id': rid, 'day': x, 'part': 'full',
                       'minutes': int(r['units'] * 60) if lt['unit'] == 'hours' else None})
            if st == 'approved' and lt['deduct_balance']:
                usage[(r['employee_id'], start.year)] += r['units']
                c.emit('people.leave_ledger_entries', {'id': uuid7_det(c.slug, 'ledger_use', r['id']), 'employee_profile_id': c.ref('employees', r['employee_id']),
                       'leave_type_id': c.ref('leave_types', r['type_id']), 'year': start.year, 'kind': 'usage', 'days': -r['units'], 'leave_request_id': rid, 'entry_date': start})
        except (ValueError, KeyError, TypeError) as ex: c.reject('leave_requests', r['id'], str(ex))
    annual = next((t['id'] for t in types.values() if t['deduct_balance']), None)
    for r in c.rows('leave_balances'):
        lid = f"{r['employee_id']}-{r['year']}"
        if r['employee_id'] in admin_shell: c.migrated['leave_balances'].add(lid); continue
        c.emit('people.leave_ledger_entries', {'id': uuid7_det(c.slug, 'ledger_open', lid), 'employee_profile_id': c.ref('employees', r['employee_id']), 'leave_type_id': c.ref('leave_types', annual),
               'year': r['year'], 'kind': 'entitlement', 'days': r['entitlement'], 'entry_date': date(r['year'], 1, 1)}, 'leave_balances', lid)
        gap = round(r['used'] - usage[(r['employee_id'], r['year'])], 4)
        if gap:   # legacy 'used' not explained by migrated approved requests -> explicit, reviewable adjustment
            aid = uuid7_det(c.slug, 'ledger_adj', lid)
            c.emit('people.leave_ledger_entries', {'id': aid, 'employee_profile_id': c.ref('employees', r['employee_id']), 'leave_type_id': c.ref('leave_types', annual),
                   'year': r['year'], 'kind': 'legacy_adjustment', 'days': -gap, 'entry_date': today}, 'leave_balances', lid, primary=False)
            c.review('people.leave_ledger_entries', aid, 'reconcile', f'legacy used={r["used"]} vs approved requests={usage[(r["employee_id"], r["year"])]}')
    for r in c.rows('holidays'):
        c.emit('people.holidays', {'id': c.nid('holidays', r['id']), 'name_en': r['name'], 'day': c.d(r['day'], 'holidays', r['id'], 'day'), 'paid': bool(r['paid']), 'legal_entity_id': le}, 'holidays', r['id'])

    # ---------------- performance (loaded in R3) ----------------
    for r in c.rows('performance_periods'):
        c.emit('people.evaluation_cycles', {'id': c.nid('performance_periods', r['id']), 'name': r['name'], 'start_date': c.d(r['start'], 'p', r['id'], 'start'), 'end_date': c.d(r['end'], 'p', r['id'], 'end')}, 'performance_periods', r['id'])
    for r in c.rows('kpi_templates'):
        c.emit('people.kpi_templates', {'id': c.nid('kpi_templates', r['id']), 'position_id': c.ref('positions', r['position_id']), 'seniority_id': c.ref('seniorities', r.get('seniority_id')),
               'title': r['title'], 'target': r['target'], 'weight': r['weight'], 'direction': r['direction']}, 'kpi_templates', r['id'])
    for r in c.rows('kpis'):
        c.emit('people.kpis', {'id': c.nid('kpis', r['id']), 'employee_profile_id': c.ref('employees', r['employee_id']), 'evaluation_cycle_id': c.ref('performance_periods', r['period_id']),
               'title': r['title'], 'target': r['target'], 'actual': r['actual'], 'weight': r['weight'], 'direction': r['direction'], 'status': (r['status'] or '').lower().replace(' ', '_'), 'class': 'PERF'}, 'kpis', r['id'])
    for t, ent in (('evaluations', 'people.evaluations'), ('evaluation_appeals', 'people.evaluation_appeals')):
        for r in c.rows(t):
            rec = {k: v for k, v in r.items() if k != 'id'}; rec.update(id=c.nid(t, r['id']), **{'class': 'PERF'})
            for k in list(rec):
                if k in ('employee_id', 'writer_id', 'approver_id', 'reviewer_id', 'subject_id'): rec[k.replace('_id', '_profile_id')] = c.ref('employees', rec.pop(k))
            c.emit(ent, rec, t, r['id'])

    # ---------------- CRM ----------------
    for r in c.rows('lead_sources'): c.emit('crm.lead_sources', {'id': c.nid('lead_sources', r['id']), 'name_en': r['name']}, 'lead_sources', r['id'])
    for r in c.rows('lead_statuses'): c.emit('crm.lead_statuses', {'id': c.nid('lead_statuses', r['id']), 'name_en': r['name'], 'position': r['position']}, 'lead_statuses', r['id'])
    for r in c.rows('pipeline_stages'):
        c.emit('crm.stages', {'id': c.nid('pipeline_stages', r['id']), 'name_en': r['name'], 'position': r['position'], 'probability': r['probability'], 'outcome': r['outcome'].lower()}, 'pipeline_stages', r['id'])
    life = {'Prospect': 'prospect', 'Active client': 'client', 'Former client': 'former'}
    for r in c.rows('accounts'):
        cid = c.nid('accounts', r['id'], c.when(r, 'created_at'))
        lc = life.get(r['status'])
        if lc is None: lc = 'prospect'; c.review('crm.companies', cid, 'confirm', f'unknown legacy status {r["status"]!r} mapped to prospect')
        c.emit('crm.companies', {'id': cid, 'name_en': r['name'], 'name_ar': None, 'industry': r['industry'] or None, 'email': norm_email(r['email']), 'phone': r['phone'] or None,
               'website': r['website'] or None, 'owner_membership_id': c.ref('memberships', r['owner_id']), 'team_id': c.ref('teams', r['team_id']), 'lifecycle': lc,
               'notes': '\n'.join(x for x in (r['business_info'], r['notes']) if x) or None, 'created_at': c.ts(r['created_at'])}, 'accounts', r['id'])
    for r in c.rows('contacts'):
        c.emit('crm.contacts', {'id': c.nid('contacts', r['id'], c.when(r, 'created_at')), 'company_id': c.ref('accounts', r['account_id']), 'name': r['name'], 'job_title': r['job_title'] or None,
               'email': norm_email(r['email']), 'phone': r['phone'] or None, 'preferred_channel': (r['preference'] or '').lower() or None, 'role': r['contact_role'] or None,
               'owner_membership_id': c.ref('memberships', r['owner_id']), 'notes': r['notes'] or None, 'created_at': c.ts(r.get('created_at'))}, 'contacts', r['id'])
    status_ids = {r['name']: c.nid('lead_statuses', r['id']) for r in c.rows('lead_statuses')}
    for r in c.rows('leads'):
        lid = c.nid('leads', r['id'], c.when(r, 'created_at'))
        c.emit('crm.leads', {'id': lid, 'name': r['name'], 'company_name': r['company_name'], 'contact_name': r['contact_name'] or None, 'email': norm_email(r['email']),
               'phone': r['phone'] or None, 'industry': r['industry'] or None, 'source_id': c.ref('lead_sources', r['source_id']), 'owner_membership_id': c.ref('memberships', r['owner_id']),
               'team_id': c.ref('teams', r['team_id']), 'expected_value_minor': r['expected_cents'], 'currency': c.currency, 'interested_services': json_list(r['interested_services']),
               'status_id': status_ids.get(r['status']), 'priority': (r['priority'] or '').lower(), 'qualification': r['qualification'], 'score': r['score'],
               'next_followup': r['next_followup'], 'converted_opportunity_id': c.ref('deals', r['converted_deal_id']), 'notes': r['notes'] or None,
               'created_at': c.ts(r.get('created_at'))}, 'leads', r['id'])
        if r['status'] not in status_ids: c.review('crm.leads', lid, 'data_quality', f'lead status {r["status"]!r} not in configured statuses')
    stage_outcome = {r['id']: r['outcome'] for r in c.rows('pipeline_stages')}
    for r in c.rows('deals'):
        c.emit('crm.opportunities', {'id': c.nid('deals', r['id'], c.when(r, 'created_at')), 'name': r['name'], 'company_id': c.ref('accounts', r['account_id']), 'contact_id': c.ref('contacts', r['contact_id']),
               'owner_membership_id': c.ref('memberships', r['owner_id']), 'team_id': c.ref('teams', r['team_id']), 'stage_id': c.ref('pipeline_stages', r['stage_id']),
               'probability': r['probability'], 'value_minor': r['value_cents'], 'currency': r['currency'], 'expected_close': c.d(r['expected_close'], 'deals', r['id'], 'expected_close'),
               'actual_close': c.d(r['actual_close'], 'deals', r['id'], 'actual_close'), 'services': json_list(r['services']), 'competitors': r['competitors'] or None,
               'lost_reason': r['lost_reason'] or None, 'converted_agreement_id': c.ref('client_contracts', r['converted_contract_id']), 'outcome': stage_outcome[r['stage_id']].lower(),
               'notes': r['notes'] or None, 'created_at': c.ts(r.get('created_at'))}, 'deals', r['id'])
    for r in c.rows('activities'):
        c.emit('crm.activities', {'id': c.nid('activities', r['id'], c.when(r, 'created_at')), 'title': r['title'], 'kind': (r['kind'] or '').lower(), 'lead_id': c.ref('leads', r['lead_id']),
               'contact_id': c.ref('contacts', r['contact_id']), 'company_id': c.ref('accounts', r['account_id']), 'opportunity_id': c.ref('deals', r['deal_id']),
               'owner_membership_id': c.ref('memberships', r['owner_id']), 'due': r['due'], 'status': (r['status'] or '').lower(), 'outcome': r['outcome'] or None, 'notes': r['notes'] or None,
               'created_at': c.ts(r.get('created_at'))}, 'activities', r['id'])
    for r in c.rows('sales_targets'):
        c.emit('crm.sales_targets', {'id': c.nid('sales_targets', r['id']), 'title': r['title'], 'employee_profile_id': c.ref('employees', r['employee_id']), 'team_id': c.ref('teams', r['team_id']),
               'month': r['month'], 'target_minor': r['target_cents'], 'currency': c.currency}, 'sales_targets', r['id'])
    for r in c.rows('crm_custom_fields'):
        c.emit('crm.custom_field_definitions', {'id': c.nid('crm_custom_fields', r['id']), 'entity': {'accounts': 'crm.companies', 'deals': 'crm.opportunities'}.get(r['entity'], r['entity']),
               'name': r['name'], 'kind': r['kind']}, 'crm_custom_fields', r['id'])
    field_entity = {r['id']: r['entity'] for r in c.rows('crm_custom_fields')}
    for r in c.rows('custom_values'):
        lid = f"{r['field_id']}-{r['record_id']}"
        c.emit('crm.custom_field_values', {'id': uuid7_det(c.slug, 'cfv', lid), 'field_id': c.ref('crm_custom_fields', r['field_id']), 'record_id': c.ref(field_entity[r['field_id']], r['record_id']),
               'value': r['value']}, 'custom_values', lid)

    # ---------------- commercial ----------------
    rate_card = uuid7_det(c.slug, 'rate_card', 'legacy')
    priced = [r for r in c.rows('services') if r['price_cents']]
    if priced: c.emit('commercial.rate_cards', {'id': rate_card, 'name': 'Legacy price list', 'currency': c.currency, 'valid_from': today, 'client_company_id': None})
    for r in c.rows('services'):
        sid = c.nid('services', r['id'])
        c.emit('commercial.services', {'id': sid, 'name_en': r['name'], 'name_ar': None, 'description_en': r['description'] or None, 'unit': None, 'active': r['status'] == 'Active'}, 'services', r['id'])
        c.review('commercial.services', sid, 'needs_input', 'unit, Arabic name and effort-by-role template do not exist in legacy')
        if r['price_cents']: c.emit('commercial.rate_card_lines', {'id': uuid7_det(c.slug, 'rcl', r['id']), 'rate_card_id': rate_card, 'service_id': sid, 'sell_price_minor': r['price_cents']})
    deal_cur = {r['id']: r['currency'] for r in c.rows('deals')}
    q_status = {'Draft': 'draft', 'Pending approval': 'submitted', 'Approved': 'approved', 'Rejected': 'rejected', 'Returned for revision': 'returned'}
    for r in c.rows('quotations'):
        qid = c.nid('quotations', r['id'], c.when(r, 'created_at'))
        c.emit('commercial.proposals', {'id': qid, 'title': r['title'], 'opportunity_id': c.ref('deals', r['deal_id']), 'legal_entity_id': le, 'version': r['version'],
               'parent_id': c.ref('quotations', r['parent_id']), 'kind': (r['kind'] or '').lower(), 'valid_until': c.d(r['expires'], 'quotations', r['id'], 'expires'),
               'discount_bp': int(round(r['discount_percent'] * 100)), 'status': q_status.get(r['status'], 'draft'), 'client_status': (r['client_status'] or '').lower().replace(' ', '_'),
               'currency': deal_cur.get(r['deal_id'], c.currency), 'legacy_total_minor': r['total_cents'], 'owner_membership_id': c.ref('memberships', r['owner_id']), 'notes': r['notes'] or None,
               'created_at': c.ts(r.get('created_at'))}, 'quotations', r['id'])
    for r in c.rows('quotation_lines'):
        c.emit('commercial.proposal_lines', {'id': c.nid('quotation_lines', r['id']), 'proposal_id': c.ref('quotations', r['quotation_id']), 'service_id': c.ref('services', r['service_id']),
               'description_en': r['description'], 'quantity': r['quantity'], 'unit_price_minor': r['price_cents'], 'tax_code': 'LEGACY_UNSPECIFIED'}, 'quotation_lines', r['id'])
    proj_template = {r['contract_id']: r['template_id'] for r in c.rows('projects')}
    for r in c.rows('client_contracts'):
        aid = c.nid('client_contracts', r['id'], c.when(r, 'created_at'))
        end = c.d(r['end'], 'client_contracts', r['id'], 'end')
        status = {'Draft': 'draft'}.get(r['status']) or ('active' if r['status'] == 'Approved' and end >= today else 'ended' if r['status'] == 'Approved' else None)
        if status is None: c.reject('client_contracts', r['id'], f'unknown status {r["status"]!r}'); continue
        terms = r['payment_terms'] or ''
        pcts = [(int(m.group(1)), m.group(2).strip()) for m in re.finditer(r'(\d{1,3})%\s*on\s*([^;.]+)', terms)]
        a_type = 'retainer' if re.search(r'(?i)monthly|per month|retainer', terms) else 'fixed'
        c.emit('commercial.agreements', {'id': aid, 'name': r['name'], 'company_id': c.ref('accounts', r['account_id']), 'legal_entity_id': le, 'opportunity_id': c.ref('deals', r['deal_id']),
               'proposal_id': c.ref('quotations', r['quotation_id']), 'owner_membership_id': c.ref('memberships', r['owner_id']), 'type': a_type, 'currency': r['currency'],
               'value_minor': r['value_cents'], 'start_date': c.d(r['start'], 'client_contracts', r['id'], 'start'), 'end_date': end, 'renewal_date': r['renewal'],
               'payment_terms_text': terms, 'services': json_list(r['services']), 'status': status, 'notes': r['notes'] or None,
               'created_at': c.ts(r.get('created_at'))}, 'client_contracts', r['id'])
        c.review('commercial.agreements', aid, 'confirm', f'type inferred as {a_type!r} from payment terms; confirm (legacy had no agreement type)')
        if pcts and sum(p for p, _ in pcts) == 100:
            alloc = 0
            for i, (p, trig) in enumerate(pcts):
                amt = r['value_cents'] * p // 100 if i < len(pcts) - 1 else r['value_cents'] - alloc; alloc += amt
                c.emit('commercial.billing_schedule_items', {'id': uuid7_det(c.slug, 'bsi', r['id'], i), 'agreement_id': aid, 'sequence': i + 1, 'percent': p,
                       'amount_minor': amt, 'trigger': trig, 'status': 'legacy_unknown'}, 'client_contracts', r['id'], primary=False)
            c.review('commercial.agreements', aid, 'confirm', 'billing schedule parsed from free-text payment terms; confirm milestones and which were already invoiced')
        elif terms:
            c.review('commercial.agreements', aid, 'needs_input', 'payment terms could not be parsed into a billing schedule')

    # ---------------- delivery ----------------
    for r in c.rows('delivery_workflows'):
        c.emit('delivery.deliverable_types', {'id': c.nid('delivery_workflows', r['id']), 'name_en': r['name'], 'required_fields': json_list(r['fields'])}, 'delivery_workflows', r['id'])
    for r in c.rows('project_templates'):
        c.emit('delivery.project_templates', {'id': c.nid('project_templates', r['id']), 'name_en': r['name'], 'milestones': json_list(r['workflow']), 'description_en': r['description'] or None}, 'project_templates', r['id'])
    contract_cur = {r['id']: r['currency'] for r in c.rows('client_contracts')}
    proj = {r['id']: r for r in c.rows('projects')}
    for r in proj.values():
        c.emit('delivery.projects', {'id': c.nid('projects', r['id'], c.when(r, 'created_at')), 'name': r['name'], 'company_id': c.ref('accounts', r['account_id']),
               'agreement_id': c.ref('client_contracts', r['contract_id']), 'manager_profile_id': c.ref('employees', r['manager_id']), 'template_id': c.ref('project_templates', r['template_id']),
               'start_date': c.d(r['start'], 'projects', r['id'], 'start'), 'deadline': c.d(r['deadline'], 'projects', r['id'], 'deadline'), 'budget_minor': r['budget_cents'],
               'currency': contract_cur.get(r['contract_id'], c.currency), 'estimated_minutes': int(round(r['estimated_hours'] * 60)), 'status': (r['status'] or '').lower().replace(' ', '_'),
               'priority': (r['priority'] or '').lower(), 'notes': r['notes'] or None, 'results': r['results'] or None, 'created_at': c.ts(r.get('created_at'))}, 'projects', r['id'])
    for r in c.rows('project_members'):
        c.emit('delivery.project_members', {'id': c.nid('project_members', r['id']), 'project_id': c.ref('projects', r['project_id']), 'employee_profile_id': c.ref('employees', r['employee_id']),
               'responsibility': r['responsibility'] or None, 'capabilities': json_list(r.get('capabilities', '[]'))}, 'project_members', r['id'])
    for r in c.rows('milestones'):
        c.emit('delivery.milestones', {'id': c.nid('milestones', r['id']), 'project_id': c.ref('projects', r['project_id']), 'title': r['title'], 'due': c.d(r['due'], 'milestones', r['id'], 'due'), 'status': (r['status'] or '').lower()}, 'milestones', r['id'])
    for r in c.rows('project_risks'):
        c.emit('delivery.risks', {'id': c.nid('project_risks', r['id']), 'project_id': c.ref('projects', r['project_id']), 'title': r['title'], 'severity': (r['severity'] or '').lower(),
               'mitigation': r['mitigation'], 'owner_profile_id': c.ref('employees', r['owner_id']), 'status': (r['status'] or '').lower()}, 'project_risks', r['id'])
    for r in c.rows('campaigns'):
        p = proj[r['project_id']]
        c.emit('results.campaigns', {'id': c.nid('campaigns', r['id']), 'company_id': c.ref('accounts', p['account_id']), 'project_id': c.ref('projects', r['project_id']), 'name': r['name'],
               'channel': r['channel'], 'objective': r['objective'], 'start_date': c.d(r['start'], 'campaigns', r['id'], 'start'), 'end_date': c.d(r['end'], 'campaigns', r['id'], 'end'),
               'currency': contract_cur.get(p['contract_id'], c.currency), 'media_budget_minor': r['advertising_budget_cents'], 'media_spend_minor': r['advertising_spend_cents'],
               'legacy_metrics': {'impressions': r['impressions'], 'clicks': r['clicks'], 'conversions': r['conversions'], 'attributed_revenue_minor': r['attributed_revenue_cents']},
               'status': (r['status'] or '').lower(), 'extension_reason': r.get('extension_reason') or None}, 'campaigns', r['id'])
    for r in c.rows('tasks'):
        try:
            st = TASK_STATUS.get(r['status'])
            if st is None: raise ValueError(f'unknown task status {r["status"]!r}')
            c.emit('delivery.tasks', {'id': c.nid('tasks', r['id']), 'project_id': c.ref('projects', r.get('project_id')), 'team_id': c.ref('teams', r['team_id']),
                   'assignee_profile_id': c.ref('employees', r['employee_id']), 'assigned_by_profile_id': c.ref('employees', r.get('assigned_by')), 'department_id': c.ref('departments', r.get('department_id')),
                   'title': r['title'], 'due_date': c.d(r['due'], 'tasks', r['id'], 'due'), 'priority': (r['priority'] or '').lower(), 'complexity': r['complexity'],
                   'estimate_minutes': int(round(r['estimated_hours'] * 60)), 'legacy_actual_minutes': int(round((r['actual_hours'] or 0) * 60)), 'status': st,
                   'approved': r['status'] == 'Approved', 'quality_score': r.get('quality_score'), 'delay_context': r.get('delay_context') or None,
                   'required_skills': json_list(r.get('required_skills', '[]'))}, 'tasks', r['id'])
        except ValueError as ex: c.reject('tasks', r['id'], str(ex))
    for r in c.rows('task_dependencies'):
        lid = f"{r['task_id']}-{r['depends_on_id']}"
        c.emit('delivery.task_dependencies', {'id': uuid7_det(c.slug, 'dep', lid), 'task_id': c.ref('tasks', r['task_id']), 'depends_on_task_id': c.ref('tasks', r['depends_on_id'])}, 'task_dependencies', lid)
    for r in c.rows('task_comments'):
        c.emit('collab.comments', {'id': c.nid('task_comments', r['id']), 'subject_type': 'delivery.tasks', 'subject_id': c.ref('tasks', r['task_id']), 'author_profile_id': c.ref('employees', r['author_id']),
               'body': r['comment'], 'visibility': 'internal', 'created_at': c.ts(r['created_at'])}, 'task_comments', r['id'])
    d_status = {'Draft': 'draft', 'Under Review': 'in_review', 'Revision Required': 'changes_requested', 'Approved': 'approved_internal'}
    for r in c.rows('deliverables'):
        c.emit('delivery.deliverables', {'id': c.nid('deliverables', r['id'], c.when(r, 'created_at')), 'project_id': c.ref('projects', r['project_id']), 'task_id': c.ref('tasks', r['task_id']),
               'contributor_profile_id': c.ref('employees', r['employee_id']), 'title': r['title'], 'type_name': r['kind'], 'brief': r['brief'], 'asset_url': r['asset_url'] or None,
               'publish_at': r['publish_at'], 'status': d_status.get(r['status'], (r['status'] or '').lower()), 'version': r['version'], 'quality_score': r['quality_score'],
               'revisions': r['revisions'], 'content_data': json.loads(r.get('content_data') or '{}'), 'created_at': c.ts(r.get('created_at'))}, 'deliverables', r['id'])
    for r in c.rows('deliverable_reviews'):
        c.emit('delivery.deliverable_reviews', {'id': c.nid('deliverable_reviews', r['id']), 'deliverable_id': c.ref('deliverables', r['deliverable_id']), 'reviewer_profile_id': c.ref('employees', r['reviewer_id']),
               'decision': r['decision'], 'comment': r['comment'], 'quality_score': r['quality_score'], 'created_at': c.ts(r['created_at'])}, 'deliverable_reviews', r['id'])

    # ---------------- time ----------------
    task_project = {r['id']: r.get('project_id') for r in c.rows('tasks')}
    billable_projects = {pid for pid, p in proj.items() if p['contract_id']}
    sheets = {}
    for r in c.rows('time_records'):
        try:
            day = c.d(r['day'], 'time_records', r['id'], 'day'); ws = week_start(day, first_day); key = (r['employee_id'], ws)
            if key not in sheets:
                sheets[key] = uuid7_det(c.slug, 'timesheet', r['employee_id'], ws)
                c.emit('resourcing.timesheets', {'id': sheets[key], 'employee_profile_id': c.ref('employees', r['employee_id']), 'week_start': ws, 'status': 'approved',
                       'approved_by_profile_id': None, 'approval_note': 'Legacy import: no timesheet approval existed; locked as historical record'})
            pid = task_project.get(r['task_id'])
            c.emit('resourcing.time_entries', {'id': c.nid('time_records', r['id']), 'timesheet_id': sheets[key], 'employee_profile_id': c.ref('employees', r['employee_id']),
                   'task_id': c.ref('tasks', r['task_id']), 'project_id': c.ref('projects', pid), 'work_date': day, 'minutes': int(round(r['hours'] * 60)),
                   'billable': pid in billable_projects, 'billable_inferred': True, 'notes': r['notes'] or None}, 'time_records', r['id'])
        except ValueError as ex: c.reject('time_records', r['id'], str(ex))
    if sheets: c.review('resourcing.time_entries', None, 'confirm', 'billable flag inferred (task belongs to a project with an agreement); legacy had no billable flag')

    # ---------------- finance ----------------
    contract = {r['id']: r for r in c.rows('client_contracts')}
    inv_status = {'Draft': 'draft', 'Issued': 'issued', 'Cancelled': 'void'}
    for r in c.rows('invoices'):
        k = contract[r['contract_id']]; iid = c.nid('invoices', r['id'], c.when(r, 'issued'))
        c.emit('finance.invoices', {'id': iid, 'legal_entity_id': le, 'company_id': c.ref('accounts', k['account_id']), 'agreement_id': c.ref('client_contracts', r['contract_id']),
               'number': r['number'], 'series': 'LEGACY', 'issue_date': c.d(r['issued'], 'invoices', r['id'], 'issued'), 'due_date': c.d(r['due'], 'invoices', r['id'], 'due'),
               'currency': k['currency'], 'status': inv_status[r['status']], 'total_minor': r['amount_cents'], 'tax_minor': None, 'einvoice_status': 'not_applicable_legacy', 'notes': r['notes'] or None}, 'invoices', r['id'])
        c.emit('finance.invoice_lines', {'id': uuid7_det(c.slug, 'invl', r['id']), 'invoice_id': iid, 'source_type': 'legacy', 'description_en': f'Legacy invoice amount — {k["name"]}',
               'quantity': 1, 'unit_price_minor': r['amount_cents'], 'tax_code': 'LEGACY_UNSPECIFIED', 'total_minor': r['amount_cents']}, 'invoices', r['id'], primary=False)
    if c.rows('invoices'): c.review('finance.invoices', None, 'needs_input', 'legacy invoices carry no tax breakdown; Finance must confirm tax treatment; they were never submitted for e-invoicing')
    for r in c.rows('payments'):
        k = contract[r['contract_id']]; pid = c.nid('payments', r['id'], c.when(r, 'day'))
        c.emit('finance.payments', {'id': pid, 'company_id': c.ref('accounts', k['account_id']), 'agreement_id': c.ref('client_contracts', r['contract_id']), 'amount_minor': r['amount_cents'],
               'currency': k['currency'], 'received_date': c.d(r['day'], 'payments', r['id'], 'day'), 'reference': r['reference'], 'notes': r['notes'] or None}, 'payments', r['id'])
        if r.get('invoice_id'):
            c.emit('finance.payment_allocations', {'id': uuid7_det(c.slug, 'alloc', r['id']), 'payment_id': pid, 'invoice_id': c.ref('invoices', r['invoice_id']), 'amount_minor': r['amount_cents']}, 'payments', r['id'], primary=False)
        else:
            c.review('finance.payments', pid, 'confirm', 'receipt not allocated to an invoice in legacy; migrated as unallocated client credit')
    kind = {'Internal': 'internal', 'External production': 'external_production', 'Advertising spend': 'media_spend'}
    for r in c.rows('project_costs'):
        p = proj[r['project_id']]
        c.emit('finance.project_costs', {'id': c.nid('project_costs', r['id']), 'project_id': c.ref('projects', r['project_id']), 'title': r['title'], 'kind': kind[r['kind']],
               'amount_minor': r['amount_cents'], 'currency': contract_cur.get(p['contract_id'], c.currency), 'cost_date': c.d(r['day'], 'project_costs', r['id'], 'day'), 'reason': r['reason']}, 'project_costs', r['id'])
    for t, ent in (('vendor_bills', 'finance.vendor_bills'), ('expense_claims', 'finance.expenses')):
        for r in c.rows(t):
            rec = {k: v for k, v in r.items() if k != 'id'}; rec['id'] = c.nid(t, r['id']); c.emit(ent, rec, t, r['id'])

    # ---------------- files ----------------
    def file_rec(t, r, bucket, link):
        path = None
        for base in (pathlib.Path(c.src).parent / (pathlib.Path(c.src).stem + '-files') / bucket, c.data_dir / bucket):
            if (base / r['storage_key']).is_file(): path = base / r['storage_key']; break
        if path is None: c.reject(t, r['id'], f'file object missing: {bucket}/{r["storage_key"]}'); return
        c.emit('files.files', {'id': c.nid(t, r['id']), 'name': r['name'], 'mime': r['mime'], 'sha256': sha256_file(path), 'size': path.stat().st_size,
               'source_object': f'{bucket}/{r["storage_key"]}', 'scan_status': 'pending', **link}, t, r['id'])
    for r in c.rows('documents'):
        file_rec('documents', r, 'uploads', {'subject_type': 'people.employee_profiles' if r['employee_id'] else 'archive.candidates',
                 'subject_id': c.ref('employees', r['employee_id']) if r['employee_id'] else f"legacy-candidate-{r['candidate_id']}", 'class': 'PERS'})
    for r in c.rows('business_attachments'):
        file_rec('business_attachments', r, 'business-uploads', {'subject_type': r['entity'], 'subject_id': c.ref(r['entity'], r['record_id'])})

    # ---------------- archive ----------------
    for t in sorted(c.T):
        if DISPOSITION.get(t, '').startswith('archive'):
            for r in c.rows(t):
                c.write(f'archive/{t}.ndjson', {'classification': 'restricted' if t in RESTRICTED_ARCHIVE else 'internal', 'table': t, 'row': r})
                c.counts[f'archive:{t}'] += 1

def main(src, data_dir, out, slug, mig_date):
    c = Ctx(src, data_dir, out, slug, mig_date); run(c)
    files = sorted(p for p in pathlib.Path(out).rglob('*.ndjson'))
    manifest = {'format_version': FORMAT_VERSION, 'tenant_slug': slug, 'organization_id': c.org, 'migration_date': mig_date, 'source': str(src),
                'source_sha256': sha256_file(src), 'source_schema_version': schema_version(c.db), 'entity_counts': dict(sorted(c.counts.items())),
                'rejected_by_table': dict(c.rejected), 'migrated_rows_by_table': {t: len(v) for t, v in sorted(c.migrated.items())},
                'files': {str(p.relative_to(out)): sha256_file(p) for p in files}}
    pathlib.Path(out, 'manifest.json').write_text(json.dumps(manifest, indent=2, ensure_ascii=False))
    print(f'organization {c.org}: {sum(v for k, v in c.counts.items() if not k.startswith("archive:"))} entity records, '
          f'{sum(v for k, v in c.counts.items() if k.startswith("archive:"))} archived rows, {sum(c.rejected.values())} rejects')

if __name__ == '__main__':
    main(*sys.argv[1:6])
