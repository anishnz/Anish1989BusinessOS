"""
The customer's quote page (task 3.3, D-181 to D-186): the private link
/quote/<token>/ on a business's address. It shows the sent version only,
accepts it once with a name (CSRF, rate limit), moves the enquiry to Won,
tells staff by one email, and gives the staff app the link.

tenant_b is a catering business (Catering and events is on); tenant_a is a
butchery (events are off), so tenant_a is used to test isolation.
"""
import importlib
import logging
import re
from datetime import timedelta

import pytest
from django.apps import apps as django_apps
from django.core import mail
from django.utils import timezone
from django_tenants.utils import schema_context

from apps.audit.models import AuditEvent
from apps.events import quotes, services, tasks
from apps.events.models import Enquiry, EnquiryActivity, Quote
from apps.setup.services import business_name
from tests.test_enquiries import editor, no_email_task, one, staff, viewer  # noqa: F401 - fixtures
from tests.test_quotes import boss, draft, gold, package_line, save  # noqa: F401 - fixtures
from tests.conftest import HttpsClient

TODAY = timezone.localdate
NAME = "Ram Thapa"
UNKNOWN = "A" * 43


@pytest.fixture(autouse=True)
def email_task_recorded(monkeypatch):
    """The accepted-quote email is recorded instead of queued (the same pattern as the enquiry email)."""
    sent = []
    monkeypatch.setattr(tasks.quote_accepted_email_task, "delay", lambda schema, pk: sent.append((schema, pk)))
    return sent


@pytest.fixture
def site_b(client_for, tenant_b):
    return client_for(tenant_b)


@pytest.fixture
def sent(draft, gold):
    """A sent version (Q-0001) with a package for 40 guests, and its link token."""
    quote = save(draft, lines=[package_line(gold)])
    with schema_context("tenant_b"):
        quotes.mark_sent(quote)
    return token_of(quote.pk)


def token_of(pk):
    with schema_context("tenant_b"):
        return Quote.objects.get(pk=pk).public_token


def row(pk):
    with schema_context("tenant_b"):
        return Quote.objects.select_related("enquiry").get(pk=pk)


def enquiry_status(quote_pk):
    with schema_context("tenant_b"):
        return Quote.objects.select_related("enquiry").get(pk=quote_pk).enquiry.status


def quote_pk(token):
    with schema_context("tenant_b"):
        return Quote.objects.get(public_token=token).pk


def expire(token, days=1):
    with schema_context("tenant_b"):
        Quote.objects.filter(public_token=token).update(valid_until=TODAY() - timedelta(days=days))


def accept(client, token, name=NAME, **extra):
    return client.post(f"/quote/{token}/", {"customer_name": name}, REMOTE_ADDR=extra.pop("ip", "198.51.100.7"), **extra)


def csrf_client(tenant):
    """Like the real site: HTTPS, and CSRF checks are on."""
    return HttpsClient(HTTP_HOST=tenant.get_primary_domain().domain, enforce_csrf_checks=True)


