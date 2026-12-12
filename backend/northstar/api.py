"""API v1 root (ADR-0019): context routers, session authentication with CSRF, and Problem Details errors."""

from django.db import OperationalError, connection
from django.http import HttpRequest, HttpResponse
from ninja import NinjaAPI, Schema
from ninja.errors import AuthenticationError, HttpError, ValidationError
from ninja.security import SessionAuth

from contexts.ai.api import router as ai_router
from contexts.analytics.api import router as analytics_router
from contexts.approvals.api import router as approvals_router
from contexts.automations.api import router as automations_router
from contexts.billing.api import public_router as billing_public_router
from contexts.billing.api import router as billing_router
from contexts.commercial.api import public_router as commercial_public_router
from contexts.commercial.api import router as commercial_router
from contexts.crm.api import router as crm_router
from contexts.delivery.api import router as delivery_router
from contexts.expenses.api import router as expenses_router
from contexts.files.api import router as files_router
from contexts.finance.api import router as finance_router
from contexts.iam.api import router as iam_router
from contexts.iam.policy import public
from contexts.lifecycle.api import router as lifecycle_router
from contexts.notifications.api import router as notifications_router
from contexts.onboarding.api import router as onboarding_router
from contexts.org.api import router as org_router
from contexts.people.api import router as people_router
from contexts.portal.api import client_router as portal_client_router
from contexts.portal.api import router as portal_router
from contexts.resourcing.api import router as resourcing_router
from contexts.subscription.api import router as subscription_router
from kernel.problems import Problem, problem_response

# Default for every operation: a signed-in session, with CSRF on unsafe methods (API_SPECIFICATION §2).
api = NinjaAPI(title="Northstar API", version="1", urls_namespace="api-v1", auth=SessionAuth())


@api.exception_handler(Problem)
def _problem(request: HttpRequest, exc: Problem) -> HttpResponse:
    return problem_response(request, exc)


@api.exception_handler(AuthenticationError)
def _unauthenticated(request: HttpRequest, exc: AuthenticationError) -> HttpResponse:
    return problem_response(request, Problem("auth.unauthenticated"))


@api.exception_handler(ValidationError)
def _invalid(request: HttpRequest, exc: ValidationError) -> HttpResponse:
    errors = [
        {"field": ".".join(str(p) for p in e.get("loc", [])[1:]), "code": str(e.get("type", "invalid"))}
        for e in exc.errors
    ]
    return problem_response(request, Problem("validation.invalid", errors=errors))


@api.exception_handler(HttpError)
def _http_error(request: HttpRequest, exc: HttpError) -> HttpResponse:
    if exc.status_code == 403 and "CSRF" in str(exc):
        return problem_response(request, Problem("auth.csrf_failed"))
    code = {404: "not_found", 409: "conflict.in_use", 422: "validation.invalid", 429: "rate_limited"}.get(
        exc.status_code, "policy.forbidden" if exc.status_code == 403 else "internal"
    )
    return problem_response(request, Problem(code, str(exc), status=exc.status_code))


QUERY_CANCELED = "57014"  # PostgreSQL: the statement timeout (ST-DOS-01) cancelled a query


@api.exception_handler(OperationalError)
def _cancelled(request: HttpRequest, exc: OperationalError) -> HttpResponse:
    if getattr(exc.__cause__, "sqlstate", None) != QUERY_CANCELED:
        raise exc
    response = problem_response(request, Problem("busy"))
    response["Retry-After"] = "5"
    return response


class Health(Schema):
    status: str
    database: bool


@api.get("/health", response=Health, auth=None, tags=["platform"])
@public()
def health(request: HttpRequest) -> dict[str, object]:
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
        ok = cursor.fetchone() == (1,)
    return {"status": "ok" if ok else "degraded", "database": ok}


api.add_router("/", iam_router)
api.add_router("/", files_router)
api.add_router("/", notifications_router)
api.add_router("/", crm_router)
api.add_router("/", org_router)
api.add_router("/", finance_router)
api.add_router("/", commercial_router)
api.add_router("/", commercial_public_router)
api.add_router("/", people_router)
api.add_router("/", approvals_router)
api.add_router("/", delivery_router)
api.add_router("/", resourcing_router)
api.add_router("/", expenses_router)
api.add_router("/", billing_router)
api.add_router("/", billing_public_router)
api.add_router("/", portal_router)
api.add_router("/portal", portal_client_router)
api.add_router("/", analytics_router)
api.add_router("/", ai_router)
api.add_router("/", automations_router)
api.add_router("/", subscription_router)
api.add_router("/", lifecycle_router)
api.add_router("/", onboarding_router)
