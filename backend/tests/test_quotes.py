"""
Packages and quotes (task 3.2, D-177 to D-180): packages, quote settings,
working out totals with GST and one discount, drafts with a revision check,
sending (locks the version and moves the enquiry to Quoted), new versions,
cancelling, deleting drafts, permissions, and removing personal data.
"""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone
from django_tenants.utils import schema_context

from apps.audit.models import AuditEvent
from apps.customers import services as customer_services
from apps.events import quotes, services
from apps.events.models import Enquiry, EnquiryActivity, Package, Quote, QuoteLine, QuoteSettings
from tests.test_enquiries import editor, no_email_task, one, staff, viewer  # noqa: F401 - fixtures

TODAY = timezone.localdate


@pytest.fixture
def gold(tenant_b):
    with schema_context("tenant_b"):
        return Package.objects.create(name="Gold menu", price_per_guest=Decimal("45.00"), min_guests=30,
                                      items="Momo\nGoat curry\nKheer")


@pytest.fixture
def draft(one):
    with schema_context("tenant_b"):
        return quotes.create(one)


def body(quote, **changes):
    data = {"revision": quote.revision, "guests": 40, "valid_until": quote.valid_until.isoformat(), "notes": "", "terms": quote.terms,
            "discount_kind": "", "lines": []}
    data.update(changes)
    return data


def package_line(package, quantity=40, **extra):
    return {"kind": "package", "package": package.pk, "quantity": quantity, **extra}


def extra_line(name="Waiting staff", quantity="5", unit="hour", unit_price="38.50", **more):
    return {"kind": "extra", "name": name, "quantity": quantity, "unit": unit, "unit_price": unit_price, **more}


def save(quote, **changes):
    with schema_context("tenant_b"):
        return quotes.save_draft(quote, body(quote, **changes))


# ---------------------------------------------------------------------------
# Packages and settings
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestPackages:
    def test_rules(self, gold):
        with schema_context("tenant_b"):
            with pytest.raises(Exception, match="already a package with this name"):
                quotes.create_package({"name": "GOLD MENU", "price_per_guest": "40"})
            with pytest.raises(Exception, match="Name: required"):
                quotes.create_package({"name": " ", "price_per_guest": "40"})
            with pytest.raises(Exception, match="above 0"):
                quotes.create_package({"name": "Free", "price_per_guest": "0"})
            with pytest.raises(Exception, match="at most 2 decimal"):
                quotes.create_package({"name": "Odd", "price_per_guest": "10.005"})
            with pytest.raises(Exception, match="use a number"):
                quotes.create_package({"name": "Odd", "price_per_guest": "ten"})
            with pytest.raises(Exception, match="whole number"):
                quotes.create_package({"name": "Odd", "price_per_guest": "10", "min_guests": "2.5"})
            silver = quotes.create_package({"name": "Silver", "price_per_guest": "$1,000.50", "items": " Rice \n\n Daal \n"})
            assert silver.price_per_guest == Decimal("1000.50") and silver.items == "Rice\nDaal" and silver.min_guests == 1
            quotes.update_package(silver, {"min_guests": 20, "is_active": False})
            silver.refresh_from_db()
            assert silver.min_guests == 20 and not silver.is_active and silver.name == "Silver"
            assert AuditEvent.objects.get(action="events.package_update").changes == {"min_guests": ["1", "20"], "is_active": ["True", "False"]}
            quotes.update_package(silver, {"name": "Silver"})  # its own name is not a clash

    def test_a_used_package_cannot_be_deleted(self, gold, draft):
        save(draft, lines=[package_line(gold)])
        with schema_context("tenant_b"):
            with pytest.raises(Exception, match="Switch it off"):
                quotes.delete_package(gold)
            spare = quotes.create_package({"name": "Spare", "price_per_guest": "10"})
            quotes.delete_package(spare)
            assert not Package.objects.filter(pk=spare.pk).exists()

    def test_settings(self, tenant_b):
        with schema_context("tenant_b"):
            assert quotes.current_settings().valid_days == 14
            quotes.save_settings({"valid_days": "30", "terms": "Deposit 30%"})
            assert (QuoteSettings.objects.get().valid_days, QuoteSettings.objects.get().terms) == (30, "Deposit 30%")
            for bad, words in (("0", "from 1"), ("366", "from 1"), ("2.5", "whole days"), ("x", "use a number")):
                with pytest.raises(Exception, match=words):
                    quotes.save_settings({"valid_days": bad})
            with pytest.raises(Exception, match="at most 3000"):
                quotes.save_settings({"terms": "x" * 3001})


