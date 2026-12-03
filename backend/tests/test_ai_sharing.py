"""Platform-shared AI keys: the Super Admin offers a platform AI key to businesses; the platform pays; a business accepts."""
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import connection
from django_tenants.utils import schema_context

from apps.ai.models import AIRun
from apps.audit.models import AuditEvent
from apps.licensing import services as licensing
from apps.tenants.models import PlatformAIGrant, Tenant
from apps.vault import services, sharing
from apps.vault.models import Connection
from tests.test_rbac import verified_staff_client

SECRET = "sk-platform-SUPERSECRET-9876543210"


@pytest.fixture
def ai_on(tenant_a, tenant_b):
    for tenant in (tenant_a, tenant_b):
        licensing.set_entitlements(tenant, licensing.active_modules(tenant) - licensing.CORE_MODULES | {"ai"})
        licensing.clear_cache(tenant)
    return tenant_a, tenant_b


@pytest.fixture
def platform_key(public_tenant):
    with schema_context("public"):
        return services.create_connection(provider_code="deepseek", label="Platform DeepSeek", config={"model": "deepseek-flash"},
                                          secrets={"api_key": SECRET})


def fresh(tenant):
    return Tenant.objects.get(pk=tenant.pk)


def in_business(tenant):
    """Run code as if on the business's site (schema + tenant on the connection)."""
    connection.set_tenant(fresh(tenant))


def offer_to(conn, *tenants, limit=None):
    with schema_context("public"):
        return sharing.offer(conn, [fresh(t) for t in tenants], limit=limit)


def owner(tenant, email="owner@biz.test"):
    from tests.conftest import make_user

    return make_user(tenant.schema_name, email)


def run(tenant, grant, cost, **extra):
    with schema_context(tenant.schema_name):
        return AIRun.objects.create(provider="deepseek", model="deepseek-flash", result="answered", cost=Decimal(cost),
                                    paid_by="platform", grant_id=grant.pk, source_label="Platform: Platform DeepSeek", **extra)


@pytest.mark.django_db
class TestOffer:
    def test_offer_makes_one_grant_per_business(self, ai_on, platform_key):
        a, b = ai_on
        grants = offer_to(platform_key, a, b, limit="20")
        assert {g.tenant_id for g in grants} == {a.pk, b.pk}
        assert all(g.status == "offered" and g.monthly_limit_nzd == Decimal("20.00") for g in grants)
        assert PlatformAIGrant.objects.count() == 2

    def test_business_without_ai_module_cannot_be_offered(self, ai_on, platform_key):
        a, _ = ai_on
        licensing.set_entitlements(a, licensing.active_modules(a) - licensing.CORE_MODULES - {"ai"})
        licensing.clear_cache(a)
        assert a.pk not in {t.pk for t in sharing.shareable_businesses()}
        with pytest.raises(ValidationError, match="AI module"):
            offer_to(platform_key, a)

    def test_only_ai_keys_can_be_shared(self, ai_on, public_tenant):
        with schema_context("public"):
            smtp = Connection.objects.create(provider="smtp", category="email", label="Mail")
        with pytest.raises(ValidationError, match="Only AI keys"):
            offer_to(smtp, ai_on[0])

    def test_an_ai_provider_saved_outside_the_ai_category_is_not_shared(self, ai_on, public_tenant):
        with schema_context("public"):
            odd = Connection.objects.create(provider="deepseek", category="email", label="Odd")
        with pytest.raises(ValidationError, match="Only AI keys"):
            offer_to(odd, ai_on[0])

    def test_reoffer_after_withdrawal_starts_again(self, ai_on, platform_key):
        (grant,) = offer_to(platform_key, ai_on[0])
        with schema_context("public"):
            sharing.revoke(grant)
        offer_to(platform_key, ai_on[0])
        grant.refresh_from_db()
        assert (grant.status, grant.revoked_at) == ("offered", None)

    def test_reoffer_after_decline_starts_again_but_accepted_stays_accepted(self, ai_on, platform_key):
        a, b = ai_on
        ga, gb = offer_to(platform_key, a, b)
        PlatformAIGrant.objects.filter(pk=ga.pk).update(status="declined", decided_by_email="x@y.test")
        PlatformAIGrant.objects.filter(pk=gb.pk).update(status="accepted")
        offer_to(platform_key, a, b, limit="5")
        ga.refresh_from_db(); gb.refresh_from_db()
        assert (ga.status, ga.decided_by_email, ga.monthly_limit_nzd) == ("offered", "", Decimal("5.00"))
        assert (gb.status, gb.monthly_limit_nzd) == ("accepted", Decimal("5.00"))
        assert PlatformAIGrant.objects.count() == 2

    @pytest.mark.parametrize("value,expected", [("", None), (None, None), ("20", Decimal("20.00")), ("$1,250.5", Decimal("1250.50")),
                                                ("0", Decimal("0.00"))])
    def test_limit_values(self, value, expected):
        assert sharing.clean_limit(value) == expected

    @pytest.mark.parametrize("value", ["-1", "abc", "1.234", "100000.01"])
    def test_bad_limits(self, value):
        with pytest.raises(ValidationError):
            sharing.clean_limit(value)

    def test_offer_is_audited_without_the_key(self, ai_on, platform_key):
        offer_to(platform_key, ai_on[0], limit="7")
        with schema_context("public"):
            event = AuditEvent.objects.filter(action="vault.ai_key_offer").order_by("-id").first()
            assert event is not None and event.metadata["business"] == "tenant_a" and event.metadata["monthly_limit_nzd"] == "7.00"
            assert SECRET not in str(list(AuditEvent.objects.values()))


