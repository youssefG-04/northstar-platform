from contextlib import contextmanager
from django.db import connections, transaction
from django.http import JsonResponse

@contextmanager
def tenant_context(org_id, using='default'):
    """One transaction; tenant GUC set with is_local=true so it ends with the transaction (pool-safe)."""
    with transaction.atomic(using=using):
        with connections[using].cursor() as c:
            c.execute("SELECT set_config('app.org_id', %s, true)", [str(int(org_id))])
        yield

class TenantMiddleware:
    """Spike stand-in for authentication: X-Org / X-Member headers. Production resolves membership
    from the authenticated identity via the tenant directory, never from client-supplied tenant IDs alone."""
    def __init__(self, get_response):
        self.get_response = get_response
    def __call__(self, request):
        from core.models import Membership
        org, member = request.headers.get('X-Org'), request.headers.get('X-Member')
        if not (org and member):
            return JsonResponse({'error': 'unauthenticated'}, status=401)
        with tenant_context(org):
            request.member = Membership.objects.filter(id=int(member)).first()  # RLS hides other tenants' memberships
            if request.member is None:
                return JsonResponse({'error': 'forbidden'}, status=403)
            return self.get_response(request)
