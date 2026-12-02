"""CSV conventions for company and contact import and export (rule N-22; THREAT_MODEL: CSV injection).

- Files are UTF-8 (a byte-order mark is written on export, so Excel shows Arabic correctly, and accepted on import).
- Headers may be the column keys or their English or Arabic labels, so an exported file imports unchanged.
- Row numbers are spreadsheet row numbers: the header is row 1, the first record row 2.
- On export, a cell that a spreadsheet would run as a formula is prefixed with an apostrophe (OWASP); the import
  removes that prefix again, so "+20 100..." survives a round trip.
"""

import csv
import io
from dataclasses import dataclass, field

from .normalize import search_key

MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 5000
FORMULA_TRIGGERS = ("=", "+", "-", "@", "\t", "\r")


@dataclass(frozen=True)
class Column:
    key: str
    en: str
    ar: str


COMPANY_COLUMNS = (
    Column("name_en", "Name (English)", "الاسم (إنجليزي)"),
    Column("name_ar", "Name (Arabic)", "الاسم (عربي)"),
    Column("lifecycle", "Lifecycle", "المرحلة"),
    Column("industry", "Industry", "القطاع"),
    Column("website", "Website", "الموقع الإلكتروني"),
    Column("email", "Email", "البريد الإلكتروني"),
    Column("phone", "Phone", "الهاتف"),
    Column("tax_id", "Tax ID", "الرقم الضريبي"),
    Column("owner_email", "Owner email", "بريد المسؤول"),
    Column("account_manager_email", "Account manager email", "بريد مدير الحساب"),
    Column("notes", "Notes", "ملاحظات"),
)
CONTACT_COLUMNS = (
    Column("company", "Company", "الشركة"),
    Column("name", "Name", "الاسم"),
    Column("job_title", "Job title", "المسمى الوظيفي"),
    Column("email", "Email", "البريد الإلكتروني"),
    Column("phone", "Phone", "الهاتف"),
    Column("preferred_channel", "Preferred channel", "قناة التواصل المفضلة"),
    Column("notes", "Notes", "ملاحظات"),
)
LEAD_COLUMNS = (
    Column("name", "Lead", "العميل المحتمل"),
    Column("company_name", "Company", "الشركة"),
    Column("contact_name", "Contact", "جهة الاتصال"),
    Column("email", "Email", "البريد الإلكتروني"),
    Column("phone", "Phone", "الهاتف"),
    Column("industry", "Industry", "القطاع"),
    Column("source", "Source", "المصدر"),
    Column("priority", "Priority", "الأولوية"),
    Column("status", "Status", "الحالة"),
    Column("value", "Expected value", "القيمة المتوقعة"),
    Column("currency", "Currency", "العملة"),
    Column("next_followup", "Next follow-up", "المتابعة التالية"),
    Column("owner_email", "Owner email", "بريد المسؤول"),
    Column("notes", "Notes", "ملاحظات"),
)
OPPORTUNITY_COLUMNS = (
    Column("name", "Opportunity", "الفرصة"),
    Column("company", "Client", "العميل"),
    Column("pipeline", "Pipeline", "مسار المبيعات"),
    Column("stage", "Stage", "المرحلة"),
    Column("outcome", "Outcome", "النتيجة"),
    Column("probability", "Probability (%)", "الاحتمال (%)"),
    Column("value", "Value", "القيمة"),
    Column("currency", "Currency", "العملة"),
    Column("expected_close", "Expected close", "الإغلاق المتوقع"),
    Column("actual_close", "Closed on", "تاريخ الإغلاق"),
    Column("lost_reason", "Lost reason", "سبب الخسارة"),
    Column("owner_email", "Owner email", "بريد المسؤول"),
)
REQUIRED_ANY = {
    "companies": ({"name_en", "name_ar"},),
    "contacts": ({"company"}, {"name"}),
    "leads": ({"name"},),
}

# Display values on export, accepted back on import (with the codes themselves).
VALUE_LABELS: dict[str, dict[str, tuple[str, str]]] = {
    "lifecycle": {
        "prospect": ("Prospect", "عميل محتمل"),
        "client": ("Client", "عميل"),
        "former": ("Former client", "عميل سابق"),
    },
    "priority": {
        "low": ("Low", "منخفضة"),
        "medium": ("Medium", "متوسطة"),
        "high": ("High", "عالية"),
    },
    "status": {
        "new": ("New", "جديد"),
        "contacted": ("Contacted", "تم التواصل"),
        "qualified": ("Qualified", "مؤهل"),
        "disqualified": ("Disqualified", "غير مؤهل"),
        "converted": ("Converted", "تم التحويل"),
    },
    "outcome": {
        "open": ("Open", "مفتوحة"),
        "won": ("Won", "مكسوبة"),
        "lost": ("Lost", "خاسرة"),
    },
    "preferred_channel": {
        "email": ("Email", "البريد الإلكتروني"),
        "phone": ("Phone", "الهاتف"),
        "whatsapp": ("WhatsApp", "واتساب"),
    },
}


