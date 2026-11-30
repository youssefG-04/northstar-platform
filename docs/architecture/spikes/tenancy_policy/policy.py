from django.db.models import Q

def scope_filter(member, action, model):
    """Returns a DB filter; list endpoints never post-filter in Python (Gate 1 TD-03)."""
    if action == 'task.view':
        if member.role == 'owner':
            return Q()
        if member.role == 'manager':
            return Q(assignee__team=member.team)
        return Q(assignee_id=member.id)
    return Q(pk__in=[])  # deny by default
