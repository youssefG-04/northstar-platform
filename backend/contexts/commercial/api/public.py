"""The client's decision link (no sign-in). The token in the path is the only credential: 256 random bits, stored
as a hash, single use, expiring with the document. Unknown, used and expired links all answer 404 alike."""

from dataclasses import asdict
from typing import Literal

from django.http import HttpRequest, HttpResponse
from ninja import Router

from contexts.iam.policy import public

from ..application import decisions
from .routes import PDF_RESPONSE, _pdf
from .schemas import DecisionIn, DecisionOut

router = Router(tags=["commercial"], auth=None)


def _no_store(response: HttpResponse) -> None:
    response["Cache-Control"] = "no-store"
    response["Referrer-Policy"] = "no-referrer"  # the token must not leak to other sites


@router.get("/public/decisions/{token}", response=DecisionOut)
@public()
def view_decision(request: HttpRequest, response: HttpResponse, token: str) -> DecisionOut:
    _no_store(response)
    return DecisionOut.model_validate(asdict(decisions.view(token)))


@router.get("/public/decisions/{token}/pdf", openapi_extra=PDF_RESPONSE)
@public()
def decision_pdf(request: HttpRequest, token: str, lang: Literal["en", "ar"] | None = None) -> HttpResponse:
    name, body = decisions.pdf(token, lang)
    response = _pdf(body, name)
    _no_store(response)
    return response


@router.post("/public/decisions/{token}", response=DecisionOut)
@public()
def decide(request: HttpRequest, response: HttpResponse, token: str, payload: DecisionIn) -> DecisionOut:
    _no_store(response)
    view = decisions.decide(
        token, accept=payload.accept, name=payload.name, comment=payload.comment,
        ip=request.META.get("REMOTE_ADDR", ""), user_agent=request.headers.get("User-Agent", ""),
    )  # fmt: skip
    return DecisionOut.model_validate(asdict(view))