@pytest.mark.django_db
class TestPage:
    def test_the_sent_version_shows_lines_totals_and_the_print_button(self, site_b, sent, gold):
        response = site_b.get(f"/quote/{sent}/")
        html = response.content.decode()
        assert response.status_code == 200
        assert "Quote Q-0001" in html
        assert "Gold menu" in html and "Momo" in html and "1,800.00" in html  # 40 guests x NZ$45
        assert "GST included in the total" in html and "NZ$234.78" in html
        assert "Prices are in NZ$ and include GST" in html  # the terms
        assert "Print or save as PDF" in html and 'id="print-quote"' in html
        assert "Accept this quote" in html and 'name="customer_name"' in html

    def test_the_business_name_and_dates_show(self, site_b, sent):
        with schema_context("tenant_b"):
            name = business_name()
        html = site_b.get(f"/quote/{sent}/").content.decode()
        assert name in html and "Valid until:" in html and "Date:" in html

    def test_a_draft_never_shows_even_with_a_link_set(self, site_b, draft, gold):
        save(draft, lines=[package_line(gold)])
        with schema_context("tenant_b"):
            Quote.objects.filter(pk=draft.pk).update(public_token="D" * 43)  # a link set by hand on a draft
        html = site_b.get(f"/quote/{'D' * 43}/").content.decode()
        assert "no longer available" in html and "Momo" not in html and "Accept this quote" not in html

    def test_a_replaced_version_says_so(self, site_b, sent, draft, gold):
        old = token_of(quote_pk(sent))
        with schema_context("tenant_b"):
            v2 = quotes.new_version(Quote.objects.get(public_token=old))
            quotes.mark_sent(quotes.save_draft(v2, {"revision": v2.revision, "guests": 40, "valid_until": v2.valid_until.isoformat(),
                                                    "lines": [package_line(gold)]}))
        html = site_b.get(f"/quote/{old}/").content.decode()
        assert "This quote has been replaced" in html and "Momo" not in html and "Accept this quote" not in html

    def test_a_cancelled_quote_says_so(self, site_b, sent):
        with schema_context("tenant_b"):
            quotes.cancel(Quote.objects.get(public_token=sent), "Wrong date")
        html = site_b.get(f"/quote/{sent}/").content.decode()
        assert "This quote has been cancelled" in html and "Accept this quote" not in html

    def test_an_expired_link_shows_the_expired_page_and_refuses_accept(self, site_b, sent):
        expire(sent)
        page = site_b.get(f"/quote/{sent}/").content.decode()
        assert "This quote has expired" in page and "Ask us for a new one" in page
        assert "Momo" not in page and "Accept this quote" not in page
        refused = accept(site_b, sent)
        assert refused.status_code == 200 and "This quote has expired" in refused.content.decode()
        with schema_context("tenant_b"):
            assert Quote.objects.get(public_token=sent).status == Quote.Status.SENT

    def test_the_link_works_until_the_end_of_the_valid_until_day(self, site_b, sent):
        expire(sent, days=0)  # valid until today: still open
        assert "Accept this quote" in site_b.get(f"/quote/{sent}/").content.decode()
        expire(sent, days=1)
        assert "This quote has expired" in site_b.get(f"/quote/{sent}/").content.decode()

    def test_a_lost_enquiry_closes_the_link(self, site_b, sent, one):
        with schema_context("tenant_b"):
            services.set_status(Enquiry.objects.get(pk=one.pk), Enquiry.Status.LOST, reason="booked elsewhere")
        html = site_b.get(f"/quote/{sent}/").content.decode()
        assert "no longer available" in html and "Accept this quote" not in html

    def test_unknown_and_malformed_links_are_404(self, site_b, sent):
        assert site_b.get(f"/quote/{UNKNOWN}/").status_code == 404
        assert site_b.get("/quote/short/").status_code == 404
        assert site_b.get("/quote/" + "!" * 30 + "/").status_code == 404
        assert site_b.get("/quote/").status_code == 404

    def test_the_page_has_no_outside_script_and_its_one_script_is_allowed_by_hash(self, site_b, sent):
        import base64
        import hashlib

        response = site_b.get(f"/quote/{sent}/")
        html = response.content.decode()
        assert "<script src" not in html and 'src="http' not in html and 'href="http' not in html
        inline = re.findall(r"<script>(.*?)</script>", html, re.S)
        assert len(inline) == 1
        digest = base64.b64encode(hashlib.sha256(inline[0].encode()).digest()).decode()
        assert f"script-src 'sha256-{digest}'" in response["Content-Security-Policy"]
        assert "challenges.cloudflare" not in html and "script-src 'self'" not in response["Content-Security-Policy"]

    def test_headers_keep_the_page_private_and_out_of_search(self, site_b, sent):
        response = site_b.get(f"/quote/{sent}/")
        assert response["X-Robots-Tag"] == "noindex, nofollow"
        assert "no-store" in response["Cache-Control"]
        assert response["Referrer-Policy"] == "same-origin"  # other sites never see the link
        assert 'name="robots" content="noindex' in response.content.decode()

    def test_no_ip_address_on_the_page(self, site_b, sent):
        accept(site_b, sent, ip="198.51.100.9")
        html = site_b.get(f"/quote/{sent}/").content.decode()
        assert "198.51.100.9" not in html

    def test_the_link_is_long_and_random_and_only_for_sent_versions(self, draft, gold, sent):
        assert len(sent) >= 43 and re.fullmatch(r"[A-Za-z0-9_-]+", sent)
        assert draft.public_token is None
        with schema_context("tenant_b"):
            first = Quote.objects.get(public_token=sent)
            second = quotes.create(first.enquiry)  # a second quote for the same enquiry (number 2)
            assert second.public_token is None  # a new draft has no link until it is sent
            quotes.mark_sent(quotes.save_draft(second, {"revision": second.revision, "guests": 40,
                                                        "valid_until": second.valid_until.isoformat(), "lines": [package_line(gold)]}))
            other = Quote.objects.get(pk=second.pk).public_token
        assert other and other != sent and len(other) >= 43


