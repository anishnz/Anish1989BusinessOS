"""Pages for platform-shared AI keys: the Super Admin shares, the business accepts or declines."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST
from django_tenants.utils import get_public_schema_name

from . import access, sharing
from .models import Connection
from .views import _context


def _message(exc: ValidationError) -> str:
    return " ".join(exc.messages)


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def share(request, pk):
    """Platform site only: offer a platform AI key to businesses, change limits, withdraw."""
    if not access.allowed(request, "manage"):
        raise PermissionDenied
    if connection.schema_name != get_public_schema_name():
        raise Http404
    conn = get_object_or_404(Connection, pk=pk, category="ai")
    from apps.tenants.models import PlatformAIGrant, Tenant

    form_error = ""
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            if action == "offer":
                ids = request.POST.getlist("tenant")
                tenants = list(Tenant.objects.filter(pk__in=[i for i in ids if i.isdigit()]))
                if not tenants:
                    raise ValidationError("Tick at least one business.")
                sharing.offer(conn, tenants, limit=request.POST.get("limit"), actor=request.user)
                messages.success(request, f"Offered to {len(tenants)} business{'es' if len(tenants) != 1 else ''}. They see it on their Integrations page.")
            elif action in ("limit", "revoke"):
                grant = get_object_or_404(PlatformAIGrant, pk=request.POST.get("grant"), connection_uid=conn.uid)
                if action == "limit":
                    sharing.set_limit(grant, request.POST.get("limit"), actor=request.user)
                    messages.success(request, f"Limit for {grant.tenant.name} saved.")
                else:
                    sharing.revoke(grant, actor=request.user)
                    messages.success(request, f"{grant.tenant.name} can no longer use this key.")
            else:
                raise ValidationError("Unknown action.")
        except ValidationError as exc:
            form_error = _message(exc)
            messages.error(request, form_error)
        else:
            return redirect("vault:share", pk=conn.pk)
    return render(request, "vault/connection_share.html", _context(
        request, title=f"Share {conn.label} with businesses", conn=conn, businesses=sharing.shareable_businesses(),
        grants=sharing.grants_for(conn), form_error=form_error))


def _decide(request, grant_id, accept: bool):
    if not access.allowed(request, "configure"):
        raise PermissionDenied
    if connection.schema_name == get_public_schema_name():
        raise Http404
    try:
        sharing.decide(grant_id, accept=accept, user=request.user)
    except ValidationError as exc:
        messages.error(request, _message(exc))
    else:
        messages.success(request, "The platform's AI key is now in use. Set its place in the AI order." if accept
                         else "Done. The platform's AI key is not used.")
    return redirect("vault:list")


@login_required
@require_POST
def offer_accept(request, grant_id):
    return _decide(request, grant_id, True)


@login_required
@require_POST
def offer_decline(request, grant_id):
    return _decide(request, grant_id, False)
