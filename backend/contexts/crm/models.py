"""Django discovers models in `<app>.models`; they live in the infrastructure layer (BACKEND_ARCHITECTURE §2)."""

from .infrastructure.models import (
    Activity,
    Company,
    Contact,
    CustomFieldDefinition,
    Lead,
    LeadSource,
    Opportunity,
    Pipeline,
    SalesTarget,
    Stage,
)

__all__ = [
    "Activity",
    "Company",
    "Contact",
    "CustomFieldDefinition",
    "Lead",
    "LeadSource",
    "Opportunity",
    "Pipeline",
    "SalesTarget",
    "Stage",
]
