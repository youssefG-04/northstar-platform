"""CRM HTTP layer (Django Ninja). Calls the application layer only."""

from . import sales_routes  # noqa: F401 - registers the S1.3 sales routes on the router
from .routes import router

__all__ = ["router"]