@pytest.mark.django_db
class TestBusinessSide:
    def test_offer_shows_only_to_its_business_without_secrets(self, ai_on, platform_key):
        a, b = ai_on
        offer_to(platform_key, a, limit="20")
        in_business(a)
        offers = sharing.offers_for_business()
        assert [(o["label"], o["provider"], o["model"], o["status"]) for o in offers] == [("Platform DeepSeek", "deepseek", "deepseek-flash", "offered")]
        assert SECRET not in str(offers) and SECRET[-4:] not in str(offers)
        in_business(b)
        assert sharing.offers_for_business() == []

    def test_accept_then_used_as_a_source_and_key_read_across_schemas(self, ai_on, platform_key):
        a, _ = ai_on
        (grant,) = offer_to(platform_key, a)
        user = owner(a)
        in_business(a)
        assert sharing.platform_sources() == []  # offered is not enough
        sharing.decide(grant.pk, accept=True, user=user)
        grant.refresh_from_db()
        assert (grant.status, grant.decided_by_id, grant.decided_by_email) == ("accepted", user.pk, "owner@biz.test")
        in_business(a)
        (source,) = sharing.platform_sources()
        assert source["key"] == f"platform:{grant.pk}" and source["paid_by"] == "platform" and source["grant_id"] == grant.pk
        assert (source["provider"], source["model"], source["label"]) == ("deepseek", "deepseek-flash", "Platform: Platform DeepSeek")
        assert connection.schema_name == "tenant_a"
        assert source["read_key"]() == SECRET
        assert connection.schema_name == "tenant_a"  # reading the key never leaves the business's schema switched
        with schema_context("tenant_a"):
            assert AuditEvent.objects.filter(action="vault.platform_ai_key_accept").exists()
        with schema_context("public"):
            assert AuditEvent.objects.filter(action="vault.ai_key_accept", actor_email="owner@biz.test").exists()

    def test_other_business_cannot_decide_on_it(self, ai_on, platform_key):
        a, b = ai_on
        (grant,) = offer_to(platform_key, a)
        in_business(b)
        with pytest.raises(ValidationError, match="not found"):
            sharing.decide(grant.pk, accept=True, user=owner(b))
        grant.refresh_from_db()
        assert grant.status == "offered"
        assert sharing.platform_sources() == []

    def test_decline_and_stop_using(self, ai_on, platform_key):
        a, _ = ai_on
        (grant,) = offer_to(platform_key, a)
        user = owner(a)
        in_business(a)
        sharing.decide(grant.pk, accept=True, user=user)
        in_business(a)
        sharing.decide(grant.pk, accept=False, user=user)  # "Stop using"
        grant.refresh_from_db()
        assert grant.status == "declined"
        in_business(a)
        assert sharing.platform_sources() == [] and sharing.offers_for_business() == []
        with pytest.raises(ValidationError, match="Only an offered key"):
            sharing.decide(grant.pk, accept=True, user=user)
        with pytest.raises(ValidationError, match="already closed"):
            sharing.decide(grant.pk, accept=False, user=user)

    def test_revoked_key_is_never_used(self, ai_on, platform_key):
        a, _ = ai_on
        (grant,) = offer_to(platform_key, a)
        in_business(a)
        sharing.decide(grant.pk, accept=True, user=owner(a))
        with schema_context("public"):
            sharing.revoke(grant)
        grant.refresh_from_db()
        assert grant.status == "revoked" and grant.revoked_at is not None
        in_business(a)
        assert sharing.platform_sources() == [] and sharing.offers_for_business() == []
        with pytest.raises(ValidationError, match="withdrawn"):
            sharing.decide(grant.pk, accept=False, user=owner(a, "other@biz.test"))

    def test_disabled_or_deleted_platform_key_is_not_used(self, ai_on, platform_key):
        a, _ = ai_on
        (grant,) = offer_to(platform_key, a)
        in_business(a)
        sharing.decide(grant.pk, accept=True, user=owner(a))
        with schema_context("public"):
            services.set_disabled(platform_key, True)
        in_business(a)
        assert sharing.platform_sources() == []
        assert sharing.offers_for_business()[0]["usable"] is False
        with schema_context("public"):  # the key itself is gone (raw delete: the platform has no AI settings table)
            Connection.objects.filter(pk=platform_key.pk)._raw_delete("default")
        in_business(a)
        assert sharing.platform_sources() == [] and sharing.offers_for_business() == []

    def test_cannot_accept_without_ai_module(self, ai_on, platform_key):
        a, _ = ai_on
        (grant,) = offer_to(platform_key, a)
        licensing.set_entitlements(a, licensing.active_modules(a) - licensing.CORE_MODULES - {"ai"})
        licensing.clear_cache(a)
        in_business(a)
        with pytest.raises(ValidationError, match="AI module"):
            sharing.decide(grant.pk, accept=True, user=owner(a))

    def test_nothing_on_the_platform_site(self, public_tenant, ai_on, platform_key):
        offer_to(platform_key, ai_on[0])
        connection.set_schema_to_public()
        assert sharing.platform_sources() == [] and sharing.offers_for_business() == []


