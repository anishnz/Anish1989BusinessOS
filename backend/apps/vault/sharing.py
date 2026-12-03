"""
Platform-shared AI keys.

The Super Admin keeps AI keys in the platform's own vault (public schema) and can offer one to chosen
businesses. The platform pays that provider's bill; the business uses the key only after its owner
accepts. A business never sees the key or its hints: `read_key()` opens it on the server, inside the
public schema (the vault binds each secret to its schema).

Grants live in apps.tenants.PlatformAIGrant (public schema only).

Used by the AI assistant (apps.ai.agent.ai_sources): `platform_sources()` lists the accepted keys of the
current business as plain dicts, and `platform_allowance()` says how much of the monthly limit is left.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.db.models import Sum
from django.utils import timezone
from django_tenants.utils import get_public_schema_name, schema_context

from apps.audit.services import audit

MAX_LIMIT = Decimal("100000")


def _grant_model():
    from apps.tenants.models import PlatformAIGrant

    return PlatformAIGrant


def _supported() -> tuple[str, ...]:
    from apps.ai import providers

    return tuple(providers.SUPPORTED)


def _on_platform() -> bool:
    return connection.schema_name == get_public_schema_name()


def _current_tenant():
    return getattr(connection, "tenant", None)


def month_start():
    today = timezone.localdate()
    return timezone.make_aware(datetime(today.year, today.month, 1))


def clean_limit(value) -> Decimal | None:
    """Empty = no limit; otherwise NZ$ 0 to 100,000 with at most 2 decimals."""
    if value in (None, ""):
        return None
    try:
        amount = Decimal(str(value).strip().replace("$", "").replace(",", ""))
    except Exception:  # noqa: BLE001
        raise ValidationError("Enter the monthly limit as an amount in NZ$, for example 20 or 25.50, or leave it empty.") from None
    if amount < 0 or amount > MAX_LIMIT or amount != amount.quantize(Decimal("0.01")):
        raise ValidationError("The monthly limit must be between NZ$0 and NZ$100,000, with at most 2 decimals.")
    return amount.quantize(Decimal("0.01"))


# ---------------------------------------------------------------------------
# Platform side (public schema, platform admins)
# ---------------------------------------------------------------------------
def platform_ai_connections():
    """The platform's own AI connections that can be shared (public schema)."""
    from .models import Connection

    with schema_context(get_public_schema_name()):
        return list(Connection.objects.filter(category="ai", provider__in=_supported()).order_by("label"))


def shareable_businesses():
    """Businesses that may get an AI key: not the platform, AI module switched on."""
    from apps.licensing.services import module_is_active
    from apps.tenants.models import Tenant

    rows = Tenant.objects.exclude(schema_name=get_public_schema_name()).order_by("name")
    return [t for t in rows if module_is_active("ai", t)]


@transaction.atomic
def offer(conn, tenants, *, limit=None, actor=None):
    """Offer `conn` (a public-schema AI connection) to each business. Accepted grants stay accepted (only the limit changes)."""
    Grant = _grant_model()
    if conn.category != "ai" or conn.provider not in _supported():
        raise ValidationError("Only AI keys can be shared with businesses.")
    allowed = {t.pk for t in shareable_businesses()}
    limit = clean_limit(limit)
    made = []
    for tenant in tenants:
        if tenant.pk not in allowed:
            raise ValidationError(f"{tenant.name} does not have the AI module switched on.")
        grant, created = Grant.objects.select_for_update().get_or_create(
            connection_uid=conn.uid, tenant=tenant, defaults={"monthly_limit_nzd": limit, "offered_by": actor})
        if not created:
            grant.monthly_limit_nzd = limit
            if grant.status in (Grant.Status.DECLINED, Grant.Status.REVOKED):
                grant.status = Grant.Status.OFFERED
                grant.decided_by_id, grant.decided_by_email, grant.decided_at, grant.revoked_at = None, "", None, None
                grant.offered_by = actor
            grant.save()
        made.append(grant)
        audit("vault.ai_key_offer", target=grant, target_repr=f"{conn.label} → {tenant.name}", actor=actor,
              metadata={"provider": conn.provider, "business": tenant.schema_name,
                        "monthly_limit_nzd": str(limit) if limit is not None else None})
    return made


