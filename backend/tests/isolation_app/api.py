import uuid

from django.db.models import ProtectedError
from django.http import HttpRequest
from ninja import Router, Schema, Status
from ninja.errors import HttpError

from kernel.pagination import DEFAULT_LIMIT, InvalidCursor, keyset_page

from .models import Gadget, Widget

router = Router(tags=["isolation (test only)"])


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


def _gadget_out(g: Gadget) -> GadgetOut:
    widget: Widget = g.widget
    return GadgetOut(id=g.id, label=g.label, widget_id=widget.id, widget_name=widget.name)


@router.get("/widgets", response=WidgetPage)
def list_widgets(request: HttpRequest, cursor: str | None = None, limit: int = DEFAULT_LIMIT) -> WidgetPage:
    try:
        page = keyset_page(Widget.objects.all(), cursor=cursor, limit=limit)
    except (InvalidCursor, ValueError) as exc:
        raise HttpError(422, str(exc)) from exc
    return WidgetPage(items=[WidgetOut(id=w.id, name=w.name) for w in page.items], next_cursor=page.next_cursor)


@router.post("/widgets", response={201: WidgetOut})
def create_widget(request: HttpRequest, payload: WidgetIn) -> Status[WidgetOut]:
    widget = Widget.objects.create(name=payload.name)
    return Status(201, WidgetOut(id=widget.id, name=widget.name))


@router.get("/widgets/{widget_id}", response=WidgetOut)
def get_widget(request: HttpRequest, widget_id: uuid.UUID) -> WidgetOut:
    widget = Widget.objects.filter(id=widget_id).first()
    if widget is None:
        raise HttpError(404, "not_found")
    return WidgetOut(id=widget.id, name=widget.name)


@router.patch("/widgets/{widget_id}", response=WidgetOut)
def update_widget(request: HttpRequest, widget_id: uuid.UUID, payload: WidgetIn) -> WidgetOut:
    if Widget.objects.filter(id=widget_id).update(name=payload.name) == 0:
        raise HttpError(404, "not_found")
    return WidgetOut(id=widget_id, name=payload.name)


@router.delete("/widgets/{widget_id}", response={204: None})
def delete_widget(request: HttpRequest, widget_id: uuid.UUID) -> Status[None]:
    try:
        deleted, _ = Widget.objects.filter(id=widget_id).delete()
    except ProtectedError as exc:
        raise HttpError(409, "in_use") from exc
    if deleted == 0:
        raise HttpError(404, "not_found")
    return Status(204, None)


@router.get("/gadgets", response=GadgetPage)
def list_gadgets(request: HttpRequest, cursor: str | None = None, limit: int = DEFAULT_LIMIT) -> GadgetPage:
    try:
        page = keyset_page(Gadget.objects.select_related("widget"), cursor=cursor, limit=limit)
    except (InvalidCursor, ValueError) as exc:
        raise HttpError(422, str(exc)) from exc
    return GadgetPage(items=[_gadget_out(g) for g in page.items], next_cursor=page.next_cursor)


@router.post("/gadgets", response={201: GadgetOut})
def create_gadget(request: HttpRequest, payload: GadgetIn) -> Status[GadgetOut]:
    widget = Widget.objects.filter(id=payload.widget_id).first()
    if widget is None:
        raise HttpError(404, "not_found")
    gadget = Gadget.objects.create(widget=widget, label=payload.label)
    return Status(201, _gadget_out(gadget))


@router.get("/gadgets/{gadget_id}", response=GadgetOut)
def get_gadget(request: HttpRequest, gadget_id: uuid.UUID) -> GadgetOut:
    gadget = Gadget.objects.select_related("widget").filter(id=gadget_id).first()
    if gadget is None:
        raise HttpError(404, "not_found")
    return _gadget_out(gadget)