@pytest.mark.django_db
class TestAllowance:
    def accepted(self, tenant, conn, limit):
        (grant,) = offer_to(conn, tenant, limit=limit)
        PlatformAIGrant.objects.filter(pk=grant.pk).update(status="accepted")
        grant.refresh_from_db()
        return grant

    def test_no_limit_means_none(self, ai_on, platform_key):
        grant = self.accepted(ai_on[0], platform_key, None)
        in_business(ai_on[0])
        assert sharing.platform_allowance(grant.pk) is None

    def test_limit_minus_this_months_platform_runs(self, ai_on, platform_key):
        a, b = ai_on
        grant = self.accepted(a, platform_key, "10")
        run(a, grant, "3.25")
        run(a, grant, "1.50")
        with schema_context("tenant_a"):  # own-key runs and other keys' runs do not count
            AIRun.objects.create(provider="openai", model="x", result="answered", cost=Decimal("9"), paid_by="business")
            AIRun.objects.create(provider="deepseek", model="x", result="answered", cost=Decimal("9"), paid_by="platform",
                                 grant_id="00000000-0000-0000-0000-000000000001")
        old = run(a, grant, "5")
        with schema_context("tenant_a"):  # last month
            from apps.vault.sharing import month_start
            from datetime import timedelta

            AIRun.objects.filter(pk=old.pk).update(created_at=month_start() - timedelta(days=1))
        in_business(a)
        assert sharing.platform_allowance(grant.pk) == Decimal("5.25")
        assert sharing.spent(grant) == Decimal("4.75")

    def test_used_up_is_zero_never_negative(self, ai_on, platform_key):
        grant = self.accepted(ai_on[0], platform_key, "2")
        run(ai_on[0], grant, "3")
        in_business(ai_on[0])
        assert sharing.platform_allowance(grant.pk) == Decimal("0")

    def test_other_business_or_unknown_or_not_accepted_is_zero(self, ai_on, platform_key):
        a, b = ai_on
        grant = self.accepted(a, platform_key, None)
        in_business(b)
        assert sharing.platform_allowance(grant.pk) == Decimal("0")
        in_business(a)
        assert sharing.platform_allowance("00000000-0000-0000-0000-000000000002") == Decimal("0")
        PlatformAIGrant.objects.filter(pk=grant.pk).update(status="revoked")
        assert sharing.platform_allowance(grant.pk) == Decimal("0")

    def test_set_limit_is_audited(self, ai_on, platform_key):
        grant = self.accepted(ai_on[0], platform_key, "10")
        with schema_context("public"):
            sharing.set_limit(grant, "")
            grant.refresh_from_db()
            assert grant.monthly_limit_nzd is None
            assert AuditEvent.objects.filter(action="vault.ai_key_limit").exists()


