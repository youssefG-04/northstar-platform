"""The answer envelope (FR-AI-01; ADR-0015 §4; AI_GOVERNANCE §1-§2). Pure Python.

An answer separates facts, calculations, predictions and recommendations, and cites the tool results it rests on
(sources S1, S2, ...). The model fills the envelope; this module decides what of it may be shown:

- every number in a statement must appear in the sources it cites (or in the question), allowing for rounding;
  a statement with a number that cannot be traced is left out, and counted, never shown unchecked;
- a fact must cite at least one source;
- a calculation names its operation and operands; each operand must come from its source, and the result is worked
  out here, never taken from the model.
"""

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Literal

Operation = Literal["sum", "difference", "ratio", "percent_change", "share"]
Unit = Literal["money", "hours", "count", "percent", "number"]
OPERATIONS: tuple[Operation, ...] = ("sum", "difference", "ratio", "percent_change", "share")
UNITS: tuple[Unit, ...] = ("money", "hours", "count", "percent", "number")

_STATEMENT = {
    "type": "object",
    "additionalProperties": False,
    "required": ["text", "sources"],
    "properties": {"text": {"type": "string"}, "sources": {"type": "array", "items": {"type": "string"}}},
}
_OPERAND = {
    "type": "object",
    "additionalProperties": False,
    "required": ["value", "source"],
    "properties": {"value": {"type": "number"}, "source": {"type": "string"}},
}
_CALCULATION = {
    "type": "object",
    "additionalProperties": False,
    "required": ["label", "operation", "operands", "unit"],
    "properties": {
        "label": {"type": "string"},
        "operation": {"type": "string", "enum": list(OPERATIONS)},
        "operands": {"type": "array", "items": _OPERAND},
        "unit": {"type": "string", "enum": list(UNITS)},
    },
}
ANSWER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["facts", "calculations", "predictions", "recommendations", "not_found"],
    "properties": {
        "facts": {"type": "array", "items": _STATEMENT},
        "calculations": {"type": "array", "items": _CALCULATION},
        "predictions": {"type": "array", "items": _STATEMENT},
        "recommendations": {"type": "array", "items": _STATEMENT},
        "not_found": {"type": "string"},
    },
}

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_NUMBER = re.compile(r"[0-9٠-٩۰-۹]+(?:[,٬][0-9٠-٩۰-۹]{3})*(?:[.٫][0-9٠-٩۰-۹]+)?")
_CENT = Decimal("0.01")


@dataclass(frozen=True)
class Statement:
    text: str
    sources: tuple[str, ...]


@dataclass(frozen=True)
class Operand:
    value: Decimal
    source: str


@dataclass(frozen=True)
class Calculation:
    label: str
    operation: Operation
    operands: tuple[Operand, ...]
    unit: Unit
    result: Decimal


@dataclass(frozen=True)
class Answer:
    facts: tuple[Statement, ...]
    calculations: tuple[Calculation, ...]
    predictions: tuple[Statement, ...]
    recommendations: tuple[Statement, ...]
    not_found: str
    left_out: int  # statements dropped because a number in them could not be traced, or they cited nothing

    @property
    def empty(self) -> bool:
        return not (self.facts or self.calculations or self.predictions or self.recommendations or self.not_found)


def numbers_in(text: str) -> list[Decimal]:
    found = []
    for match in _NUMBER.findall(text):
        plain = match.translate(_DIGITS).replace(",", "").replace("٬", "").replace("٫", ".")
        try:
            found.append(Decimal(plain))
        except InvalidOperation:  # pragma: no cover - the pattern only matches digits
            continue
    return found


def numbers_of(value: Any) -> set[Decimal]:
    """Every number a tool result shows: numeric values, and numbers written inside its text (dates, codes)."""
    found: set[Decimal] = set()
    stack = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, bool) or item is None:
            continue
        if isinstance(item, int | float | Decimal):
            try:
                found.add(abs(Decimal(str(item))))
            except InvalidOperation:
                continue
        elif isinstance(item, str):
            found.update(numbers_in(item))
        elif isinstance(item, Mapping):
            stack.extend(item.values())
        elif isinstance(item, list | tuple):
            stack.extend(item)
    return found


def _places(n: Decimal) -> int:
    exponent = n.as_tuple().exponent
    return -exponent if isinstance(exponent, int) and exponent < 0 else 0