# ---------------------------------------------------------------------------
# Working out a quote
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestDrafts:
    def test_a_new_quote(self, one):
        with schema_context("tenant_b"):
            quotes.save_settings({"valid_days": 30, "terms": "Our terms"})
            first = quotes.create(one)
            second = quotes.create(one)
            assert (first.label, second.label) == ("Q-0001", "Q-0002")
            assert first.status == "draft" and first.guests == 40 and first.terms == "Our terms"
            assert first.valid_until == TODAY() + timedelta(days=30)
            assert EnquiryActivity.objects.filter(enquiry=one, text="Quote Q-0001 started").exists()

    def test_no_quote_for_a_lost_enquiry(self, one):
        with schema_context("tenant_b"):
            services.set_status(one, "lost", reason="Too far")
            with pytest.raises(Exception, match="lost"):
                quotes.create(one)

    def test_totals_with_gst(self, draft, gold):
        quote = save(draft, lines=[package_line(gold), extra_line(), extra_line("Tables", "10", "each", "12")])
        with schema_context("tenant_b"):
            lines = list(quote.lines.order_by("sort_order"))
        assert [(l.name, l.quantity, l.unit, l.unit_price, l.line_total) for l in lines] == [
            ("Gold menu", Decimal("40.00"), "guest", Decimal("45.00"), Decimal("1800.00")),
            ("Waiting staff", Decimal("5.00"), "hour", Decimal("38.50"), Decimal("192.50")),
            ("Tables", Decimal("10.00"), "each", Decimal("12.00"), Decimal("120.00")),
        ]
        assert lines[0].description == "Momo\nGoat curry\nKheer" and lines[0].package_id == gold.pk
        assert (quote.subtotal, quote.discount_amount, quote.total, quote.gst) == (Decimal("2112.50"), 0, Decimal("2112.50"), Decimal("275.54"))
        assert quote.revision == 2

    def test_each_line_is_rounded_to_the_cent(self, draft):
        quote = save(draft, lines=[extra_line("Napkins", "2.5", "each", "0.33"), extra_line("Cups", "2.5", "each", "0.33")])
        with schema_context("tenant_b"):
            assert [l.line_total for l in quote.lines.all()] == [Decimal("0.83"), Decimal("0.83")]
        assert quote.subtotal == Decimal("1.66")

    def test_staff_can_change_the_copied_name_and_price(self, draft, gold):
        quote = save(draft, lines=[package_line(gold, name="Gold menu (special)", unit_price="40", description="Our best")])
        with schema_context("tenant_b"):
            line = quote.lines.get()
        assert (line.name, line.unit_price, line.description, line.line_total) == ("Gold menu (special)", Decimal("40.00"), "Our best", Decimal("1600.00"))

    def test_a_package_price_change_does_not_change_a_quote(self, draft, gold):
        quote = save(draft, lines=[package_line(gold)])
        with schema_context("tenant_b"):
            quotes.update_package(gold, {"price_per_guest": "60"})
            assert quote.lines.get().unit_price == Decimal("45.00")

    @pytest.mark.parametrize("kind, value, discount, total", [
        ("percent", "10", Decimal("211.25"), Decimal("1901.25")),
        ("percent", "100", Decimal("2112.50"), Decimal("0.00")),
        ("amount", "112.50", Decimal("112.50"), Decimal("2000.00")),
        ("amount", "2112.50", Decimal("2112.50"), Decimal("0.00")),
    ])
    def test_one_discount(self, draft, gold, kind, value, discount, total):
        quote = save(draft, lines=[package_line(gold), extra_line(), extra_line("Tables", "10", "each", "12")],
                     discount_kind=kind, discount_value=value, discount_reason="Repeat customer")
        assert (quote.discount_amount, quote.total, quote.discount_reason) == (discount, total, "Repeat customer")
        assert quote.gst == (total * 3 / 23).quantize(Decimal("0.01"))

    @pytest.mark.parametrize("changes, words", [
        ({"discount_kind": "percent", "discount_value": "101", "discount_reason": "x"}, "Discount"),
        ({"discount_kind": "percent", "discount_value": "0", "discount_reason": "x"}, "above 0"),
        ({"discount_kind": "amount", "discount_value": "1800.01", "discount_reason": "x"}, "more than the quote"),
        ({"discount_kind": "amount", "discount_value": "10", "discount_reason": " "}, "Reason for the discount: required"),
        ({"discount_kind": "gift", "discount_value": "10"}, "Choose no discount"),
        ("switched-off package", "not offered"),
        ({"lines": [{"kind": "package", "package": 999999, "quantity": 5}]}, "not offered"),
        ({"lines": [{"kind": "thing", "quantity": 5}]}, "choose a package or an extra"),
        ({"lines": ["text"]}, "not understood"),
        ({"lines": "text"}, "as a list"),
        ({"lines": [extra_line(unit="day")]}, "unknown unit"),
        ({"lines": [extra_line(name="")]}, "name: required"),
        ({"lines": [extra_line(quantity="0")]}, "quantity: use a number above 0"),
        ({"lines": [extra_line(quantity="10000.01")]}, "quantity"),
        ({"lines": [extra_line(unit_price="-1")]}, "price"),
        ({"lines": [extra_line(unit_price="100000.01")]}, "price"),
        ({"lines": [extra_line(unit_price=None)]}, "price"),
        ({"lines": [extra_line(unit="guest", quantity="2.5")]}, "whole number of guests"),
        ({"lines": [extra_line(quantity=str(n + 1)) for n in range(quotes.MAX_LINES + 1)]}, "At most 50 lines"),
        ({"lines": [extra_line(quantity="10000", unit_price="100.01")]}, r"over NZ\$1,000,000"),
        ({"guests": "0"}, "Guests"),
        ({"guests": "3.5"}, "whole number"),
        ({"valid_until": "soon"}, "Use a date"),
        ({"valid_until": (TODAY() + timedelta(days=366)).isoformat()}, "a year ahead"),
        ({"notes": "x" * 3001}, "at most 3000"),
    ])
    def test_mistakes(self, draft, gold, changes, words):
        if changes == "switched-off package":
            with schema_context("tenant_b"):
                Package.objects.filter(pk=gold.pk).update(is_active=False)
            changes = {}
        changes = {"lines": [package_line(gold)], **changes}
        with pytest.raises(Exception, match=words):
            save(draft, **changes)
        with schema_context("tenant_b"):
            draft.refresh_from_db()
            assert draft.revision == 1 and not draft.lines.exists()

    def test_a_switched_off_package_stays_on_a_quote_that_has_it(self, draft, gold):
        quote = save(draft, lines=[package_line(gold)])
        with schema_context("tenant_b"):
            Package.objects.filter(pk=gold.pk).update(is_active=False)
        quote = save(quote, lines=[package_line(gold, quantity=50)])
        with schema_context("tenant_b"):
            assert quote.lines.get().line_total == Decimal("2250.00")

    def test_two_people_cannot_overwrite_each_other(self, draft, gold):
        save(draft, lines=[package_line(gold)])
        with schema_context("tenant_b"):
            with pytest.raises(Exception, match="Someone else changed"):
                quotes.save_draft(draft, body(draft, revision=1, lines=[]))
            assert Quote.objects.get(pk=draft.pk).lines.count() == 1

    def test_warnings(self, draft, gold):
        quote = save(draft, guests=40, lines=[package_line(gold, quantity=20)])
        with schema_context("tenant_b"):
            warn = quotes.warnings(quote)
            assert any("at least 30 guests" in w for w in warn) and any("different number" in w for w in warn)
            quote = save(quote, guests=30, lines=[package_line(gold, quantity=30)])
            assert quotes.warnings(quote) == []
            Quote.objects.filter(pk=quote.pk).update(valid_until=TODAY() - timedelta(days=1))
            quote.refresh_from_db()
            assert quotes.warnings(quote) == ["The valid-until date has passed."]
            Enquiry.objects.filter(pk=quote.enquiry_id).update(event_date=TODAY() + timedelta(days=3))
            Quote.objects.filter(pk=quote.pk).update(valid_until=TODAY() + timedelta(days=4))
            quote = Quote.objects.select_related("enquiry").get(pk=quote.pk)
            assert quotes.warnings(quote) == ["The quote is valid until after the event date."]


