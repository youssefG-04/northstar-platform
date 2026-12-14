"""G-REL-4: a performance run against the baseline (S1.13 part 3c; QUALITY_GATES G-REL-4; ADR-0054).

    python3 tools/perf/check.py pt1-interactive            the newest PT-1 run against the baseline
    python3 tools/perf/check.py pt1-interactive --record   the newest PT-1 run becomes the baseline

The baseline (docs/quality/performance-baseline.json) keeps, per scenario, the p95 of every request group the run
lists (`http_req_duration{...}`). A group is slower when its p95 is more than 10% above the baseline's and more than
NOISE_MS above it: on one laptop, runs differ by a few milliseconds without any change. A group new to the run is
listed and joins the baseline when the run is recorded. For PT-4 the fairness verdict is checked too: the other
organizations' p95 during Atlas's flood within 10% of theirs before it. Exits 1 when a check fails.
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNS = ROOT / ".local" / "perf"
BASELINE = ROOT / "docs" / "quality" / "performance-baseline.json"
SLOWER = 1.10  # G-REL-4: no p95 more than 10% slower
NOISE_MS = 10.0
QUIET, FLOOD = "http_req_duration{who:others,phase:quiet}", "http_req_duration{who:others,phase:flood}"


def newest(scenario: str) -> Path:
    short = scenario.split("-")[0]  # pt1-interactive writes pt1-<time>.json
    runs = sorted(RUNS.glob(f"{short}-*.json"), key=lambda p: p.stat().st_mtime)
    if not runs:
        sys.exit(f"no {short} run in {RUNS}: run `make perf PT={scenario}` first")
    return runs[-1]


def p95s(run: Path) -> dict[str, float]:
    metrics = json.loads(run.read_text())["metrics"]
    return {
        key: round(float(m["values"]["p(95)"]), 1)
        for key, m in sorted(metrics.items())
        if key.startswith("http_req_duration{") and "expected_response" not in key and "p(95)" in m["values"]
    }


def fairness(now: dict[str, float]) -> list[str]:
    if QUIET not in now or FLOOD not in now:
        return []
    ratio = now[FLOOD] / now[QUIET]
    verdict = "PASS" if ratio <= SLOWER else "FAIL"
    return [f"{verdict} fairness: the others' p95 {now[QUIET]:.0f} ms before the flood, {now[FLOOD]:.0f} ms during it"
            f" ({(ratio - 1) * 100:+.1f}%, at most +10%)"]  # fmt: skip


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("scenario", help="the scenario's file name without .js, e.g. pt1-interactive")
    parser.add_argument("--record", action="store_true", help="make the newest run the scenario's baseline")
    args = parser.parse_args()
    short = args.scenario.split("-")[0]
    run = newest(args.scenario)
    now = p95s(run)
    baseline = json.loads(BASELINE.read_text()) if BASELINE.exists() else {}
    if args.record:
        baseline[short] = {"run": run.name, "p95_ms": now}
        BASELINE.write_text(json.dumps(baseline, indent=2, sort_keys=True) + "\n")
        print(f"recorded {short} from {run.name}: {len(now)} groups")
        return 0
    lines = fairness(now)
    before = baseline.get(short, {}).get("p95_ms", {})
    if not before:
        lines.append(f"no baseline for {short}: record one with --record")
    for key, value in now.items():
        old = before.get(key)
        if old is None:
            if before:
                lines.append(f"new  {key} p95 {value:.0f} ms")
            continue
        slower = value > old * SLOWER and value - old > NOISE_MS
        lines.append(f"{'FAIL' if slower else 'ok  '} {key} p95 {value:.0f} ms (baseline {old:.0f} ms)")
    print(f"{short}: {run.name} against {BASELINE.name}")
    print("\n".join(lines))
    return 1 if any(line.startswith("FAIL") for line in lines) else 0


if __name__ == "__main__":
    sys.exit(main())
