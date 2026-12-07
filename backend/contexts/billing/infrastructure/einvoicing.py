"""The accredited e-invoicing provider behind one interface (ADR-0018): it signs a document, hands it to the tax
authority and reports the outcome. NS_EINVOICE_PROVIDER names the class. Without one, finance registers documents by
hand."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from django.conf import settings
from django.utils.module_loading import import_string


@dataclass(frozen=True)
class Outcome:
    status: Literal["sent", "accepted", "rejected"]
    reference: str = ""
    authority_id: str = ""
    errors: list[str] = field(default_factory=list)


class Provider(Protocol):
    def submit(self, key: str, document: Mapping[str, Any]) -> Outcome:
        """Submitting the same key again never registers the document twice."""

    def status(self, reference: str) -> Outcome: ...


def provider() -> Provider | None:
    name = settings.NS_EINVOICE_PROVIDER
    return import_string(name)() if name else None
