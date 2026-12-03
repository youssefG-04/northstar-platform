"""How contexts plug into the approvals engine. A subject adapter (one per request type) tells the engine which
decisions exist, what happens when a request is decided, and, for permission rules, who may decide a given record.
Relations ("manager") are registered by the context that owns them, so the engine depends on no subject context."""

import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from contexts.iam.policy import Actor


@dataclass(frozen=True)
class Subject:
    request_type: str
    title_en: str
    title_ar: str
    decisions: tuple[str, ...]
    comment_required: tuple[str, ...]
    default_steps: Sequence[Mapping[str, Any]]
    current_version: Callable[[uuid.UUID], int | None]  # None when the subject no longer exists
    on_decided: Callable[[Actor, uuid.UUID, str, str], None]  # final outcome: approve / reject / return
    link: Callable[[uuid.UUID], str]
    can_decide: Callable[[Actor, str, uuid.UUID], bool] | None = None  # for "permission:<perm>" rules
    attributes_doc: Mapping[str, str] = field(default_factory=dict)  # fields conditions may read


_SUBJECTS: dict[str, Subject] = {}
_RELATIONS: dict[str, Callable[[uuid.UUID], list[uuid.UUID]]] = {}


def register_subject(subject: Subject) -> None:
    _SUBJECTS[subject.request_type] = subject


def register_relation(name: str, resolver: Callable[[uuid.UUID], list[uuid.UUID]]) -> None:
    _RELATIONS[name] = resolver


def subject(request_type: str) -> Subject:
    return _SUBJECTS[request_type]


def subjects() -> dict[str, Subject]:
    return dict(_SUBJECTS)


def relation(name: str) -> Callable[[uuid.UUID], list[uuid.UUID]] | None:
    return _RELATIONS.get(name)
