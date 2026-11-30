"""API v1 root (ADR-0019). Context routers are mounted here as slices are delivered."""

from django.db import connection
from django.http import HttpRequest
from ninja import NinjaAPI, Schema

api = NinjaAPI(title="Northstar API", version="1", urls_namespace="api-v1")


class Health(Schema):
    status: str
    database: bool


@api.get("/health", response=Health, auth=None, tags=["platform"])
def health(request: HttpRequest) -> dict[str, object]:
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
        ok = cursor.fetchone() == (1,)
    return {"status": "ok" if ok else "degraded", "database": ok}