def columns_for(entity: str) -> tuple[Column, ...]:
    return {
        "companies": COMPANY_COLUMNS,
        "contacts": CONTACT_COLUMNS,
        "leads": LEAD_COLUMNS,
        "opportunities": OPPORTUNITY_COLUMNS,
    }[entity]


def value_label(column: str, code: str, language: str) -> str:
    labels = VALUE_LABELS.get(column, {}).get(code)
    if labels is None:
        return code
    return labels[1] if language == "ar" else labels[0]


def value_code(column: str, text: str) -> str:
    """The code for a code or a label in either language; unknown text is returned unchanged (validation rejects
    it later with the row number)."""
    wanted = search_key(text)
    for code, labels in VALUE_LABELS.get(column, {}).items():
        if wanted in {search_key(code), search_key(labels[0]), search_key(labels[1])}:
            return code
    return text


def escape_cell(value: str) -> str:
    return "'" + value if value.startswith(FORMULA_TRIGGERS) else value


def unescape_cell(value: str) -> str:
    return value[1:] if value.startswith("'") and value[1:].startswith(FORMULA_TRIGGERS) else value


@dataclass(frozen=True)
class SheetError:
    row: int  # 1 = header
    field: str
    code: str


@dataclass
class Sheet:
    rows: list[tuple[int, dict[str, str]]] = field(default_factory=list)  # (row number, column key -> value)
    ignored_columns: list[str] = field(default_factory=list)
    errors: list[SheetError] = field(default_factory=list)


def read_sheet(entity: str, text: str) -> Sheet:
    """Parse a CSV into rows keyed by column key. File-level problems are reported against row 1."""
    sheet = Sheet()
    if len(text.encode()) > MAX_BYTES:
        sheet.errors.append(SheetError(1, "file", "too_large"))
        return sheet
    text = text.removeprefix("﻿")
    # Only the delimiter varies (Excel writes ";" in some locales); quoting is always Excel's. csv.Sniffer also
    # guesses quoting and gets doubled quotes wrong, so it is not used.
    first_line = text.split("\n", 1)[0]
    delimiter = max((",", ";", "\t"), key=first_line.count)
    reader = csv.reader(io.StringIO(text, newline=""), csv.excel, delimiter=delimiter)
    try:
        header = next(reader)
    except (StopIteration, csv.Error):
        sheet.errors.append(SheetError(1, "file", "empty"))
        return sheet
    known = {search_key(label): c.key for c in columns_for(entity) for label in (c.key, c.en, c.ar)}
    keys: list[str | None] = []
    for title in header:
        key = known.get(search_key(title))
        if key is not None and key in keys:
            sheet.errors.append(SheetError(1, key, "duplicate_column"))
        if key is None and title.strip():
            sheet.ignored_columns.append(title.strip())
        keys.append(key)
    for group in REQUIRED_ANY[entity]:
        if not group & set(k for k in keys if k):
            sheet.errors.append(SheetError(1, sorted(group)[0], "missing_column"))
    if sheet.errors:
        return sheet
    try:
        for number, cells in enumerate(reader, start=2):
            if not any(c.strip() for c in cells):
                continue
            if len(sheet.rows) >= MAX_ROWS:
                sheet.errors.append(SheetError(number, "file", "too_many_rows"))
                break
            row = {k: unescape_cell(v.strip()) for k, v in zip(keys, cells, strict=False) if k}
            for column in VALUE_LABELS:
                if row.get(column):
                    row[column] = value_code(column, row[column])
            sheet.rows.append((number, row))
    except csv.Error:
        sheet.errors.append(SheetError(reader.line_num, "file", "malformed"))
    if not sheet.rows and not sheet.errors:
        sheet.errors.append(SheetError(1, "file", "empty"))
    return sheet


def write_sheet(entity: str, rows: list[dict[str, str]], language: str) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    columns = columns_for(entity)
    writer.writerow([c.ar if language == "ar" else c.en for c in columns])
    for row in rows:
        writer.writerow(
            [escape_cell(value_label(c.key, row.get(c.key, ""), language) if row.get(c.key) else "") for c in columns]
        )
    return "﻿" + out.getvalue()