@pytest.mark.django_db
class TestAccept:
    def test_accept_records_name_time_ip_and_moves_the_enquiry_to_won(self, site_b, sent, one, no_email_task, email_task_recorded):
        response = accept(site_b, sent, name="  Ram   Thapa  ", ip="198.51.100.7")
        assert response.status_code == 302 and response["Location"] == f"/quote/{sent}/"
        with schema_context("tenant_b"):
            quote = Quote.objects.get(public_token=sent)
            assert quote.status == Quote.Status.ACCEPTED and quote.accepted_name == "Ram Thapa"
            assert quote.accepted_at is not None and str(quote.accepted_ip) == "198.51.100.7"
            assert Enquiry.objects.get(pk=one.pk).status == Enquiry.Status.WON
            kinds = list(EnquiryActivity.objects.filter(enquiry=one.pk).values_list("kind", "text"))
            assert ("quote", "Quote Q-0001 accepted by the customer online") in kinds
            assert ("status", "Won") in kinds
            event = AuditEvent.objects.get(action="events.quote_accepted")
            assert "Ram" not in str(event.metadata) + str(event.changes) + event.target_repr
        assert no_email_task == []  # the enquiry email is not sent for an accept
        assert email_task_recorded == [("tenant_b", quote_pk(sent))]  # one staff email job, for this quote

    def test_the_accepted_page_says_so(self, site_b, sent):
        accept(site_b, sent)
        html = site_b.get(f"/quote/{sent}/").content.decode()
        assert "Accepted by Ram Thapa" in html and "Accept this quote" not in html

    def test_a_second_accept_is_refused_and_says_when(self, site_b, sent):
        accept(site_b, sent, name=NAME)
        again = accept(site_b, sent, name="Someone Else")
        html = again.content.decode()
        assert again.status_code == 200 and "already accepted on" in html
        with schema_context("tenant_b"):
            quote = Quote.objects.get(public_token=sent)
            assert quote.accepted_name == NAME
            assert AuditEvent.objects.filter(action="events.quote_accepted").count() == 1

    def test_service_refuses_a_second_accept(self, sent):
        with schema_context("tenant_b"):
            quotes.accept(Quote.objects.get(public_token=sent), NAME)
            with pytest.raises(quotes.AlreadyAccepted, match="already accepted on"):
                quotes.accept(Quote.objects.get(public_token=sent), NAME)

    @pytest.mark.parametrize("name", ["", "   ", "A", "x" * 121])
    def test_the_name_must_be_2_to_120_characters(self, site_b, sent, name):
        response = accept(site_b, sent, name=name)
        html = response.content.decode()
        assert response.status_code == 400
        assert "full name" in html or "at most 120" in html
        with schema_context("tenant_b"):
            assert Quote.objects.get(public_token=sent).status == Quote.Status.SENT

    def test_a_short_and_a_long_name_are_accepted(self, client_for, tenant_b, sent):
        site = client_for(tenant_b)
        assert accept(site, sent, name="Al").status_code == 302
        with schema_context("tenant_b"):
            assert Quote.objects.get(public_token=sent).accepted_name == "Al"

    def test_120_characters_are_accepted(self, site_b, sent):
        accept(site_b, sent, name="B" * 120)
        with schema_context("tenant_b"):
            assert len(Quote.objects.get(public_token=sent).accepted_name) == 120

    def test_csrf_is_enforced(self, tenant_b, sent):
        site = csrf_client(tenant_b)
        response = site.post(f"/quote/{sent}/", {"customer_name": NAME}, REMOTE_ADDR="198.51.100.7")
        assert response.status_code == 403
        with schema_context("tenant_b"):
            assert Quote.objects.get(public_token=sent).status == Quote.Status.SENT
            assert Enquiry.objects.filter(status=Enquiry.Status.WON).count() == 0

    def test_csrf_with_the_form_token_is_accepted(self, tenant_b, sent):
        site = csrf_client(tenant_b)
        page = site.get(f"/quote/{sent}/")
        token = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', page.content.decode()).group(1)
        referer = f"https://{tenant_b.get_primary_domain().domain}/quote/{sent}/"  # the browser sends this on a same-origin form post
        response = site.post(f"/quote/{sent}/", {"customer_name": NAME, "csrfmiddlewaretoken": token}, REMOTE_ADDR="198.51.100.7",
                             HTTP_REFERER=referer)
        assert response.status_code == 302

    def test_an_expired_link_refuses_accept_and_the_enquiry_stays_put(self, site_b, sent, one):
        with schema_context("tenant_b"):
            before = Enquiry.objects.get(pk=one.pk).status
        expire(sent)
        accept(site_b, sent)
        with schema_context("tenant_b"):
            assert Quote.objects.get(public_token=sent).status == Quote.Status.SENT
            assert Enquiry.objects.get(pk=one.pk).status == before

    def test_a_replaced_or_cancelled_version_refuses_accept(self, site_b, sent, gold):
        with schema_context("tenant_b"):
            old = Quote.objects.get(public_token=sent)
            v2 = quotes.new_version(old)
            quotes.mark_sent(quotes.save_draft(v2, {"revision": v2.revision, "guests": 40, "valid_until": v2.valid_until.isoformat(),
                                                    "lines": [package_line(gold)]}))
        response = accept(site_b, sent)
        assert "has been replaced" in response.content.decode()
        with schema_context("tenant_b"):
            assert Quote.objects.get(public_token=sent).status == Quote.Status.REPLACED
            assert Quote.objects.get(number=old.number, version=2).status == Quote.Status.SENT

    def test_a_cancelled_version_refuses_accept(self, site_b, sent):
        with schema_context("tenant_b"):
            quotes.cancel(Quote.objects.get(public_token=sent), "Wrong date")
        response = accept(site_b, sent)
        assert "has been cancelled" in response.content.decode()
        with schema_context("tenant_b"):
            assert Quote.objects.get(public_token=sent).status == Quote.Status.CANCELLED

    def test_an_unknown_link_cannot_accept(self, site_b):
        assert accept(site_b, UNKNOWN).status_code == 404

    def test_too_many_tries_are_refused(self, site_b, sent):
        for _ in range(10):
            assert accept(site_b, sent, name="").status_code == 400
        response = accept(site_b, sent, name=NAME)
        assert response.status_code == 429
        with schema_context("tenant_b"):
            assert Quote.objects.get(public_token=sent).status == Quote.Status.SENT

    def test_one_email_goes_to_the_staff_who_handle_enquiries(self, boss, site_b, sent):
        with schema_context("tenant_b"):
            from apps.accounts.models import User

            User.objects.filter(email="boss@b.test").update(is_staff=True)  # staff who can edit enquiries get the email
        accept(site_b, sent)
        with schema_context("tenant_b"):
            assert quotes.send_accepted_email(Quote.objects.get(public_token=sent)) is True
        assert len(mail.outbox) == 1
        message = mail.outbox[0]
        assert message.to == ["boss@b.test"] and "accepted online" in message.body
        assert "Ram" not in message.body and "Momo" not in message.body and "1,800" not in message.body


