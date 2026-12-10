"""Django discovers models in `<app>.models`; they live in the infrastructure layer (BACKEND_ARCHITECTURE §2)."""

from .infrastructure.models import Subscription

__all__ = ["Subscription"]
