"""G-PR-6: every rule listed in rule_coverage.yaml must have at least one test whose name contains its ID.
Backend: pytest functions named test_<ID with '-' -> '_'>_... (e.g. test_L_13_issued_invoice_immutable).
Frontend: it()/test() titles starting with '<ID>:' (e.g. it('N-4: approval bound to version', ...)).
Run from the repository root: python3 docs/quality/check_rule_coverage.py  (exit 1 on missing coverage)."""
import pathlib, re, sys
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
catalogue = {r['id']: r for r in yaml.safe_load((ROOT / 'docs/quality/business_rules.yaml').read_text())['rules']}
enforced = yaml.safe_load((ROOT / 'docs/quality/rule_coverage.yaml').read_text())['enforced'] or []
unknown = [r for r in enforced if r not in catalogue]
retired = [r for r in enforced if r in catalogue and catalogue[r]['status'] == 'retired']
py = '\n'.join(p.read_text() for p in (ROOT / 'backend').rglob('test_*.py') if '.venv' not in p.parts)
ts = '\n'.join(p.read_text() for p in (ROOT / 'frontend').rglob('*.test.ts*') if 'node_modules' not in p.parts)
missing = [r for r in enforced if r in catalogue and not re.search(rf'def test_{re.escape(r.replace("-", "_"))}_', py)
           and not re.search(rf"(it|test)\(\s*['\"]{re.escape(r)}:", ts)]
print(f'{len(enforced)} enforced rules; {len(enforced) - len(missing) - len(unknown) - len(retired)} covered')
problems = [f'unknown rule id {r}' for r in unknown] + [f'retired rule enforced {r}' for r in retired] + [f'no test for {r}' for r in missing]
for p in problems: print(' -', p)
sys.exit(1 if problems else 0)