@pytest.mark.django_db
class TestTenantIsolation:
    def test_another_businesss_link_does_not_work_on_this_site(self, tenant_a, client_for, sent):
        assert client_for(tenant_a).get(f"/quote/{sent}/").status_code == 404
        assert client_for(tenant_a).post(f"/quote/{sent}/", {"customer_name": NAME}).status_code == 404

    def test_even_with_events_on_a_link_of_another_business_is_not_found(self, tenant_a, client_for, sent, monkeypatch):
        monkeypatch.setattr(services, "module_on", lambda: True)  # the butchery is switched on for this check
        assert client_for(tenant_a).get(f"/quote/{sent}/").status_code == 404
        assert client_for(tenant_a).post(f"/quote/{sent}/", {"customer_name": NAME}).status_code == 404
        with schema_context("tenant_b"):
            assert Quote.objects.get(public_token=sent).status == Quote.Status.SENT

    def test_events_off_means_no_page(self, tenant_a, client_for, monkeypatch):
        assert client_for(tenant_a).get(f"/quote/{UNKNOWN}/").status_code == 404


@pytest.mark.django_db
class TestLogs:
    def test_the_full_link_is_never_logged(self, site_b, sent, caplog):
        caplog.set_level(logging.DEBUG)
        site_b.get(f"/quote/{sent}/")
        accept(site_b, sent)
        site_b.get(f"/quote/{sent}/")
        assert sent not in caplog.text
        with schema_context("tenant_b"):
            for event in AuditEvent.objects.all():
                assert sent not in str(event.metadata) + str(event.changes) + event.target_repr + event.target_id


