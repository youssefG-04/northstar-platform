"""CRM HTTP layer (Django Ninja). Calls the application layer only."""

from .routes import router

__all__ = ["router"]