@pytest.mark.django_db
class TestPages:
    def test_super_admin_shares_and_sees_usage(self, client_for, verified_admin_client, public_tenant, ai_on, platform_key):
        a, b = ai_on
        client = verified_admin_client(public_tenant, "boss@platform.test")
        listing = client.get("/settings/integrations/").content.decode()
        assert f"/settings/integrations/{platform_key.pk}/share/" in listing and "Share the platform" in listing
        page = client.get(f"/settings/integrations/{platform_key.pk}/share/")
        assert page.status_code == 200 and "Tenant A Butchery" in page.content.decode()
        response = client.post(f"/settings/integrations/{platform_key.pk}/share/", {"action": "offer", "tenant": [a.pk], "limit": "15"})
        assert response.status_code == 302
        grant = PlatformAIGrant.objects.get(tenant=a)
        assert (grant.status, grant.monthly_limit_nzd) == ("offered", Decimal("15.00"))
        PlatformAIGrant.objects.filter(pk=grant.pk).update(status="accepted")
        run(a, grant, "2.40")
        body = client.get(f"/settings/integrations/{platform_key.pk}/share/").content.decode()
        assert "2.40" in body and SECRET not in body
        client.post(f"/settings/integrations/{platform_key.pk}/share/", {"action": "limit", "grant": grant.pk, "limit": "30"})
        grant.refresh_from_db()
        assert grant.monthly_limit_nzd == Decimal("30.00")
        client.post(f"/settings/integrations/{platform_key.pk}/share/", {"action": "revoke", "grant": grant.pk})
        grant.refresh_from_db()
        assert grant.status == "revoked"

    def test_offer_needs_a_ticked_business_and_a_good_limit(self, verified_admin_client, public_tenant, ai_on, platform_key):
        client = verified_admin_client(public_tenant, "boss@platform.test")
        body = client.post(f"/settings/integrations/{platform_key.pk}/share/", {"action": "offer", "limit": "5"}).content.decode()
        assert "Tick at least one business" in body
        body = client.post(f"/settings/integrations/{platform_key.pk}/share/",
                           {"action": "offer", "tenant": [ai_on[0].pk], "limit": "-3"}).content.decode()
        assert "between NZ$0" in body and not PlatformAIGrant.objects.exists()

    def test_platform_staff_without_manage_cannot_share(self, client_for, public_tenant, ai_on, platform_key):
        client = verified_staff_client(client_for, public_tenant, "security@platform.test", "platform_security_admin")
        assert "Share with businesses" not in client.get("/settings/integrations/").content.decode()  # can view, cannot manage
        assert client.get(f"/settings/integrations/{platform_key.pk}/share/").status_code == 403
        assert client.post(f"/settings/integrations/{platform_key.pk}/share/",
                           {"action": "offer", "tenant": [ai_on[0].pk]}).status_code == 403
        assert not PlatformAIGrant.objects.exists()

    def test_share_page_is_not_on_business_sites(self, verified_admin_client, ai_on, platform_key):
        with schema_context("tenant_a"):  # even for the business's own AI key
            own = services.create_connection(provider_code="deepseek", label="Own", config={}, secrets={"api_key": "sk-own-1234"})
        client = verified_admin_client(ai_on[0], "boss@a.test")
        assert client.get(f"/settings/integrations/{own.pk}/share/").status_code == 404
        assert client.post(f"/settings/integrations/{own.pk}/share/", {"action": "offer", "tenant": [ai_on[1].pk]}).status_code == 404

    def test_limit_and_withdraw_only_for_this_keys_grants(self, verified_admin_client, public_tenant, ai_on, platform_key):
        with schema_context("public"):
            other = services.create_connection(provider_code="openai", label="Other", config={}, secrets={"api_key": "sk-other-12345"})
        (grant,) = offer_to(other, ai_on[0], limit="5")
        client = verified_admin_client(public_tenant, "boss@platform.test")
        assert client.post(f"/settings/integrations/{platform_key.pk}/share/", {"action": "limit", "grant": grant.pk, "limit": "99"}).status_code == 404
        assert client.post(f"/settings/integrations/{platform_key.pk}/share/", {"action": "revoke", "grant": grant.pk}).status_code == 404
        grant.refresh_from_db()
        assert (grant.status, grant.monthly_limit_nzd) == ("offered", Decimal("5.00"))

    def test_business_accepts_on_its_integrations_page(self, verified_admin_client, ai_on, platform_key):
        a, b = ai_on
        (grant,) = offer_to(platform_key, a, limit="12")
        client = verified_admin_client(a, "boss@a.test")
        body = client.get("/settings/integrations/").content.decode()
        assert "Offered by the platform" in body and "Platform DeepSeek" in body and "NZ$12.00" in body
        assert SECRET not in body and SECRET[-4:] not in body
        response = client.post(f"/settings/integrations/platform-offers/{grant.pk}/accept/")
        assert response.status_code == 302
        grant.refresh_from_db()
        assert grant.status == "accepted" and grant.decided_by_email == "boss@a.test"
        assert "Stop using" in client.get("/settings/integrations/").content.decode()
        other = verified_admin_client(b, "boss@b.test")
        assert "Offered by the platform" not in other.get("/settings/integrations/").content.decode()
        other.post(f"/settings/integrations/platform-offers/{grant.pk}/decline/")
        grant.refresh_from_db()
        assert grant.status == "accepted"  # another business cannot touch it

    def test_business_staff_without_configure_cannot_decide(self, client_for, ai_on, platform_key):
        (grant,) = offer_to(platform_key, ai_on[0])
        client = verified_staff_client(client_for, ai_on[0], "auditor@a.test", "auditor")
        assert client.post(f"/settings/integrations/platform-offers/{grant.pk}/accept/").status_code == 403
        grant.refresh_from_db()
        assert grant.status == "offered"

    def test_decide_only_by_post(self, verified_admin_client, ai_on, platform_key):
        (grant,) = offer_to(platform_key, ai_on[0])
        client = verified_admin_client(ai_on[0], "boss@a.test")
        assert client.get(f"/settings/integrations/platform-offers/{grant.pk}/accept/").status_code == 405
