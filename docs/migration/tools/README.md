# Legacy migration toolkit

These are stdlib-only Python 3.11+ scripts. They **never import or execute legacy application code** and open sources **read-only**. Always run them on a copy.

```bash
# 0. Copy the source safely (online backup from a read-only connection) and record the original's hash
shasum -a 256 data/hr.sqlite3 > originals.sha256
python3 -c "import sqlite3; s=sqlite3.connect('file:data/hr.sqlite3?mode=ro',uri=True); d=sqlite3.connect('copy.sqlite3'); s.backup(d)"

# 1. Profile
python3 profile_legacy.py copy.sqlite3 <legacy data dir> profile.json

# 2. Transform into the interchange format (tenant slug and migration date make IDs deterministic)
python3 transform.py copy.sqlite3 <legacy data dir> out/ <tenant-slug> 2026-11-30

# 3. Validate and reconcile (exit code 1 on any FAIL; re-runs the transform to prove determinism)
python3 validate.py copy.sqlite3 <legacy data dir> out/
# → out/reconciliation.md, out/reconciliation.json, out/review.ndjson (sign-off queue), out/rejects.ndjson
```

| File | Role |
| --- | --- |
| `common.py` | Disposition of every legacy table; role and status maps; deterministic UUIDv7; parsing and normalization |
| `profile_legacy.py` | Inventory, duplicates, invalid data, soft references, files on disk, users and permissions, sensitive data, history ranges |
| `transform.py` | Legacy → target entities + restricted or internal archives + `external_ids` + rejects + review |
| `validate.py` | 25 checks: row accounting, IDs, tenant, required fields, enumerations, referential integrity, money, hours and leave reconciliation, sensitive-data placement, determinism, source unchanged |

When the new repository exists (ADR-0022), this toolkit moves there. Its interchange output becomes the input of the R1 importer (FR-MIG-01).
