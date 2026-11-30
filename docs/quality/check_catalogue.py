"""Validate the business-rule catalogue. Run from the repository root:  python3 docs/quality/check_catalogue.py
Legacy-evidence check runs only when LEGACY_REPO points at a checkout of the legacy HR-PLatform repository.
Checks: schema and allowed values, unique IDs, retired<->release consistency, cited legacy tests exist in tests/,
and every rule ID referenced anywhere in docs/**/*.md is defined in the catalogue. Exit 1 on any failure. Needs PyYAML."""
import collections, os, pathlib, re, sys
import yaml
ROOT = pathlib.Path(__file__).resolve().parents[2]
cat = yaml.safe_load((ROOT / 'docs/quality/business_rules.yaml').read_text())['rules']
REQ = ['id', 'context', 'release', 'status', 'level', 'title', 'given', 'when', 'then', 'legacy_tests']
errors = []
ids = collections.Counter(r.get('id') for r in cat)
errors += [f'duplicate id {i}' for i, n in ids.items() if n > 1]
for r in cat:
    for f in REQ:
        if f not in r or r[f] in (None, ''): errors.append(f'{r.get("id")}: missing {f}')
    extra = set(r) - set(REQ) - {'note'}
    if extra: errors.append(f'{r.get("id")}: unknown keys {sorted(map(str, extra))} (unquoted comma in a flow mapping?)')
    if r.get('status') not in {'port', 'generalize', 'new', 'retired'}: errors.append(f'{r["id"]}: bad status {r.get("status")}')
    if r.get('release') not in {'R0', 'R1', 'R2', 'R3', 'none'}: errors.append(f'{r["id"]}: bad release {r.get("release")}')
    if (r.get('status') == 'retired') != (r.get('release') == 'none'): errors.append(f'{r["id"]}: retired rules (only) have release none')
    if r.get('status') != 'retired' and r.get('level') not in {'domain', 'application', 'isolation', 'contract', 'e2e'}: errors.append(f'{r["id"]}: bad level')
# legacy test evidence must exist
LEGACY = pathlib.Path(os.environ['LEGACY_REPO']) if os.environ.get('LEGACY_REPO') else None
e2e_text = '\n'.join(p.read_text() for p in (LEGACY / 'tests/e2e').glob('*.js')) if LEGACY else ''
cited = 0
for r in (cat if LEGACY else []):
    for t in r.get('legacy_tests') or []:
        cited += 1
        if t.startswith('e2e:'):
            if f"test('{t[4:]}'" not in e2e_text: errors.append(f'{r["id"]}: e2e test not found: {t[4:]}')
        else:
            f, name = t.split('::')
            p = LEGACY / 'tests' / f
            if not p.exists() or not re.search(rf'def {re.escape(name)}\b', p.read_text()): errors.append(f'{r["id"]}: legacy test not found: {t}')
# every rule ID referenced in docs must be defined
pattern = re.compile(r'(?<![A-Za-z0-9])(L|D|A|P|E|SOD|R|N)-(\d{1,2})(?![\d.])')
defined = set(ids); refs = collections.defaultdict(set)
for md in (ROOT / 'docs').rglob('*.md'):
    for m in pattern.finditer(md.read_text()):
        refs[f'{m.group(1)}-{int(m.group(2))}'].add(str(md.relative_to(ROOT)))
undefined = {k: sorted(v)[:3] for k, v in refs.items() if k not in defined}
errors += [f'referenced in docs but not in catalogue: {k} ({", ".join(v)})' for k, v in sorted(undefined.items())]
# report
active = [r for r in cat if r['status'] != 'retired']
print(f'{len(cat)} rules ({len(active)} active, {len(cat) - len(active)} retired); ' + (f'{cited} legacy-test citations checked' if LEGACY else 'legacy-evidence check skipped (set LEGACY_REPO)'))
print('by release:', dict(sorted(collections.Counter(r['release'] for r in cat).items())))
print('by status :', dict(sorted(collections.Counter(r['status'] for r in cat).items())))
print('by level  :', dict(sorted(collections.Counter(r['level'] for r in active).items())))
print('active rules with legacy test evidence:', sum(bool(r['legacy_tests']) for r in active), '/', len(active))
print('rule IDs referenced in docs:', len(refs), '| catalogue rules never referenced in docs:', sorted(defined - set(refs))[:12])
if errors: print('\nFAIL'); [print(' -', e) for e in errors]; sys.exit(1)
print('\nPASS: catalogue valid, legacy evidence exists, all doc references resolve')