# ---------------------------------------------------------------------------
# Sending, versions, cancelling, deleting
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestVersions:
    def test_sending_locks_it_and_moves_the_enquiry_to_quoted(self, draft, gold, one):
        quote = save(draft, lines=[package_line(gold)])
        with schema_context("tenant_b"):
            quotes.mark_sent(quote)
            quote.refresh_from_db()
            one.refresh_from_db()
            assert quote.status == "sent" and quote.sent_at and one.status == "quoted"
            assert EnquiryActivity.objects.filter(enquiry=one, text="Quote Q-0001 sent (NZ$1,800.00)").exists()
            with pytest.raises(Exception, match="Only a draft can be changed"):
                quotes.save_draft(quote, body(quote))
            with pytest.raises(Exception, match="Only a draft can be sent"):
                quotes.mark_sent(quote)
            with pytest.raises(Exception, match="Only a draft can be deleted"):
                quotes.delete_draft(quote)

    def test_a_won_enquiry_stays_won(self, draft, gold, one):
        quote = save(draft, lines=[package_line(gold)])
        with schema_context("tenant_b"):
            services.set_status(one, "won")
            quotes.mark_sent(quote)
            one.refresh_from_db()
            assert one.status == "won"

    def test_what_stops_sending(self, draft, gold, one):
        with schema_context("tenant_b"):
            with pytest.raises(Exception, match="at least one line"):
                quotes.mark_sent(draft)
        quote = save(draft, lines=[package_line(gold)])
        with schema_context("tenant_b"):
            Quote.objects.filter(pk=quote.pk).update(valid_until=TODAY() - timedelta(days=1))
            with pytest.raises(Exception, match="has passed"):
                quotes.mark_sent(quote)
            Quote.objects.filter(pk=quote.pk).update(valid_until=TODAY())
            services.set_status(one, "lost", reason="Gone quiet")
            with pytest.raises(Exception, match="lost"):
                quotes.mark_sent(quote)
            services.set_status(one, "contacted")
            quotes.mark_sent(quote)  # valid until today is still fine

    def test_new_version_replaces_the_old_one_when_sent(self, draft, gold):
        quote = save(draft, lines=[package_line(gold)], discount_kind="amount", discount_value="100", discount_reason="Early booking",
                     notes="Thank you")
        with schema_context("tenant_b"):
            quotes.mark_sent(quote)
            v2 = quotes.new_version(quote)
            assert (v2.label, v2.status, v2.version, v2.total, v2.notes, v2.discount_reason) == ("Q-0001 v2", "draft", 2, Decimal("1700.00"), "Thank you", "Early booking")
            assert [(l.name, l.package_id, l.unit_price) for l in v2.lines.all()] == [("Gold menu", gold.pk, Decimal("45.00"))]
            assert quotes.new_version(quote).pk == v2.pk  # the same draft again
            assert quotes.new_version(v2).pk == v2.pk
        v2 = save(v2, lines=[package_line(gold, quantity=50)])
        with schema_context("tenant_b"):
            quote.refresh_from_db()
            assert quote.status == "sent" and quote.total == Decimal("1700.00")  # the sent version did not change
            quotes.mark_sent(v2)
            quote.refresh_from_db()
            assert quote.status == "replaced"
            v3 = quotes.new_version(v2)
            assert v3.version == 3
            with pytest.raises(Exception, match="Only the sent version"):
                Quote.objects.filter(pk=v3.pk).delete()
                quotes.new_version(quote)
            assert AuditEvent.objects.get(action="events.quote_sent", metadata__replaced=[quote.pk])

    def test_a_new_version_is_valid_for_the_usual_time_from_today(self, draft, gold):
        quote = save(draft, lines=[package_line(gold)], valid_until=TODAY().isoformat())
        with schema_context("tenant_b"):
            quotes.mark_sent(quote)
            v2 = quotes.new_version(quote)
            assert v2.valid_until == TODAY() + timedelta(days=14)

    def test_cancel(self, draft, gold):
        quote = save(draft, lines=[package_line(gold)])
        with schema_context("tenant_b"):
            with pytest.raises(Exception, match="Only a sent quote"):
                quotes.cancel(quote, "x")
            quotes.mark_sent(quote)
            with pytest.raises(Exception, match="Reason: required"):
                quotes.cancel(quote, " ")
            quotes.cancel(quote, "Customer changed the date")
            quote.refresh_from_db()
            assert (quote.status, quote.cancel_reason) == ("cancelled", "Customer changed the date")
            with pytest.raises(Exception, match="Only the sent version"):
                quotes.new_version(quote)

    def test_delete_a_draft(self, draft):
        with schema_context("tenant_b"):
            quotes.delete_draft(draft)
            assert not Quote.objects.exists()
            assert EnquiryActivity.objects.filter(text="Draft quote Q-0001 deleted").exists()
            assert quotes.create(draft.enquiry).number == 2  # numbers are never used twice

    def test_removing_personal_data_clears_quote_messages(self, draft, gold, one):
        quote = save(draft, lines=[package_line(gold)], notes="Dear Ram, see you at 12 Private Road")
        with schema_context("tenant_b"):
            quotes.mark_sent(quote)
            quotes.cancel(quote, "Ram's mother is unwell")
            customer_services.anonymise(one.customer)
            quote.refresh_from_db()
            assert (quote.notes, quote.cancel_reason) == ("", "") and quote.total == Decimal("1800.00")
            texts = " ".join(EnquiryActivity.objects.filter(enquiry=one).values_list("text", flat=True))
            assert "unwell" not in texts and "Quote cancelled" in texts


