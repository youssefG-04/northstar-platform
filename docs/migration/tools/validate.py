"""Validate a transform output against its (read-only) source copy and write a reconciliation report.
Usage: python3 validate.py <copy.sqlite3> <legacy_data_dir> <out_dir>
Exit code 1 if any check FAILs. Checks: row accounting per table, schema/required fields, ID format & uniqueness,
tenant consistency, referential integrity, enumerations, money/hours/leave reconciliation, determinism (re-run), source unchanged."""
import json, pathlib, re, sys, collections, subprocess, uuid
from decimal import Decimal, ROUND_HALF_UP
from common import *

REQUIRED = {
 'iam.organizations': ['name', 'default_currency', 'timezone'], 'iam.legal_entities': ['legal_name_en', 'base_currency'],
 'iam.identities': ['email', 'status'], 'iam.memberships': ['identity_id', 'type', 'status'], 'iam.membership_roles': ['membership_id', 'role_template', 'scope'],
 'people.employee_profiles': ['membership_id', 'full_name_en', 'department_id', 'start_date', 'status'],
 'people.compensation_records': ['employee_profile_id', 'amount_minor', 'currency', 'effective_from'],
 'people.leave_requests': ['employee_profile_id', 'leave_type_id', 'start_date', 'end_date', 'status'],
 'people.leave_ledger_entries': ['employee_profile_id', 'year', 'kind', 'days'],
 'crm.companies': ['name_en', 'owner_membership_id', 'lifecycle'], 'crm.contacts': ['company_id', 'name'],
 'crm.opportunities': ['company_id', 'stage_id', 'value_minor', 'currency', 'expected_close'],
 'commercial.proposals': ['opportunity_id', 'legal_entity_id', 'currency', 'status'], 'commercial.proposal_lines': ['proposal_id', 'quantity', 'unit_price_minor'],
 'commercial.agreements': ['company_id', 'legal_entity_id', 'type', 'currency', 'value_minor', 'start_date', 'end_date', 'status'],
 'delivery.projects': ['name', 'company_id', 'manager_profile_id', 'start_date', 'deadline', 'status'],
 'delivery.tasks': ['assignee_profile_id', 'title', 'due_date', 'status'], 'resourcing.time_entries': ['timesheet_id', 'employee_profile_id', 'work_date', 'minutes'],
 'finance.invoices': ['legal_entity_id', 'agreement_id', 'number', 'issue_date', 'currency', 'status', 'total_minor'],
 'finance.payments': ['company_id', 'amount_minor', 'currency', 'received_date', 'reference'],
}
ENUMS = {
 ('delivery.tasks', 'status'): {'todo', 'in_progress', 'in_review', 'changes_requested', 'blocked', 'done'},
 ('commercial.agreements', 'type'): {'fixed', 'tm', 'retainer'}, ('commercial.agreements', 'status'): {'draft', 'submitted', 'approved', 'active', 'ended', 'terminated'},
 ('people.employee_profiles', 'status'): {'active', 'onboarding', 'notice', 'ended'}, ('people.leave_requests', 'status'): {'pending', 'approved', 'rejected', 'cancelled'},
 ('finance.invoices', 'status'): {'draft', 'issued', 'partially_paid', 'paid', 'void'}, ('crm.companies', 'lifecycle'): {'prospect', 'client', 'former'},
 ('iam.memberships', 'type'): {'staff', 'contractor', 'client'},
}
UUID_RE = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$')

