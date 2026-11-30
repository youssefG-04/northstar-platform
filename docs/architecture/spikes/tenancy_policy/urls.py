from typing import Optional
from django.urls import path
from ninja import NinjaAPI, Schema
from core.models import Task
from policy import scope_filter

api = NinjaAPI(title='spike')

class TaskOut(Schema):
    id: int
    title: str
    project: str
    assignee: str

class TaskPage(Schema):
    items: list[TaskOut]
    next_cursor: Optional[int]

@api.get('/tasks', response=TaskPage)
def list_tasks(request, cursor: Optional[int] = None, limit: int = 50):
    limit = max(1, min(limit, 200))
    qs = (Task.objects.filter(scope_filter(request.member, 'task.view', Task))
          .select_related('project', 'assignee').order_by('-id'))
    if cursor:
        qs = qs.filter(id__lt=cursor)
    rows = list(qs[:limit + 1])
    page = rows[:limit]
    return {'items': [{'id': t.id, 'title': t.title, 'project': t.project.name, 'assignee': t.assignee.name} for t in page],
            'next_cursor': page[-1].id if len(rows) > limit else None}

urlpatterns = [path('api/', api.urls)]