# ---------------------------------------------------------------------------
# API and permissions
# ---------------------------------------------------------------------------
@pytest.fixture
def boss(client_for, tenant_b):
    return staff(client_for, tenant_b, "boss@b.test", ["events.view", "events.create", "events.edit", "events.delete", "events.configure"])


@pytest.mark.django_db
class TestAPI:
    def test_the_whole_flow(self, boss, one, gold):
        made = boss.post(f"/api/events/enquiries/{one.pk}/quotes/")
        assert made.status_code == 201
        q = made.json()
        assert q["label"] == "Q-0001" and q["status"] == "draft" and q["lines"] == [] and q["enquiry_name"] == "Ram Thapa"
        put = boss.put(f"/api/events/quotes/{q['id']}/", {**{k: q[k] for k in ("revision", "guests", "valid_until", "notes", "terms")},
                                                          "discount_kind": "", "lines": [package_line(gold, quantity=20)]},
                       content_type="application/json")
        assert put.status_code == 200
        saved = put.json()
        assert saved["total"] == "900.00" and saved["gst"] == "117.39" and saved["lines"][0]["unit_label"] == "per guest"
        assert any("at least 30" in w for w in saved["warnings"])
        stale = boss.put(f"/api/events/quotes/{q['id']}/", {"revision": q["revision"], "valid_until": q["valid_until"], "lines": []},
                         content_type="application/json")
        assert stale.status_code == 409 and "Reload" in stale.json()["detail"]
        sent = boss.post(f"/api/events/quotes/{q['id']}/send/").json()
        assert sent["status"] == "sent" and sent["warnings"] == [] and sent["sent_by_email"] == "boss@b.test"
        v2 = boss.post(f"/api/events/quotes/{q['id']}/new-version/").json()
        assert v2["label"] == "Q-0001 v2" and v2["status"] == "draft"
        assert boss.get(f"/api/events/quotes/{q['id']}/").json()["has_draft"] == v2["id"]
        rows = boss.get(f"/api/events/enquiries/{one.pk}/quotes/").json()
        assert [r["label"] for r in rows] == ["Q-0001 v2", "Q-0001"]
        assert [r["label"] for r in boss.get(f"/api/events/enquiries/{one.pk}/").json()["quotes"]] == ["Q-0001 v2", "Q-0001"]
        assert boss.delete(f"/api/events/quotes/{v2['id']}/").status_code == 204
        cancel = boss.post(f"/api/events/quotes/{q['id']}/cancel/", {"reason": ""}, content_type="application/json")
        assert cancel.status_code == 400
        assert boss.post(f"/api/events/quotes/{q['id']}/cancel/", {"reason": "Wrong date"}, content_type="application/json").json()["status"] == "cancelled"
        assert boss.get("/api/events/quotes/999999/").status_code == 404

    def test_an_expired_quote_is_shown_as_expired(self, boss, draft, gold):
        quote = save(draft, lines=[package_line(gold)])
        with schema_context("tenant_b"):
            quotes.mark_sent(quote)
            Quote.objects.filter(pk=quote.pk).update(valid_until=TODAY() - timedelta(days=1))
        assert boss.get(f"/api/events/quotes/{quote.pk}/").json()["expired"] is True

    def test_packages_and_settings(self, boss, viewer, gold):
        assert [p["name"] for p in viewer.get("/api/events/packages/").json()] == ["Gold menu"]
        made = boss.post("/api/events/packages/", {"name": "Silver", "price_per_guest": "30"}, content_type="application/json")
        assert made.status_code == 201
        off = boss.patch(f"/api/events/packages/{made.json()['id']}/", {"is_active": False}, content_type="application/json")
        assert off.status_code == 200 and off.json()["is_active"] is False
        assert [p["name"] for p in viewer.get("/api/events/packages/?offered=1").json()] == ["Gold menu"]
        assert boss.post("/api/events/packages/", {"name": "gold menu", "price_per_guest": "1"}, content_type="application/json").status_code == 400
        assert boss.delete(f"/api/events/packages/{made.json()['id']}/").status_code == 204
        assert viewer.get("/api/events/quote-settings/").json()["valid_days"] == 14
        changed = boss.put("/api/events/quote-settings/", {"valid_days": 21}, content_type="application/json")
        assert changed.status_code == 200 and changed.json()["valid_days"] == 21
        assert boss.put("/api/events/quote-settings/", {"valid_days": 0}, content_type="application/json").status_code == 400

    def test_permissions(self, viewer, editor, one, gold, draft):
        assert viewer.get(f"/api/events/quotes/{draft.pk}/").status_code == 200
        assert viewer.post(f"/api/events/enquiries/{one.pk}/quotes/").status_code == 403
        assert viewer.put(f"/api/events/quotes/{draft.pk}/", {}, content_type="application/json").status_code == 403
        assert viewer.post(f"/api/events/quotes/{draft.pk}/send/").status_code == 403
        assert viewer.post("/api/events/packages/", {"name": "x", "price_per_guest": "1"}, content_type="application/json").status_code == 403
        # editor: view, create, edit (no delete, no configure)
        assert editor.post(f"/api/events/enquiries/{one.pk}/quotes/").status_code == 201
        assert editor.post("/api/events/packages/", {"name": "x", "price_per_guest": "1"}, content_type="application/json").status_code == 403
        assert editor.delete(f"/api/events/quotes/{draft.pk}/").status_code == 403
        assert editor.patch(f"/api/events/packages/{gold.pk}/", {"price_per_guest": "1"}, content_type="application/json").status_code == 403
        assert editor.delete(f"/api/events/packages/{gold.pk}/").status_code == 403
        assert editor.put("/api/events/quote-settings/", {"valid_days": 3}, content_type="application/json").status_code == 403
        with schema_context("tenant_b"):
            assert Package.objects.get(pk=gold.pk).price_per_guest == Decimal("45.00")

    def test_delete_permission_alone_cannot_delete_packages(self, client_for, tenant_b, gold):
        deleter = staff(client_for, tenant_b, "deleter@b.test", ["events.view", "events.delete"])
        assert deleter.delete(f"/api/events/packages/{gold.pk}/").status_code == 403

    def test_a_draft_past_its_date_is_not_shown_as_expired(self, boss, draft):
        with schema_context("tenant_b"):
            Quote.objects.filter(pk=draft.pk).update(valid_until=TODAY() - timedelta(days=1))
        assert boss.get(f"/api/events/quotes/{draft.pk}/").json()["expired"] is False

    def test_other_businesses_and_modules(self, client_for, tenant_a, draft):
        from tests.conftest import make_user
        from tests.test_rbac import api_client

        make_user("tenant_a", "boss@a.test", staff=True, superuser=True)
        client_a = api_client(client_for, tenant_a, "boss@a.test")
        assert client_a.get(f"/api/events/quotes/{draft.pk}/").status_code == 403  # events are off for the butchery
        assert client_a.get("/api/events/packages/").status_code == 403
