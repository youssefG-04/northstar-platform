import uuid

from django.db.models import ProtectedError, Q, QuerySet
from django.http import HttpRequest
from ninja import Router, Schema, Status

from contexts.iam import policy
from kernel.pagination import DEFAULT_LIMIT, InvalidCursor, keyset_page
from kernel.problems import Problem

from .models import Gadget, Widget

router = Router(tags=["isolation (test only)"])
READ, MANAGE = "isolation.widgets:read", "isolation.widgets:manage"

policy.register_scope(Widget, "O", lambda actor: Q(owner_membership_id=actor.membership_id))
policy.register_scope(Gadget, "O", lambda actor: Q(widget__owner_membership_id=actor.membership_id))


class WidgetIn(Schema):
    name: str


class WidgetOut(Schema):
    id: uuid.UUID
    name: str


class WidgetPage(Schema):
    items: list[WidgetOut]
    next_cursor: str | None


class GadgetIn(Schema):
    widget_id: uuid.UUID
    label: str


class GadgetOut(Schema):
    id: uuid.UUID
    label: str
    widget_id: uuid.UUID
    widget_name: str


class GadgetPage(Schema):
    items: list[GadgetOut]
    next_cursor: str | None


def _widgets(request: HttpRequest, permission: str) -> QuerySet[Widget]:
    actor = policy.current_actor(request)
    return Widget.objects.filter(policy.scope_filter(actor, permission, Widget))


def _gadgets(request: HttpRequest, permission: str) -> QuerySet[Gadget]:
    actor = policy.current_actor(request)
    return Gadget.objects.select_related("widget").filter(policy.scope_filter(actor, permission, Gadget))


def _gadget_out(g: Gadget) -> GadgetOut:
    widget: Widget = g.widget
    return GadgetOut(id=g.id, label=g.label, widget_id=widget.id, widget_name=widget.name)


def _page(queryset: QuerySet[Widget] | QuerySet[Gadget], cursor: str | None, limit: int) -> object:
    try:
        return keyset_page(queryset, cursor=cursor, limit=limit)
    except (InvalidCursor, ValueError) as exc:
        raise Problem("validation.invalid", str(exc)) from exc


@router.get("/widgets", response=WidgetPage)
@policy.permission(READ)
def list_widgets(request: HttpRequest, cursor: str | None = None, limit: int = DEFAULT_LIMIT) -> WidgetPage:
    page = _page(_widgets(request, READ), cursor, limit)
    return WidgetPage(items=[WidgetOut(id=w.id, name=w.name) for w in page.items], next_cursor=page.next_cursor)  # type: ignore[attr-defined]


@router.post("/widgets", response={201: WidgetOut})
@policy.permission(MANAGE)
def create_widget(request: HttpRequest, payload: WidgetIn) -> Status[WidgetOut]:
    widget = Widget.objects.create(name=payload.name, owner_membership_id=policy.current_actor(request).membership_id)
    return Status(201, WidgetOut(id=widget.id, name=widget.name))


@router.get("/widgets/{widget_id}", response=WidgetOut)
@policy.permission(READ)
def get_widget(request: HttpRequest, widget_id: uuid.UUID) -> WidgetOut:
    widget = _widgets(request, READ).filter(id=widget_id).first()
    if widget is None:
        raise Problem("not_found")
    return WidgetOut(id=widget.id, name=widget.name)


@router.patch("/widgets/{widget_id}", response=WidgetOut)
@policy.permission(MANAGE)
def update_widget(request: HttpRequest, widget_id: uuid.UUID, payload: WidgetIn) -> WidgetOut:
    if _widgets(request, MANAGE).filter(id=widget_id).update(name=payload.name) == 0:
        raise Problem("not_found")
    return WidgetOut(id=widget_id, name=payload.name)


@router.delete("/widgets/{widget_id}", response={204: None})
@policy.permission(MANAGE)
def delete_widget(request: HttpRequest, widget_id: uuid.UUID) -> Status[None]:
    try:
        deleted, _ = _widgets(request, MANAGE).filter(id=widget_id).delete()
    except ProtectedError as exc:
        raise Problem("conflict.in_use") from exc
    if deleted == 0:
        raise Problem("not_found")
    return Status(204, None)


@router.get("/gadgets", response=GadgetPage)
@policy.permission(READ)
def list_gadgets(request: HttpRequest, cursor: str | None = None, limit: int = DEFAULT_LIMIT) -> GadgetPage:
    page = _page(_gadgets(request, READ), cursor, limit)
    return GadgetPage(items=[_gadget_out(g) for g in page.items], next_cursor=page.next_cursor)  # type: ignore[attr-defined]


@router.post("/gadgets", response={201: GadgetOut})
@policy.permission(MANAGE)
def create_gadget(request: HttpRequest, payload: GadgetIn) -> Status[GadgetOut]:
    widget = _widgets(request, MANAGE).filter(id=payload.widget_id).first()
    if widget is None:
        raise Problem("not_found")
    gadget = Gadget.objects.create(widget=widget, label=payload.label)
    return Status(201, _gadget_out(gadget))


@router.get("/gadgets/{gadget_id}", response=GadgetOut)
@policy.permission(READ)
def get_gadget(request: HttpRequest, gadget_id: uuid.UUID) -> GadgetOut:
    gadget = _gadgets(request, READ).filter(id=gadget_id).first()
    if gadget is None:
        raise Problem("not_found")
    return _gadget_out(gadget)