def traced(n: Decimal, known: Iterable[Decimal]) -> bool:
    """True when `n` is one of the known numbers, as written or rounded to as many decimals as `n` has."""
    quantum = Decimal(1).scaleb(-_places(n))
    return any(n == k or k.quantize(quantum, rounding=ROUND_HALF_UP) == n for k in known)


def parse(text: str) -> dict[str, Any] | None:
    """The envelope as JSON, tolerating a fenced code block around it; None when it is not an object."""
    body = text.strip()
    if body.startswith("```"):
        body = body.strip("`")
        body = body[4:] if body.lower().startswith("json") else body
    try:
        data = json.loads(body)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _strings(value: Any) -> list[str]:
    return [str(v) for v in value] if isinstance(value, list) else []


def _statements(
    raw: Any, sources: Mapping[str, set[Decimal]], asked: set[Decimal], *, cited: bool
) -> tuple[list[Statement], int]:
    kept: list[Statement] = []
    dropped = 0
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, Mapping):
            dropped += 1
            continue
        text = str(item.get("text", "")).strip()
        ids = tuple(dict.fromkeys(s for s in _strings(item.get("sources")) if s in sources))
        known = set(asked).union(*(sources[s] for s in ids)) if ids else set(asked)
        if not text:
            continue
        if (cited and not ids) or not all(traced(n, known) for n in numbers_in(text)):
            dropped += 1
            continue
        kept.append(Statement(text=text, sources=ids))
    return kept, dropped


def compute(operation: Operation, values: list[Decimal]) -> Decimal | None:
    if operation == "sum":
        return sum(values, Decimal(0)) if len(values) >= 2 else None
    if len(values) != 2:
        return None
    a, b = values
    if operation == "difference":
        return a - b
    if b == 0 and operation in ("ratio", "share"):
        return None
    if operation == "ratio":
        return a / b
    if operation == "share":
        return a / b * 100
    return None if a == 0 else (b - a) / a * 100  # percent_change, from a to b


def _calculations(raw: Any, sources: Mapping[str, set[Decimal]], asked: set[Decimal]) -> tuple[list[Calculation], int]:
    kept: list[Calculation] = []
    dropped = 0
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, Mapping):
            dropped += 1
            continue
        operation, unit = item.get("operation"), item.get("unit")
        label = str(item.get("label", "")).strip()
        operands: list[Operand] = []
        for o in item.get("operands") or []:
            source = str(o.get("source", "")) if isinstance(o, Mapping) else ""
            try:
                value = Decimal(str(o.get("value"))) if isinstance(o, Mapping) else None
            except InvalidOperation:
                value = None
            if value is None or source not in sources or not traced(abs(value), sources[source]):
                operands = []
                break
            operands.append(Operand(value=value, source=source))
        cited = set(asked).union(*(sources[o.source] for o in operands)) if operands else set()
        result = compute(operation, [o.value for o in operands]) if operation in OPERATIONS and operands else None
        if result is None or unit not in UNITS or not label or not all(traced(n, cited) for n in numbers_in(label)):
            dropped += 1
            continue
        kept.append(
            Calculation(
                label=label,
                operation=operation,  # type: ignore[arg-type]
                operands=tuple(operands),
                unit=unit,
                result=result.quantize(_CENT, rounding=ROUND_HALF_UP),
            )
        )
    return kept, dropped


def build(raw: Mapping[str, Any], sources: Mapping[str, Any], question: str) -> Answer:
    """What of the model's envelope may be shown, given the tool results it could cite."""
    known = {source: numbers_of(data) for source, data in sources.items()}
    asked = set(numbers_in(question))
    facts, a = _statements(raw.get("facts"), known, asked, cited=True)
    calculations, b = _calculations(raw.get("calculations"), known, asked)
    predictions, c = _statements(raw.get("predictions"), known, asked, cited=False)
    recommendations, d = _statements(raw.get("recommendations"), known, asked, cited=False)
    not_found = str(raw.get("not_found") or "").strip()
    if numbers_in(not_found) and not all(traced(n, asked) for n in numbers_in(not_found)):
        not_found = ""
    return Answer(
        facts=tuple(facts),
        calculations=tuple(calculations),
        predictions=tuple(predictions),
        recommendations=tuple(recommendations),
        not_found=not_found,
        left_out=a + b + c + d,
    )
