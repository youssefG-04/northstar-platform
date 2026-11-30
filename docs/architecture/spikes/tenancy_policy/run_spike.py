"""Gate 4 spikes 1 & 2. Prints PASS/FAIL per check; exit code 1 if any FAIL."""
import os, sys, shutil, subprocess, statistics, time
import psycopg
HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE); sys.path.insert(0, HERE)
os.environ['DJANGO_SETTINGS_MODULE'] = 'settings'
SUPER = 'host=127.0.0.1 port=55432 user=postgres dbname=postgres'
results = []
def check(name, ok, detail=''):
    results.append((name, bool(ok))); print(('PASS ' if ok else 'FAIL ') + name + (f'  [{detail}]' if detail else ''))

# --- fresh database and roles (throwaway cluster) ---
with psycopg.connect(SUPER, autocommit=True) as c:
    c.execute('DROP DATABASE IF EXISTS spike')
    for r in ('app_user', 'app_owner'):
        c.execute(f'DROP ROLE IF EXISTS {r}')
    c.execute("CREATE ROLE app_owner LOGIN PASSWORD 'owner' BYPASSRLS")
    c.execute("CREATE ROLE app_user LOGIN PASSWORD 'app' NOBYPASSRLS")
    c.execute('CREATE DATABASE spike OWNER app_owner')
with psycopg.connect(SUPER.replace('dbname=postgres', 'dbname=spike'), autocommit=True) as c:
    c.execute('ALTER SCHEMA public OWNER TO app_owner')

for f in os.listdir('core/migrations'):
    if f.startswith('0'): os.remove(os.path.join('core/migrations', f))
py = sys.executable
subprocess.run([py, '-c', "import django;django.setup();from django.core.management import call_command;call_command('makemigrations','core',verbosity=0)"], check=True)
shutil.copy('rls_migration.py', 'core/migrations/0002_rls.py')
subprocess.run([py, '-c', "import django;django.setup();from django.core.management import call_command;call_command('migrate',database='owner',verbosity=0)"], check=True)

import django; django.setup()
from django.db import connections, transaction, IntegrityError, DatabaseError
from django.test import Client
from django.test.utils import CaptureQueriesContext
from core.models import Organization, Membership, Project, Task, NaiveTask
from tenancy import tenant_context

# --- seed as owner (BYPASSRLS) ---
N = 5000
orgs, members, projects = {}, {}, {}
for key in ('A', 'B'):
    o = Organization.objects.using('owner').create(name='Org ' + key); orgs[key] = o
    ms = [Membership(organization=o, name=f'{key}-{n}', role=r, team=t) for n, (r, t) in
          enumerate([('owner', 'x'), ('manager', 'creative'), ('member', 'creative'), ('member', 'media')])]
    Membership.objects.using('owner').bulk_create(ms); members[key] = list(Membership.objects.using('owner').filter(organization=o).order_by('id'))
    p = Project.objects.using('owner').create(organization=o, name=f'Project {key}'); projects[key] = p
    Task.objects.using('owner').bulk_create([Task(organization=o, project=p, assignee=members[key][1 + i % 3], title=f'{key} task {i}') for i in range(N)])
A, B = orgs['A'].id, orgs['B'].id
with connections['owner'].cursor() as c: c.execute('ANALYZE')  # imports/bulk loads must refresh planner statistics
print(f'seeded 2 tenants x {N} tasks (ANALYZE run after bulk load)')

# --- Spike 1: tenant isolation in the database ---
check('S1.1 fail-closed: no tenant context -> 0 rows visible to app role', Task.objects.count() == 0)
try:
    with transaction.atomic(): Task.objects.create(organization_id=A, project_id=projects['A'].id, assignee_id=members['A'][1].id, title='x')
    check('S1.2 fail-closed: insert without tenant context rejected', False)
except DatabaseError as e:
    check('S1.2 fail-closed: insert without tenant context rejected', True, type(e).__name__)
with tenant_context(A):
    a_count = Task.objects.count(); b_leak = Task.objects.filter(organization_id=B).count()
with tenant_context(B):
    b_count = Task.objects.count()
check('S1.3 isolation: tenant A sees only A rows', a_count == N and b_leak == 0, f'A={a_count}, B-visible-in-A={b_leak}')
check('S1.4 isolation: tenant B sees only B rows', b_count == N)
with connections['default'].cursor() as c:
    c.execute("SELECT current_setting('app.org_id', true)"); after = c.fetchone()[0]
check('S1.5 SET LOCAL ends with the transaction on a reused connection (no carry-over)', Task.objects.count() == 0, f'setting after commit={after!r}')
check('S1.6 gotcha confirmed: reset GUC is empty string, so policy needs NULLIF(...)', after == '', f'value={after!r}')
try:
    with tenant_context(A): Task.objects.create(organization_id=B, project_id=projects['B'].id, assignee_id=members['B'][1].id, title='smuggle')
    check('S1.7 WITH CHECK blocks writing a row for another tenant', False)
except DatabaseError as e:
    check('S1.7 WITH CHECK blocks writing a row for another tenant', True, type(e).__name__)
