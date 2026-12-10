"""The legal entity from the legacy platform (FR-MIG-01; ADR-0051). The legacy platform kept one company; it
becomes the organization's default legal entity. Its tax registration and Arabic name are asked for in the review
queue. The importer (contexts.migration) calls it inside the organization's tenant context and audits it.
"""

import uuid

from ..infrastructure.models import LegalEntity


def load_entity(
    entity_id: uuid.UUID, *, name_en: str, name_ar: str, country: str, currency: str, prefix: str,
    tax_registration: str = "",
) -> uuid.UUID:  # fmt: skip
    if len(country) != 2 or len(currency) != 3:
        raise ValueError(f"legal entity: country {country!r} or currency {currency!r} is not an ISO code")
    LegalEntity(
        id=entity_id, name_en=name_en.strip()[:200], name_ar=name_ar.strip()[:200], country=country.upper(),
        base_currency=currency.upper(), prefix=prefix[:10], tax_registration=tax_registration[:40], is_default=True,
    ).save(force_insert=True)  # fmt: skip
    return entity_id
