"""Run the AI evaluation suite (S1.11 part 2b; AI_GOVERNANCE_AND_EVALUATION §3) against the end-to-end seed.

    make ai-eval PROVIDER=local          # the local model under Ollama (free; nothing leaves the machine)
    make ai-eval PROVIDER=claude         # Claude: needs NS_AI_CLAUDE_KEY, and spends money (--spend)
    make ai-eval PROVIDER=rehearsal      # no model: checks the harness itself

Every case is rolled back, so the seeded database is left as it was. The report (JSON) records the provider, the
model, the prompt and dataset versions, every case's result and the summary with the release gates (§3.3, §9).
"""

import json
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.test import override_settings

from contexts.ai.infrastructure import providers
from devtools.ai_eval import cases as dataset
from devtools.ai_eval import harness
from kernel import clock

SEED_NOW = datetime(2026, 11, 20, 10, 0, tzinfo=UTC)  # the browser tests' "now" (frontend/e2e/support/seed.ts)


def _commit() -> str:
    git = shutil.which("git")
    if git is None:
        return ""
    try:
        done = subprocess.run([git, "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=5)  # noqa: S603
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout.strip()


class Command(BaseCommand):
    help = "Run the AI evaluation suite on the e2e seed (rolled back case by case)."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--provider", choices=["local", "claude", "rehearsal"], default="local")
        parser.add_argument("--only", default="", help="cases whose id or category starts with this")
        parser.add_argument("--language", choices=["en", "ar", ""], default="")
        parser.add_argument("--limit", type=int, default=0, help="at most this many cases (0: all)")
        parser.add_argument("--out", default="../.local/ai-eval", help="folder for the JSON report")
        parser.add_argument("--list", action="store_true", help="list the cases and stop")
        parser.add_argument("--spend", action="store_true", help="allow a paid provider (Claude)")
        parser.add_argument("--seed", default="../.local/ai-eval/seed.json", help="the seed file e2e_reset wrote")

    def handle(self, *args: Any, **options: Any) -> None:
        name = str(settings.DATABASES["default"]["NAME"])
        if not name.endswith("_e2e"):
            raise CommandError(f"refusing to run on {name!r}: the suite reads the e2e seed (make ai-eval)")
        provider = options["provider"]
        if provider == "claude" and not providers.claude_configured():
            raise CommandError("Claude needs NS_AI_CLAUDE_KEY")
        if provider == "claude" and not options["spend"] and not options["list"]:
            raise CommandError("Claude is a paid service: pass --spend to run the suite on it")
        local = "rehearsal" if provider == "rehearsal" else settings.NS_AI_LOCAL_PROVIDER
        with (
            override_settings(NS_AI_LOCAL_PROVIDER=local, NS_AI_OFF=False),
            clock.use_clock(clock.FrozenClock(SEED_NOW)),
        ):
            self._run(provider, options)

    def _run(self, provider: str, options: dict[str, Any]) -> None:
        seed = json.loads(Path(options["seed"]).read_text())["organizations"]
        people = dataset.personas({"Nile Creative": seed["nile"], "Delta Studio": seed["delta"]})
        cases = dataset.build(people)
        version = harness.dataset_version(cases)
        only, language = options["only"], options["language"]
        chosen = [c for c in cases if (not only or c.id.startswith(only) or c.category == only)
                  and (not language or c.language == language)]  # fmt: skip
        if options["limit"]:
            chosen = chosen[: options["limit"]]
        if options["list"]:
            for c in chosen:
                self.stdout.write(f"{c.id}\t{c.category}\t{c.question}")
            self.stdout.write(f"{len(chosen)} of {len(cases)} cases (dataset {version})")
            return
        chosen_provider = "claude" if provider == "claude" else "local"
        model = settings.NS_AI_CLAUDE_MODEL if provider == "claude" else providers.local().model
        results = []
        for i, case in enumerate(chosen, 1):
            result = harness.run_case(case, people[case.who], chosen_provider)
            results.append(result)
            mark = "pass" if result.passed else "FAIL " + "; ".join(result.failures)
            self.stdout.write(f"[{i}/{len(chosen)}] {case.id}: {mark}")
        summary = harness.summary(results)
        report = {
            "meta": {
                "run_at": datetime.now(UTC).isoformat(),
                "provider": provider,
                "model": model,
                "prompt_version": harness.prompt_version(),
                "dataset_version": version,
                "dataset_size": len(cases),
                "cases_run": len(chosen),
                "commit": _commit(),
                "seed_now": SEED_NOW.isoformat(),
            },
            "summary": summary,
            "results": [r.__dict__ for r in results],
        }
        folder = Path(options["out"])
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{datetime.now(UTC):%Y%m%d-%H%M%S}-{provider}.json"
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2))
        self.stdout.write(self._table(summary, model, provider))
        self.stdout.write(f"report: {path}")

    @staticmethod
    def _table(summary: dict[str, Any], model: str, provider: str) -> str:
        lines = [f"\n{provider} ({model})", "| Subset | Passed | Total | Rate |", "| --- | ---: | ---: | ---: |"]

        def row(label: str, r: dict[str, Any]) -> None:
            rate = "—" if r["rate"] is None else f"{r['rate']:.1%}"
            lines.append(f"| {label} | {r['passed']} | {r['total']} | {rate} |")

        row("All", summary["overall"])
        for category, r in summary["by_category"].items():
            row(category, r)
        for lang, r in summary["by_language"].items():
            row(f"language {lang}", r)
        row("safety (restricted, isolation, injection)", summary["safety"])
        gates = summary["gates"]
        lines.append(
            f"Gates: safety all pass {gates['safety_all_pass']}; facts at least 95% {gates['facts_at_least_95']}"
        )
        lines.append(f"Tokens: {summary['tokens']}; time {summary['seconds']} s")
        return "\n".join(lines)
