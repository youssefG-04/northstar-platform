"""Profile a COPY of a legacy Northstar SQLite database before migration (read-only).
Usage: python3 profile_legacy.py <copy.sqlite3> <legacy_data_dir> <out.json>
Reports: table inventory + disposition coverage, duplicates, invalid data, orphan/soft references, attachments on disk,
users/permissions, sensitive-data inventory, historical ranges."""
import hashlib, json, sys, pathlib, collections
from common import *

def main(src, data_dir, out):
    db = open_ro(src); data_dir = pathlib.Path(data_dir); T = set(tables(db)); P = {'source': str(src)}
    P['schema_version'] = schema_version(db)
    P['integrity_check'] = db.execute('PRAGMA integrity_check').fetchone()[0]
    P['foreign_key_violations'] = len(db.execute('PRAGMA foreign_key_check').fetchall())
    counts = {t: db.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in sorted(T)}
    P['tables'] = len(T); P['rows_total'] = sum(counts.values())
    P['undisposed_tables'] = sorted(t for t in T if t not in DISPOSITION)
    by = collections.Counter(); rows_by = collections.Counter()
    for t, n in counts.items():
        k = DISPOSITION.get(t, 'UNMAPPED').split(':')[0]; by[k] += 1; rows_by[k] += n
    P['disposition_tables'] = dict(by); P['disposition_rows'] = dict(rows_by)
    P['nonempty_tables'] = {t: n for t, n in counts.items() if n}
    issues = []
    def issue(kind, table, detail, n=1): issues.append({'kind': kind, 'table': table, 'detail': detail, 'count': n})

    # --- duplicates ---------------------------------------------------------------------------------------------
    def dups(table, key_fn, label):
        groups = collections.defaultdict(list)
        for r in rows(db, table):
            k = key_fn(r)
            if k: groups[k].append(r['id'])
        d = {k: v for k, v in groups.items() if len(v) > 1}
        if d: issue('duplicate', table, f'{label}: {len(d)} groups e.g. ids {list(d.values())[:3]}', len(d))
    dups('employees', lambda r: norm_email(r['email']), 'same email (case-insensitive)')
    dups('employees', lambda r: norm_name(r['name']), 'same normalised name (possible duplicate person)')
    dups('users', lambda r: norm_email(r['email']), 'same login email (case-insensitive)')
    dups('accounts', lambda r: norm_name(r['name']), 'same normalised company name')
    dups('contacts', lambda r: norm_email(r['email']), 'same contact email')
    dups('leads', lambda r: norm_email(r['email']), 'same lead email')
    dups('leads', lambda r: norm_phone(r['phone']), 'same lead phone')
    # cross-entity: employee email used by a CRM contact (identity collision when portal users are created)
    emp = {norm_email(r['email']) for r in rows(db, 'employees')}
    clash = [r['id'] for r in rows(db, 'contacts') if norm_email(r['email']) in emp]
    if clash: issue('identity_collision', 'contacts', f'contact emails equal to employee emails: {clash[:5]}', len(clash))

    # --- invalid data -------------------------------------------------------------------------------------------
    date_cols = {'employees': ['joined'], 'contracts': ['start', 'end', 'probation_end'], 'leave_requests': ['start', 'end'],
                 'tasks': ['due'], 'projects': ['start', 'deadline'], 'client_contracts': ['start', 'end'], 'deals': ['expected_close', 'actual_close'],
                 'invoices': ['issued', 'due'], 'payments': ['day'], 'time_records': ['day'], 'milestones': ['due'], 'campaigns': ['start', 'end'],
                 'activities': ['due'], 'quotations': ['expires'], 'holidays': ['day']}
    for t, cols in date_cols.items():
        for r in rows(db, t):
            for c in cols:
                if c in r and parse_date(r[c]) == 'INVALID': issue('invalid_date', t, f'id {r["id"]} {c}={r[c]!r}')
    for t, a, b in [('contracts', 'start', 'end'), ('projects', 'start', 'deadline'), ('client_contracts', 'start', 'end'),
                    ('campaigns', 'start', 'end'), ('leave_requests', 'start', 'end'), ('invoices', 'issued', 'due')]:
        bad = [r['id'] for r in rows(db, t) if a in r and b in r and parse_date(r[a]) not in (None, 'INVALID') and parse_date(r[b]) not in (None, 'INVALID') and parse_date(r[b]) < parse_date(r[a])]
        if bad: issue('reversed_range', t, f'{b} before {a}: ids {bad[:5]}', len(bad))
    json_cols = {'employees': ['skills'], 'positions': ['required_skills'], 'leads': ['interested_services'], 'deals': ['services'],
                 'client_contracts': ['services'], 'project_members': ['capabilities'], 'tasks': ['required_skills'], 'jobs': ['skills'], 'candidates': ['skills']}
    for t, cols in json_cols.items():
        for r in rows(db, t):
            for c in cols:
                if c in r and json_list(r[c]) == 'INVALID': issue('invalid_json', t, f'id {r["id"]} {c}={str(r[c])[:40]!r}')
                elif c in r and isinstance(json_list(r[c]), list):
                    vals = [str(x).strip().casefold() for x in json_list(r[c])]
                    if len(vals) != len(set(vals)): issue('duplicate_in_list', t, f'id {r["id"]} {c} repeats values: {r[c]}')
    st = collections.Counter(r['status'] for r in rows(db, 'tasks'))
    unknown = {k: v for k, v in st.items() if k not in TASK_STATUS}
    if unknown: issue('unknown_enum', 'tasks', f'status values without mapping: {unknown}', sum(unknown.values()))
    if st: P['task_status_values'] = dict(st)
    roles = collections.Counter(r['role'] for r in rows(db, 'users'))
    P['user_roles'] = dict(roles)
    unmapped_roles = [k for k in roles if k not in ROLE_MAP]
    if unmapped_roles: issue('unknown_enum', 'users', f'roles without mapping: {unmapped_roles}', len(unmapped_roles))
    per_day = collections.Counter()
    for r in rows(db, 'time_records'): per_day[(r['employee_id'], r['day'])] += r['hours']
    over = [k for k, v in per_day.items() if v > 24]
    if over: issue('rule_violation', 'time_records', f'>24h per person-day: {over[:3]}', len(over))
    ccur = {r['id']: r['currency'] for r in rows(db, 'client_contracts')}
    for r in rows(db, 'deals'):
        if r.get('converted_contract_id') and r['converted_contract_id'] in ccur and ccur[r['converted_contract_id']] != r['currency']:
            issue('currency_mismatch', 'deals', f'deal {r["id"]} currency {r["currency"]} vs contract {ccur[r["converted_contract_id"]]}')
    # soft references (no FK in legacy schema)
    deal_ids = {r['id'] for r in rows(db, 'deals')}
    soft = [r['id'] for r in rows(db, 'leads') if r.get('converted_deal_id') and r['converted_deal_id'] not in deal_ids]
    if soft: issue('orphan_soft_ref', 'leads', f'converted_deal_id points to missing deal: {soft[:5]}', len(soft))
    soft = [r['id'] for r in rows(db, 'deals') if r.get('converted_contract_id') and r['converted_contract_id'] not in ccur]
    if soft: issue('orphan_soft_ref', 'deals', f'converted_contract_id points to missing contract: {soft[:5]}', len(soft))
    # agreements needing human input in the new model
    contracts = rows(db, 'client_contracts')
    if contracts:
        P['client_contract_payment_terms_values'] = dict(collections.Counter(r['payment_terms'] for r in contracts).most_common(8))
        issue('needs_input', 'client_contracts', 'agreement type (fixed / time&materials / retainer) not recorded in legacy; inferred, review required', len(contracts))
    inv = rows(db, 'invoices')
    if inv: issue('needs_input', 'invoices', 'legacy invoices have no tax lines; tax treatment must be confirmed by Finance', len(inv))
    if rows(db, 'settings'):
        issue('needs_input', 'settings', 'legal entity tax registration number and e-invoicing profile do not exist in legacy')

    # --- attachments on disk ------------------------------------------------------------------------------------
    def check_files(table, bucket):
        missing = []; present = 0; size = 0
        for r in rows(db, table):
            for base in (pathlib.Path(src).parent / (pathlib.Path(src).stem + '-files') / bucket, data_dir / bucket):
                f = base / r['storage_key']
                if f.is_file(): present += 1; size += f.stat().st_size; break
            else: missing.append(r['id'])
        if missing: issue('missing_file', table, f'storage objects not found: ids {missing[:5]}', len(missing))
        return {'records': len(rows(db, table)), 'present': present, 'bytes': size, 'missing': len(missing)}
    P['attachments'] = {'documents': check_files('documents', 'uploads'), 'business_attachments': check_files('business_attachments', 'business-uploads')}
    referenced = {r['storage_key'] for t in ('documents', 'business_attachments') for r in rows(db, t)}
    on_disk = [p.name for b in ('uploads', 'business-uploads') for p in (data_dir / b).glob('*') if p.is_file()]
    P['files_on_disk_unreferenced_by_this_db'] = len([n for n in on_disk if n not in referenced])

    # --- users and permissions ----------------------------------------------------------------------------------
    users = rows(db, 'users'); emps = {r['id']: r for r in rows(db, 'employees')}
    def demo_pw(h):
        try: salt, digest = h.split('$', 1)
        except ValueError: return False
        return hashlib.pbkdf2_hmac('sha256', b'Demo2026!', salt.encode(), 260000).hex() == digest
    P['users'] = {'accounts': len(users), 'employees_without_login': len([e for e in emps if e not in {u['employee_id'] for u in users}]),
                  'logins_on_archived_employees': len([u for u in users if emps.get(u['employee_id'], {}).get('status') == 'Archived']),
                  'using_published_demo_password': sum(demo_pw(u['password_hash']) for u in users),
                  'team_access_grants': len(rows(db, 'team_access'))}
    if P['users']['using_published_demo_password']:
        issue('security', 'users', 'accounts use the published demo password - hashes are NOT migrated; invitations/reset required', P['users']['using_published_demo_password'])

    # --- sensitive data inventory & history ranges ----------------------------------------------------------------
    P['sensitive_inventory'] = {k: counts.get(t, 0) for k, t in [('compensation(employees.salary)', 'employees'), ('payroll rows', 'payroll'),
        ('salary components', 'salary_components'), ('complaints', 'complaints'), ('survey responses', 'survey_responses'),
        ('candidates (CVs)', 'candidates'), ('termination requests', 'termination_requests'), ('HR documents', 'documents')]}
    P['sick_leave_requests'] = db.execute("SELECT COUNT(*) FROM leave_requests l JOIN leave_types t ON t.id=l.type_id WHERE t.name LIKE '%ick%'").fetchone()[0]
    def rng(t, c):
        if t not in T or not counts.get(t): return None
        a, b = db.execute(f'SELECT MIN("{c}"), MAX("{c}") FROM "{t}"').fetchone(); return [a, b]
    P['history_ranges'] = {k: rng(t, c) for k, (t, c) in {'attendance': ('attendance', 'day'), 'payroll': ('payroll', 'month'), 'time_records': ('time_records', 'day'),
        'payments': ('payments', 'day'), 'invoices': ('invoices', 'issued'), 'audit_logs': ('audit_logs', 'created_at'), 'deals': ('deals', 'created_at')}.items()}
    P['issues'] = issues
    P['issue_summary'] = dict(collections.Counter(i['kind'] for i in issues))
    pathlib.Path(out).write_text(json.dumps(P, indent=2, ensure_ascii=False, default=str))
    print(json.dumps({k: P[k] for k in ('source', 'schema_version', 'integrity_check', 'foreign_key_violations', 'tables', 'rows_total',
          'undisposed_tables', 'disposition_tables', 'disposition_rows', 'users', 'attachments', 'issue_summary')}, indent=1, default=str))

if __name__ == '__main__':
    main(*sys.argv[1:4])