@transaction.atomic
def set_limit(grant, limit, *, actor=None):
    grant = _grant_model().objects.select_for_update().get(pk=grant.pk)
    before = grant.monthly_limit_nzd
    grant.monthly_limit_nzd = clean_limit(limit)
    grant.save(update_fields=["monthly_limit_nzd"])
    audit("vault.ai_key_limit", target=grant, actor=actor,
          changes={"monthly_limit_nzd": [str(before) if before is not None else None,
                                         str(grant.monthly_limit_nzd) if grant.monthly_limit_nzd is not None else None]})
    return grant


@transaction.atomic
def revoke(grant, *, actor=None):
    Grant = _grant_model()
    grant = Grant.objects.select_for_update().get(pk=grant.pk)
    if grant.status == Grant.Status.REVOKED:
        return grant
    grant.status, grant.revoked_at = Grant.Status.REVOKED, timezone.now()
    grant.save(update_fields=["status", "revoked_at"])
    audit("vault.ai_key_revoke", target=grant, actor=actor, metadata={"business": grant.tenant.schema_name})
    return grant


def grants_for(conn):
    """Every grant of one platform AI key, with this month's platform-paid usage per business."""
    rows = list(_grant_model().objects.filter(connection_uid=conn.uid).select_related("tenant").order_by("tenant__name"))
    for grant in rows:
        grant.spent_this_month = spent(grant)
    return rows


# ---------------------------------------------------------------------------
# Usage (each business's own AI log, read in its schema)
# ---------------------------------------------------------------------------
def _platform_runs(grant):
    """This business's AI runs paid by this platform key (the AI log's fields decide how precisely)."""
    from apps.ai.models import AIRun

    names = {f.name for f in AIRun._meta.get_fields()}
    runs = AIRun.objects.filter(created_at__gte=month_start())
    if "grant_id" in names:
        return runs.filter(grant_id=grant.pk)
    if "source_key" in names:
        return runs.filter(source_key=f"platform:{grant.pk}")
    if "paid_by" in names:  # no key reference: count every platform-paid run of this business (never under-counts)
        return runs.filter(paid_by="platform")
    return runs.none()


def spent(grant) -> Decimal:
    """Estimated NZ$ the platform paid this month for this business with this key."""
    with schema_context(grant.tenant.schema_name):
        total = _platform_runs(grant).aggregate(total=Sum("cost"))["total"]
    return (total or Decimal("0")).quantize(Decimal("0.01"))


def platform_allowance(grant_id) -> Decimal | None:
    """NZ$ left this month for this business on this platform key; None = no limit; 0 = used up (or unknown grant)."""
    tenant = _current_tenant()
    Grant = _grant_model()
    with schema_context(get_public_schema_name()):
        grant = Grant.objects.select_related("tenant").filter(pk=grant_id).first()
    if grant is None or tenant is None or grant.tenant_id != tenant.pk or grant.status != Grant.Status.ACCEPTED:
        return Decimal("0")
    if grant.monthly_limit_nzd is None:
        return None
    return max(Decimal("0"), grant.monthly_limit_nzd - spent(grant))


# ---------------------------------------------------------------------------
# Business side (current tenant)
# ---------------------------------------------------------------------------
def _key_info(uids):
    """Label, provider and model of platform connections, without any secret (public schema)."""
    from apps.ai import providers

    from .models import Connection

    with schema_context(get_public_schema_name()):
        rows = Connection.objects.filter(uid__in=list(uids), category="ai")
        return {c.uid: {"label": c.label, "provider": c.provider, "model": providers.model_for(c.provider, c.config)
                        if c.provider in providers.SUPPORTED else (c.config or {}).get("model", ""),
                        "usable": c.provider in providers.SUPPORTED and c.status != Connection.Status.DISABLED}
                for c in rows}


