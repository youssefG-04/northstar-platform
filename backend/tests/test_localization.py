"""S1.13 part 5b: the API's and the e-mails' Arabic (ACCEPTANCE_CRITERIA §3, Localization; DoD-3). The apps'
catalogues are checked by their own tests (frontend/packages/i18n, the portal)."""

import re
from pathlib import Path

import pytest

from kernel.problems import TITLES

BACKEND = Path(__file__).resolve().parent.parent
ARABIC = re.compile(r"[؀-ۿ]")
LATIN_MARK_AFTER_ARABIC = re.compile(r"[؀-ۿ]\s*[,;?]")
VARIABLE = re.compile(r"\{\{\s*([\w.]+)|\{%\s*(?:if|for \w+ in|with \w+=)\s*([\w.]+)")


def templates() -> dict[str, dict[str, Path]]:
    found: dict[str, dict[str, Path]] = {}
    for path in BACKEND.glob("contexts/*/templates/email/*"):
        match = re.fullmatch(r"(.+)\.(en|ar)\.(.+)", path.name)
        if match:
            found.setdefault(f"{match[1]}.{match[3]}", {})[match[2]] = path
    return found


def test_every_problem_has_an_arabic_title_in_arabic() -> None:
    assert len(TITLES) > 20
    not_arabic = [code for code, (_, _, ar) in TITLES.items() if not ARABIC.search(ar)]
    latin_marks = [code for code, (_, _, ar) in TITLES.items() if LATIN_MARK_AFTER_ARABIC.search(ar)]
    assert (not_arabic, latin_marks) == ([], [])


def test_every_e_mail_comes_in_english_and_arabic() -> None:
    found = templates()
    assert len(found) > 100
    assert [name for name, pair in found.items() if set(pair) != {"en", "ar"}] == []


@pytest.mark.parametrize("name", sorted(templates()))
def test_an_arabic_e_mail_says_what_the_english_one_does(name: str) -> None:
    pair = templates()[name]
    en, ar = (pair[lang].read_text() for lang in ("en", "ar"))
    used = [{re.sub(r"_(en|ar)$", "", a or b) for a, b in VARIABLE.findall(text)} for text in (en, ar)]
    assert used[0] == used[1], "the two use different values"
    # an Arabic e-mail is in Arabic, or made only of values given in Arabic (`<value>_ar`)
    assert ARABIC.search(ar) or re.search(r"\{\{\s*\w+_ar\s*\}\}", ar), "the Arabic e-mail has no Arabic"
    assert not LATIN_MARK_AFTER_ARABIC.search(ar), "a Latin comma, semicolon or question mark after Arabic"
