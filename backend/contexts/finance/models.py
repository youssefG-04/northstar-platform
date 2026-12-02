"""Django discovers models in `<app>.models`; they live in the infrastructure layer (BACKEND_ARCHITECTURE §2)."""

from .infrastructure.models import LegalEntity, NumberSequence, TaxCode, TaxRate

__all__ = ["LegalEntity", "NumberSequence", "TaxCode", "TaxRate"]
