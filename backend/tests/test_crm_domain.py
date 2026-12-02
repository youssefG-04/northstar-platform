"""CRM domain rules without a database: normalization (ADR-0016), validation and CSV conventions (N-22)."""

import pytest

from contexts.crm.domain.csv_format import escape_cell, read_sheet, write_sheet
from contexts.crm.domain.normalize import (
    company_name_key,
    normalize_email,
    normalize_phone,
    normalize_tax_id,
    normalize_website,
    search_key,
)
from contexts.crm.domain.records import clean_company, clean_contact


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("Nile Foods", "NILE  foods"),
        ("Nile Foods LLC", "nile foods"),
        ("Nile Foods S.A.E.", "Nile Foods"),
        ("شركة النيل للأغذية", "النيل للاغذيه"),  # "company" prefix, hamza on alef, taa marbuta
        ("النيل للأغذية ش.م.م", "النيل للأغذية"),
        ("مُؤَسَّسَة الهرم", "مؤسسة الهرم"),  # diacritics
        ("Ｎｉｌｅ", "nile"),  # full-width letters
    ],
)
def test_company_names_that_mean_the_same_company_share_a_key(a: str, b: str) -> None:
    assert company_name_key(a) == company_name_key(b)


def test_a_name_made_only_of_legal_words_keeps_its_words() -> None:
    assert company_name_key("Company LLC") == "company llc"
    assert company_name_key("The Company") == "the"


def test_search_folds_arabic_and_digits_like_stored_text() -> None:
    assert search_key("إدارة ٢٠٢٦") == search_key("اداره 2026") == "اداره 2026"


@pytest.mark.parametrize(
    ("raw", "key"),
    [
        ("+20 100 123 4567", "+201001234567"),
        ("0020-100-123-4567", "+201001234567"),
        ("٠١٠٠ ١٢٣ ٤٥٦٧", "01001234567"),  # Arabic-Indic digits
        ("(010) 0123-4567", "01001234567"),
    ],
)
def test_phone_numbers_normalize_to_digits(raw: str, key: str) -> None:
    assert normalize_phone(raw) == key


@pytest.mark.parametrize("raw", ["12", "1" * 16, "call me"])
def test_implausible_phone_numbers_are_rejected(raw: str) -> None:
    with pytest.raises(ValueError, match="invalid_phone"):
        normalize_phone(raw)


@pytest.mark.parametrize(
    ("raw", "url", "domain"),
    [
        ("nilefoods.com", "https://nilefoods.com", "nilefoods.com"),
        ("https://www.NileFoods.com/about", "https://www.NileFoods.com/about", "nilefoods.com"),
        ("http://nile.example.eg", "http://nile.example.eg", "nile.example.eg"),
    ],
)
def test_websites_are_http_links_with_a_domain_key(raw: str, url: str, domain: str) -> None:
    assert normalize_website(raw) == (url, domain)


@pytest.mark.parametrize(
    "raw", ["javascript:alert(1)", "data:text/html,x", "ftp://files.example", "localhost", "https://user:pw@x.example"]
)
def test_websites_that_could_run_script_or_carry_credentials_are_rejected(raw: str) -> None:
    with pytest.raises(ValueError, match="invalid_url"):
        normalize_website(raw)


def test_tax_ids_ignore_separators_and_digit_system() -> None:
    assert normalize_tax_id("123-456-789") == normalize_tax_id("١٢٣ ٤٥٦ ٧٨٩") == "123456789"


def test_emails_are_lower_cased_and_checked() -> None:
    assert normalize_email("  Salma@Nile.EXAMPLE ") == "salma@nile.example"
    with pytest.raises(ValueError, match="invalid_email"):
        normalize_email("salma@")


def test_a_company_needs_a_name_in_either_language() -> None:
    data, errors = clean_company({"name_ar": "النيل"})
    assert data is not None
    assert errors == []
    _, errors = clean_company({"industry": "Food"})
    assert [(e.field, e.code) for e in errors] == [("name_en", "name_required")]


def test_company_validation_reports_every_field() -> None:
    _, errors = clean_company(
        {"name_en": "x" * 201, "lifecycle": "lost", "email": "nope", "website": "javascript:1", "phone": "1"}
    )
    assert {(e.field, e.code) for e in errors} == {
        ("name_en", "too_long"),
        ("lifecycle", "invalid_choice"),
        ("email", "invalid_email"),
        ("website", "invalid_url"),
        ("phone", "invalid_phone"),
    }


def test_a_preferred_channel_needs_its_value() -> None:
    _, errors = clean_contact({"name": "Omar", "preferred_channel": "whatsapp"})
    assert [(e.field, e.code) for e in errors] == [("phone", "channel_missing")]


# CSV ---------------------------------------------------------------------------------------------------------------


def test_cells_a_spreadsheet_would_run_are_neutralized_on_export() -> None:
    for formula in ('=HYPERLINK("http://x")', "+1+1", "-2", "@SUM(A1)", "\tx"):
        assert escape_cell(formula).startswith("'")
    assert escape_cell("Nile Foods") == "Nile Foods"


def test_an_exported_sheet_reads_back_identically_in_both_languages() -> None:
    record = {
        "name_en": "Nile Foods",
        "name_ar": "النيل للأغذية",
        "lifecycle": "client",
        "phone": "+20 100 123 4567",
        "notes": "=cmd|' /C calc'!A0 and \"quoted\", text; with separators",
        "owner_email": "owner@nile.example",
    }
    for language in ("en", "ar"):
        text = write_sheet("companies", [record], language)
        assert text.startswith("﻿")
        sheet = read_sheet("companies", text)
        assert sheet.errors == []
        assert sheet.rows == [(2, {k: record.get(k, "") for k in sheet.rows[0][1]})]


def test_arabic_headers_and_labels_are_understood() -> None:
    sheet = read_sheet("companies", "الاسم (عربي),المرحلة,عمود آخر\nالنيل,عميل سابق,x\n")
    assert sheet.errors == []
    assert sheet.ignored_columns == ["عمود آخر"]
    assert sheet.rows == [(2, {"name_ar": "النيل", "lifecycle": "former"})]


def test_semicolon_separated_files_are_read() -> None:
    sheet = read_sheet("contacts", "company;name;email\nNile;Omar;omar@nile.example\n")
    assert sheet.rows == [(2, {"company": "Nile", "name": "Omar", "email": "omar@nile.example"})]


def test_row_numbers_are_spreadsheet_rows_and_blank_lines_keep_their_number() -> None:
    sheet = read_sheet("companies", "name_en\nA\n\nB\n")
    assert [n for n, _ in sheet.rows] == [2, 4]


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("", "empty"),
        ("name_en\n", "empty"),
        ("industry\nFood\n", "missing_column"),
        ("name_en,Name (English)\nA,B\n", "duplicate_column"),
        ("name_en\n" + "x\n" * 5001, "too_many_rows"),
    ],
)
def test_file_level_problems_are_reported(text: str, code: str) -> None:
    assert code in {e.code for e in read_sheet("companies", text).errors}