def offers_for_business():
    """Offered and accepted platform keys of the current business, for the Integrations page (no secrets)."""
    tenant = _current_tenant()
    if tenant is None or _on_platform():
        return []
    Grant = _grant_model()
    with schema_context(get_public_schema_name()):
        grants = list(Grant.objects.filter(tenant_id=tenant.pk, status__in=[Grant.Status.OFFERED, Grant.Status.ACCEPTED])
                      .order_by("offered_at"))
    info = _key_info({g.connection_uid for g in grants})
    out = []
    for grant in grants:
        key = info.get(grant.connection_uid)
        if key is None:
            continue
        out.append({"id": grant.pk, "status": grant.status, "status_label": grant.get_status_display(), "label": key["label"],
                    "provider": key["provider"], "model": key["model"], "usable": key["usable"],
                    "monthly_limit_nzd": grant.monthly_limit_nzd})
    return out



@transaction.atomic
def decide(grant_id, *, accept: bool, user):
    """The business accepts or declines an offer (or stops using an accepted key: accept=False)."""
    Grant = _grant_model()
    tenant = _current_tenant()
    with schema_context(get_public_schema_name()):
        grant = _business_grant_in_public(grant_id, tenant)
        if grant.status == Grant.Status.REVOKED:
            raise ValidationError("The platform has withdrawn this key.")
        if accept:
            if grant.status != Grant.Status.OFFERED:
                raise ValidationError("Only an offered key can be accepted.")
            if not module_enabled_for(tenant):
                raise ValidationError("The AI module is not switched on for this business.")
            grant.status = Grant.Status.ACCEPTED
        else:
            if grant.status not in (Grant.Status.OFFERED, Grant.Status.ACCEPTED):
                raise ValidationError("This offer is already closed.")
            grant.status = Grant.Status.DECLINED
        grant.decided_by_id, grant.decided_by_email, grant.decided_at = user.pk, (user.email or "")[:254], timezone.now()
        grant.save(update_fields=["status", "decided_by_id", "decided_by_email", "decided_at"])
        audit("vault.ai_key_accept" if accept else "vault.ai_key_decline", target=grant, actor_elsewhere=True,
              actor_email=user.email or "", metadata={"business": tenant.schema_name})
    audit("vault.platform_ai_key_" + ("accept" if accept else "decline"), target_type="platform_ai_grant", target_id=str(grant.pk),
          target_repr="Platform AI key", actor=user)
    return grant


def module_enabled_for(tenant) -> bool:
    from apps.licensing.services import module_is_active

    return module_is_active("ai", tenant)


def _business_grant_in_public(grant_id, tenant):
    Grant = _grant_model()
    if tenant is None or tenant.schema_name == get_public_schema_name():
        raise ValidationError("This is only for businesses.")
    grant = Grant.objects.select_for_update().select_related("tenant").filter(pk=grant_id, tenant_id=tenant.pk).first()
    if grant is None:
        raise ValidationError("This offer was not found.")
    return grant


def platform_sources() -> list[dict]:
    """
    Accepted, not revoked platform keys of the current business that can be used now, as plain dicts:
    {key, label, provider, model, paid_by, grant_id, read_key}. read_key() returns the API key (server side only).
    """
    from apps.ai import providers

    from . import services
    from .models import Connection

    tenant = _current_tenant()
    if tenant is None or _on_platform():
        return []
    Grant = _grant_model()
    public = get_public_schema_name()
    with schema_context(public):
        grants = list(Grant.objects.filter(tenant_id=tenant.pk, status=Grant.Status.ACCEPTED).order_by("decided_at", "offered_at"))
        conns = {c.uid: c for c in Connection.objects.filter(uid__in=[g.connection_uid for g in grants], category="ai",
                                                              provider__in=providers.SUPPORTED)
                 .exclude(status=Connection.Status.DISABLED)}
    out = []
    for grant in grants:
        conn = conns.get(grant.connection_uid)
        if conn is None:
            continue

        def read_key(conn=conn) -> str:
            with schema_context(public):
                return services.read_secrets(conn).get("api_key", "")

        out.append({"key": f"platform:{grant.pk}", "label": f"Platform: {conn.label}", "provider": conn.provider,
                    "model": providers.model_for(conn.provider, conn.config), "paid_by": "platform", "grant_id": grant.pk,
                    "read_key": read_key})
    return out