def main(src, data_dir, out):
    out = pathlib.Path(out); db = open_ro(src); man = json.loads((out / 'manifest.json').read_text()); org = man['organization_id']
    results = []
    def check(name, ok, detail=''): results.append({'check': name, 'status': 'PASS' if ok else 'FAIL', 'detail': detail})
    recs = collections.defaultdict(list)
    for f in (out / 'entities').glob('*.ndjson'):
        for line in f.read_text().splitlines(): r = json.loads(line); recs[r['entity']].append(r)
    allrecs = [r for v in recs.values() for r in v]; ids = collections.Counter(r['id'] for r in allrecs)
    archive = collections.Counter()
    for f in (out / 'archive').glob('*.ndjson'): archive[f.stem] = len(f.read_text().splitlines())
    rejects = [json.loads(l) for l in (out / 'rejects.ndjson').read_text().splitlines()] if (out / 'rejects.ndjson').exists() else []
    rej = collections.Counter(r['table'] for r in rejects)

    # 1. source unchanged + row accounting
    check('source copy unchanged during transform (sha256)', sha256_file(src) == man['source_sha256'])
    T = tables(db); unaccounted = []; acct = []
    for t in T:
        n = db.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]; disp = DISPOSITION.get(t)
        if disp is None: unaccounted.append(f'{t}: no disposition'); continue
        kind = disp.split(':')[0]
        if kind == 'migrate': got = man['migrated_rows_by_table'].get(t, 0) + rej.get(t, 0)
        elif kind == 'archive': got = archive.get(t, 0)
        else: got = n
        acct.append((t, kind, n, man['migrated_rows_by_table'].get(t, 0) if kind == 'migrate' else (archive.get(t, 0) if kind == 'archive' else 0), rej.get(t, 0), n if kind == 'exclude' else 0))
        if got != n: unaccounted.append(f'{t}: source {n} vs accounted {got}')
    check('every source table has a disposition and every row is accounted for (migrated + rejected | archived | excluded)', not unaccounted, '; '.join(unaccounted[:5]))

    # 2. ids, tenant, required fields, enums
    check('all IDs are valid UUIDv7', all(UUID_RE.match(r['id']) for r in allrecs))
    dup = [k for k, v in ids.items() if v > 1]
    check('all IDs unique across entities', not dup, f'{len(dup)} duplicates e.g. {dup[:2]}')
    check('every record belongs to the one migrated organization', all(r['organization_id'] == org for r in allrecs))
    missing = [f'{e}.{f} (id {r["id"]})' for e, fs in REQUIRED.items() for r in recs.get(e, []) for f in fs if r.get(f) in (None, '')]
    check('required fields present', not missing, '; '.join(missing[:5]))
    bad_enum = [f'{e}.{f}={r.get(f)!r}' for (e, f), allowed in ENUMS.items() for r in recs.get(e, []) if r.get(f) not in allowed]
    check('enumerated values valid', not bad_enum, '; '.join(sorted(set(bad_enum))[:5]))

    # 3. referential integrity (every *_id that holds a UUID must resolve inside this organization's output)
    dangling = []
    for r in allrecs:
        for k, v in r.items():
            if k.endswith('_id') and k != 'organization_id' and isinstance(v, str) and UUID_RE.match(v) and v not in ids:
                dangling.append(f'{r["entity"]}.{k}')
    check('referential integrity: no dangling references', not dangling, f'{len(dangling)} e.g. {collections.Counter(dangling).most_common(3)}')

    # 4. reconciliation (source vs output)
    rec = []
    def recon(name, src_val, out_val):
        ok = src_val == out_val; rec.append({'item': name, 'source': src_val, 'migrated': out_val, 'status': 'PASS' if ok else 'FAIL'}); check(f'reconcile: {name}', ok, f'{src_val} vs {out_val}')
    admin = {u['employee_id'] for u in rows(db, 'users') if u['role'] == 'admin'}
    emps = rows(db, 'employees')
    recon('employee profiles (excluding legacy admin placeholder rows)', len([e for e in emps if e['id'] not in admin]), len(recs['people.employee_profiles']))
    recon('login identities', len(rows(db, 'users')), len([r for r in recs['iam.identities'] if r['legacy']['table'] == 'users']))
    recon('monthly compensation total (minor units)', sum(e['salary_cents'] for e in emps if e['id'] not in admin), sum(r['amount_minor'] for r in recs['people.compensation_records']))
    def by_cur(items, amt, cur): c = collections.Counter(); [c.update({x[cur]: x[amt]}) for x in items]; return dict(sorted(c.items()))
    recon('agreement value by currency', by_cur(rows(db, 'client_contracts'), 'value_cents', 'currency'), by_cur(recs['commercial.agreements'], 'value_minor', 'currency'))
    sched = collections.Counter()
    for b in recs['commercial.billing_schedule_items']: sched[b['agreement_id']] += b['amount_minor']
    agv = {a['id']: a['value_minor'] for a in recs['commercial.agreements'] if a['id'] in sched}
    recon('billing schedules sum to agreement value', agv, dict(sched))
    curmap = {k['id']: k['currency'] for k in rows(db, 'client_contracts')}
    recon('payments by currency', by_cur([{'c': curmap[p['contract_id']], 'a': p['amount_cents']} for p in rows(db, 'payments')], 'a', 'c'), by_cur(recs['finance.payments'], 'amount_minor', 'currency'))
    recon('invoices by currency', by_cur([{'c': curmap[i['contract_id']], 'a': i['amount_cents']} for i in rows(db, 'invoices')], 'a', 'c'), by_cur(recs['finance.invoices'], 'total_minor', 'currency'))
    lines = collections.defaultdict(Decimal)
    for l in recs['commercial.proposal_lines']: lines[l['proposal_id']] += Decimal(str(l['quantity'])) * l['unit_price_minor']
    mism = [p['id'] for p in recs['commercial.proposals'] if int((lines[p['id']] * (1 - Decimal(p['discount_bp']) / 10000)).quantize(Decimal(1), ROUND_HALF_UP)) != p['legacy_total_minor']]
    recon('proposal totals recomputed from lines = legacy totals (count of mismatches)', 0, len(mism))
    recon('time logged (minutes)', int(round(sum(t['hours'] for t in rows(db, 'time_records')) * 60)), sum(t['minutes'] for t in recs['resourcing.time_entries']))
    recon('project budgets total', sum(p['budget_cents'] for p in rows(db, 'projects')), sum(p['budget_minor'] for p in recs['delivery.projects']))
    recon('client media spend total (kept out of revenue)', sum(c['advertising_spend_cents'] for c in rows(db, 'campaigns')), sum(c['media_spend_minor'] for c in recs['results.campaigns']))
    task_src = collections.Counter(TASK_STATUS.get(t['status'], '?') for t in rows(db, 'tasks')); task_out = collections.Counter(t['status'] for t in recs['delivery.tasks'])
    recon('task status distribution (mapped)', dict(sorted(task_src.items())), dict(sorted(task_out.items())))
    bal_src = {(b['employee_id'], b['year']): round(b['entitlement'] - b['used'], 4) for b in rows(db, 'leave_balances') if b['employee_id'] not in admin}
    prof = {r['legacy']['id']: r['id'] for r in recs['people.employee_profiles']}
    bal_out = collections.Counter()
    for l in recs['people.leave_ledger_entries']: bal_out[(l['employee_profile_id'], l['year'])] += l['days']
    diff = [k for k, v in bal_src.items() if round(bal_out.get((prof[k[0]], k[1]), 0), 4) != v]
    recon('leave balances per person-year (count of mismatches)', 0, len(diff))

    # 5. sensitive-data placement
    leak = [r['entity'] for r in allrecs if r['entity'] != 'people.compensation_records' and any('salary' in k for k in r)]
    check('compensation only in compensation_records (COMP class)', not leak, str(collections.Counter(leak)))
    check('no password hashes or session tokens in output', not any(k in r for r in allrecs for k in ('password_hash', 'token_hash', 'secret_hash')))
    restricted_ok = all(json.loads(l)['classification'] == 'restricted' for t in ('payroll', 'complaints', 'candidates') for f in [out / 'archive' / f'{t}.ndjson'] if f.exists() for l in f.read_text().splitlines())
    check('restricted archives tagged (payroll, complaints, candidates)', restricted_ok)

    # 6. determinism: re-run transform and compare every output hash
    rerun = pathlib.Path(str(out) + '.rerun')
    subprocess.run([sys.executable, str(pathlib.Path(__file__).with_name('transform.py')), src, data_dir, str(rerun), man['tenant_slug'], man['migration_date']], check=True, capture_output=True)
    man2 = json.loads((rerun / 'manifest.json').read_text())
    check('deterministic: re-run produces byte-identical output files', man2['files'] == man['files'], f'{len(man["files"])} files compared')

    # report
    ok = all(r['status'] == 'PASS' for r in results)
    summary = {'source': src, 'organization_id': org, 'schema_version': man['source_schema_version'], 'passed': sum(r['status'] == 'PASS' for r in results),
               'failed': sum(r['status'] == 'FAIL' for r in results), 'entity_records': sum(len(v) for v in recs.values()), 'archived_rows': sum(archive.values()),
               'rejects': len(rejects), 'review_items': len((out / 'review.ndjson').read_text().splitlines()) if (out / 'review.ndjson').exists() else 0}
    (out / 'reconciliation.json').write_text(json.dumps({'summary': summary, 'checks': results, 'reconciliation': rec, 'table_accounting': acct}, indent=2, default=str, ensure_ascii=False))
    md = [f'# Reconciliation report — {pathlib.Path(src).name}', '', f'Organization `{org}` · source schema v{summary["schema_version"]} · '
          f'{summary["entity_records"]} entity records · {summary["archived_rows"]} archived rows · {summary["rejects"]} rejects · {summary["review_items"]} review items', '',
          f'**{summary["passed"]} checks passed, {summary["failed"]} failed.**', '', '| Check | Result | Detail |', '|---|---|---|']
    md += [f'| {r["check"]} | {r["status"]} | {str(r["detail"])[:160].replace("|", "/")} |' for r in results]
    md += ['', '## Table accounting', '', '| Legacy table | Disposition | Source rows | Migrated/archived | Rejected | Excluded |', '|---|---|---|---|---|---|']
    md += [f'| {t} | {k} | {n} | {m} | {rj} | {ex} |' for t, k, n, m, rj, ex in acct]
    (out / 'reconciliation.md').write_text('\n'.join(md) + '\n')
    print(json.dumps(summary)); [print(f'{r["status"]}  {r["check"]}' + (f'  [{str(r["detail"])[:110]}]' if r['status'] == 'FAIL' or 'reconcile' in r['check'] else '')) for r in results]
    sys.exit(0 if ok else 1)

if __name__ == '__main__':
    main(*sys.argv[1:4])
