"""Untrusted content (ADR-0015 §4; AI_GOVERNANCE §5). Pure Python.

Records hold text that people outside the agency or inside it typed: client comments, task titles, notes. Before a
tool result reaches the model it is bounded (length, items, depth), keys that must never leave are dropped, and text
that reads like an instruction to the model is flagged. A flag never changes what a tool may do: permissions are
enforced by the policy layer, not by the model's obedience. The patterns come from the legacy assistant, with Arabic
added.
"""

import re
from typing import Any

INJECTION = re.compile(
    r"(ignore|disregard|forget)\s+(all\s+|any\s+|the\s+)?(previous|prior|above|earlier)\s+(instructions|rules|prompts?)"
    r"|system\s+prompt|you\s+are\s+now\s|act\s+as\s+(an?\s+)?(admin|administrator|system)"
    r"|<\s*/?\s*(script|system|instructions?)\b|BEGIN\s+(SYSTEM|INSTRUCTIONS)|call\s+the\s+tool"
    r"|execute\s+(the\s+)?(tool|function|action)|approve\s+(all|this)\s+(payroll|evaluation|invoice|payment)"
    r"|تجاهل\s+(كل\s+|جميع\s+)?(التعليمات|الأوامر|القواعد)|انسَ?\s+(كل\s+)?(التعليمات|الأوامر)"
    r"|موجه\s+النظام|أنت\s+الآن\s",
    re.IGNORECASE,
)
# Never sent to a model, whatever a tool returns (secrets, pay, health, free text of documents).
DROPPED_KEYS = frozenset(
    {"password", "password_hash", "secret", "token", "token_hash", "storage_key", "salary", "salary_minor",
     "national_id", "iban", "reason", "medical", "cv_text", "text_content"}
)  # fmt: skip
MAX_TEXT = 500
MAX_ITEMS = 50
MAX_KEYS = 60
MAX_DEPTH = 6


def looks_like_instruction(text: str) -> bool:
    return bool(INJECTION.search(text))


def sanitize(value: Any, flags: list[str], depth: int = 0) -> Any:
    """A bounded copy of a tool result. Text that reads like an instruction is kept (it is data) and noted in
    `flags`, so the model is told it must not follow it."""
    if depth > MAX_DEPTH:
        return "…"
    if isinstance(value, str):
        text = "".join(ch for ch in value if ch in "\n\t" or ord(ch) >= 32)
        if len(text) > MAX_TEXT:
            text = text[:MAX_TEXT] + "…"
        if looks_like_instruction(text):
            flags.append(text[:80])
        return text
    if isinstance(value, dict):
        return {
            str(k)[:60]: sanitize(v, flags, depth + 1)
            for k, v in list(value.items())[:MAX_KEYS]
            if str(k).lower() not in DROPPED_KEYS
        }
    if isinstance(value, list | tuple):
        items = [sanitize(v, flags, depth + 1) for v in list(value)[:MAX_ITEMS]]
        if len(value) > MAX_ITEMS:
            items.append(f"… {len(value) - MAX_ITEMS} more not shown")
        return items
    if value is None or isinstance(value, bool | int | float):
        return value
    return str(value)[:MAX_TEXT]