try:
    with tenant_context(A): Task.objects.create(organization_id=A, project_id=projects['B'].id, assignee_id=members['A'][1].id, title='cross-ref')
    check('S1.8 composite FK blocks referencing another tenant\'s project', False)
except IntegrityError as e:
    check('S1.8 composite FK blocks referencing another tenant\'s project', True, 'IntegrityError')
naive_ok = False
try:
    with tenant_context(A):
        NaiveTask.objects.create(organization_id=A, project_id=projects['B'].id, title='cross-ref via single-column FK'); naive_ok = True
except DatabaseError:
    pass
check('S1.9 RISK DEMONSTRATED: single-column FK accepts a cross-tenant reference despite RLS (FK checks bypass RLS)', naive_ok,
      'composite FKs are therefore mandatory')
# Session-level SET leaks across pooled requests; SET LOCAL does not.
with psycopg.connect('host=127.0.0.1 port=55432 user=app_user password=app dbname=spike') as raw:
    raw.execute(f"SET app.org_id = '{A}'"); raw.commit()                       # request 1 (wrong: session-level)
    leaked = raw.execute('SELECT count(*) FROM core_task').fetchone()[0]; raw.commit()  # request 2 on same pooled conn
    raw.execute('RESET app.org_id'); raw.commit()
    raw.execute(f"SELECT set_config('app.org_id', '{A}', true)"); raw.commit()   # request 1 (right: transaction-local)
    clean = raw.execute('SELECT count(*) FROM core_task').fetchone()[0]; raw.commit()
check('S1.10 transaction-pooling simulation: session SET leaks to next transaction; SET LOCAL does not', leaked == N and clean == 0, f'session SET leaked {leaked} rows; SET LOCAL leaked {clean}')
with psycopg.connect('host=127.0.0.1 port=55432 user=app_user password=app dbname=spike') as raw:
    raw.execute(f"SELECT set_config('app.org_id', '{A}', true)")
    plan = '\n'.join(r[0] for r in raw.execute('EXPLAIN SELECT * FROM core_task ORDER BY id DESC LIMIT 51').fetchall())
check('S1.11 planner uses the (organization_id, id DESC) index under the RLS predicate', 'task_org_id_desc' in plan, plan.splitlines()[1].strip() if len(plan.splitlines()) > 1 else plan)

# --- Spike 2: policy scope_filter + Ninja cursor pagination + N+1 budget ---
client = Client()
def get(member, org, **params):
    return client.get('/api/tasks', params, HTTP_X_ORG=str(org), HTTP_X_MEMBER=str(member.id))
owner_a, mgr_a, mem_a = members['A'][0], members['A'][1], members['A'][2]
seen, cursor, pages = set(), None, 0
while True:
    r = get(owner_a, A, limit=200, **({'cursor': cursor} if cursor else {})); body = r.json(); pages += 1
    seen.update(t['id'] for t in body['items']); cursor = body['next_cursor']
    if not cursor: break
check('S2.1 owner pages through all own-tenant tasks via cursor; no duplicates or gaps', len(seen) == N and r.status_code == 200, f'{len(seen)} ids over {pages} pages')
creative = {m.id for m in members['A'] if m.team == 'creative'}
with tenant_context(A):
    exp_mgr = Task.objects.filter(assignee_id__in=creative).count(); exp_mem = Task.objects.filter(assignee_id=mem_a.id).count()
def walk(member):
    ids, cur = set(), None
    while True:
        b = get(member, A, limit=200, **({'cursor': cur} if cur else {})).json(); ids.update(t['id'] for t in b['items']); cur = b['next_cursor']
        if not cur: return ids
check('S2.2 manager scope = own team only (filtered in SQL)', len(walk(mgr_a)) == exp_mgr, f'{exp_mgr} rows')
check('S2.3 member scope = own assignments only', len(walk(mem_a)) == exp_mem, f'{exp_mem} rows')
check('S2.4 cross-tenant header (member of A presenting org B) -> 403', get(owner_a, B).status_code == 403)
counts = {}
for limit in (10, 50, 200):
    with CaptureQueriesContext(connections['default']) as q:
        get(owner_a, A, limit=limit)
    counts[limit] = len(q.captured_queries)
check('S2.5 N+1 budget: query count constant across page sizes', len(set(counts.values())) == 1, f'queries per request by page size {counts}')
lat = []
for _ in range(30):
    t0 = time.perf_counter(); get(mgr_a, A, limit=50); lat.append((time.perf_counter() - t0) * 1000)
lat.sort()
check('S2.6 latency: manager first page (50 rows) p95 < 50 ms on local Postgres', lat[int(len(lat) * .95) - 1] < 50, f'median {statistics.median(lat):.1f} ms, p95 {lat[int(len(lat)*.95)-1]:.1f} ms')
from urls import api
schema = api.get_openapi_schema()
check('S2.7 OpenAPI contract generated with typed TaskPage schema', '/api/tasks' in schema['paths'] and 'TaskPage' in schema['components']['schemas'])

failed = [n for n, ok in results if not ok]
print(f'\n{len(results) - len(failed)}/{len(results)} checks passed')
sys.exit(1 if failed else 0)
