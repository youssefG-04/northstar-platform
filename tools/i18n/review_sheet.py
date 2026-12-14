"""The Arabic review sheet (ACCEPTANCE_CRITERIA §3: "Arabic content reviewed by a native reviewer"; S1.13 part 5b).

    python3 tools/i18n/review_sheet.py [out.csv]      (default .local/i18n/arabic-review.csv)

Every text people read, English beside Arabic, with where it is from and a column for the reviewer's note: the staff
app's and the portal's catalogues, the API's error titles and every e-mail's subject. Open it in a spreadsheet, sort
by `where`, and write a correction or "ok" in `review`.
"""

import ast
import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def catalogue(name: str, folder: Path) -> list[list[str]]:
    en = json.loads((folder / "en.json").read_text(encoding="utf-8"))
    ar = json.loads((folder / "ar.json").read_text(encoding="utf-8"))
    return [[name, key, en[key], ar.get(key, ""), ""] for key in sorted(en)]


def problems() -> list[list[str]]:
    tree = ast.parse((ROOT / "backend/kernel/problems.py").read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.AnnAssign) and getattr(node.target, "id", "") == "TITLES":
            titles = ast.literal_eval(node.value)  # type: ignore[arg-type]
            return [["API error", code, en, ar, ""] for code, (_, en, ar) in sorted(titles.items())]
    return []


def _text(path: Path) -> str:
    return re.sub(r"\s+", " ", path.read_text(encoding="utf-8")).strip() if path.exists() else ""


def subjects() -> list[list[str]]:
    rows = []
    for en in sorted(ROOT.glob("backend/contexts/*/templates/email/*.en.subject.txt")):
        ar = en.with_name(en.name.replace(".en.", ".ar."))
        rows.append(["e-mail subject", en.name.split(".")[0], _text(en), _text(ar), ""])
    return rows


def main() -> None:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / ".local/i18n/arabic-review.csv"
    rows = [
        *catalogue("staff app", ROOT / "frontend/packages/i18n/messages"),
        *catalogue("client portal", ROOT / "frontend/apps/portal/src/messages"),
        *problems(),
        *subjects(),
    ]
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8-sig", newline="") as f:  # with a BOM, so spreadsheets read the Arabic
        writer = csv.writer(f)
        writer.writerow(["where", "key", "English", "Arabic", "review"])
        writer.writerows(rows)
    print(f"{len(rows)} texts in {out}")


if __name__ == "__main__":
    main()