@pytest.mark.django_db
class TestStaffAPI:
    def test_the_staff_quote_carries_the_link_and_the_acceptance(self, boss, sent, site_b, tenant_b):
        pk = quote_pk(sent)
        detail = boss.get(f"/api/events/quotes/{pk}/").json()
        assert detail["public_url"].startswith("https://") and detail["public_url"].endswith(f"/quote/{sent}/")
        assert detail["accepted_at"] is None and detail["accepted_name"] == ""
        accept(site_b, sent)
        after = boss.get(f"/api/events/quotes/{pk}/").json()
        assert after["status"] == "accepted" and after["accepted_name"] == NAME and after["accepted_at"]
        assert after["public_url"].endswith(f"/quote/{sent}/")
        assert "accepted_ip" not in after

    def test_the_enquiry_lists_the_link_for_sent_versions_only(self, boss, sent, one, gold):
        enquiry = boss.get(f"/api/events/enquiries/{one.pk}/").json()
        [only] = enquiry["quotes"]
        assert only["public_url"].endswith(f"/quote/{sent}/")
        with schema_context("tenant_b"):
            quotes.new_version(Quote.objects.get(public_token=sent))
        rows = {r["version"]: r for r in boss.get(f"/api/events/enquiries/{one.pk}/quotes/").json()}
        assert rows[1]["public_url"].endswith(f"/quote/{sent}/")  # still sent
        assert rows[2]["public_url"] is None  # a draft has no link

    def test_a_replaced_or_cancelled_version_has_no_link(self, boss, sent, gold):
        pk = quote_pk(sent)
        with schema_context("tenant_b"):
            v2 = quotes.new_version(Quote.objects.get(pk=pk))
            quotes.mark_sent(quotes.save_draft(v2, {"revision": v2.revision, "guests": 40, "valid_until": v2.valid_until.isoformat(),
                                                    "lines": [package_line(gold)]}))
        assert boss.get(f"/api/events/quotes/{pk}/").json()["public_url"] is None

    def test_a_viewer_can_see_the_link_but_not_change_it(self, viewer, sent):
        pk = quote_pk(sent)
        assert viewer.get(f"/api/events/quotes/{pk}/").json()["public_url"]
        assert viewer.post(f"/api/events/quotes/{pk}/send/").status_code == 403


@pytest.mark.django_db
class TestRules:
    def test_an_accepted_quote_cannot_be_changed_cancelled_or_resent(self, sent, gold):
        with schema_context("tenant_b"):
            quote = Quote.objects.get(public_token=sent)
            pending = quotes.new_version(quote)  # a draft made before the customer accepted
            quotes.accept(quote, NAME)
            with pytest.raises(Exception, match="cannot be changed"):
                quotes.new_version(Quote.objects.get(pk=quote.pk))
            with pytest.raises(Exception, match="cannot be cancelled"):
                quotes.cancel(Quote.objects.get(pk=quote.pk), "Changed mind")
            with pytest.raises(Exception, match="accepted this quote"):
                quotes.mark_sent(Quote.objects.get(pk=pending.pk))
            assert Quote.objects.get(pk=quote.pk).status == Quote.Status.ACCEPTED

    def test_removing_a_customer_removes_the_name_and_address_from_the_quote(self, site_b, sent, one):
        accept(site_b, sent, ip="198.51.100.7")
        with schema_context("tenant_b"):
            customer = Enquiry.objects.get(pk=one.pk).customer
            services.forget_customer(None, customer)
            quote = Quote.objects.get(public_token=sent)
            assert quote.accepted_name == "" and quote.accepted_ip is None
            assert quote.status == Quote.Status.ACCEPTED and quote.accepted_at is not None

    def test_the_migration_gives_links_to_sent_versions_that_have_none(self, sent):
        migration = importlib.import_module("apps.events.migrations.0003_quote_link")
        with schema_context("tenant_b"):
            Quote.objects.filter(public_token=sent).update(public_token=None)
            migration.give_links(django_apps, None)
            assert Quote.objects.filter(status="sent", public_token__isnull=True).count() == 0
            assert Quote.objects.get(status="sent").public_token and len(Quote.objects.get(status="sent").public_token) >= 43
