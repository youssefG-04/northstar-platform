"""Subscription API (S1.12 part 1; FR-TEN-03; screen S-75): what the plan includes and uses, for whoever manages the
organization's settings. Every member learns the plan's features from /me, so screens hide what is not in it."""

from dataclasses import asdict
from datetime import date
from typing import Any, Literal

from django.http import HttpRequest
from ninja import Router, Schema

from contexts.iam import policy

from ..application import entitlements

router = Router(tags=["subscription"])
Feature = Literal["ai", "portal"]


class SubscriptionOut(Schema):
    plan: str
    status: Literal["trial", "active"]
    ends_on: date | None
    features: list[Feature]
    seats: int
    seats_used: int
    storage_bytes: int
    storage_used: int


@router.get("/subscription", response=SubscriptionOut)
@policy.permission("org.settings:manage")
def subscription(request: HttpRequest) -> Any:
    return asdict(entitlements.view())
