"""
Test data (task 1.18, D-126 to D-128): "Install test data" makes test
businesses with made-up Nepali data and a user for every role; "Remove test
data" deletes only test businesses, after the delete safety check. Only the
Super Admin can open the page.
"""
from datetime import timedelta

from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone
from django_tenants.utils import schema_context

from apps.demo import data, services
from apps.rbac.defaults import TENANT_ROLES
from apps.tenants.models import Tenant
from tests.conftest import pass_delete_check
from tests.test_mfa_admin import platform_staff

PASSWORD = "test-only-shared-password-1"


@pytest.fixture
def demo_password(settings):
    settings.DEMO_PASSWORD = PASSWORD


@pytest.fixture
def super_admin(verified_admin_client, public_tenant):
    return verified_admin_client(public_tenant, "boss@platform.test")


@pytest.fixture
def butchery(db, demo_password):
    """One test business (making all six takes too long for a test)."""
    report = services.install(actor_email="boss@platform.test", only=["test_butchery"])
    assert report[0] == "Kathmandu Khasi Pasal: made"
    return Tenant.objects.get(schema_name="test_butchery")


@pytest.mark.django_db
class TestInstall:
    def test_the_business_and_its_licence(self, butchery):
        assert butchery.is_test and butchery.status == Tenant.Status.ACTIVE
        assert butchery.domains.get(is_primary=True).domain == "test-butchery.localhost"
        assert butchery.licence.plan_name == "Test (made-up data)" and butchery.licence.state() == "active"
        assert butchery.modules.filter(entitled=True, enabled=True).count() == butchery.modules.count()

    def test_a_user_for_every_role(self, butchery):
        from apps.accounts.models import User
        from apps.rbac.models import UserRole

        with schema_context("test_butchery"):
            users = {u.email: u for u in User.objects.all()}
            assert set(users) == {data.role_email(slug) for slug in TENANT_ROLES}
            shop = users["roleasshopstaff@anish1989.com.np"]
            assert shop.check_password(PASSWORD) and shop.mfa_exempt and shop.is_staff and shop.first_name and shop.last_name
            assert UserRole.objects.get(user=shop).role.slug == "shop_staff"
            assert not users["roleascustomer@anish1989.com.np"].is_staff  # no back-office permissions
            assert not any(u.is_superuser for u in users.values())

    def test_data_in_every_part(self, butchery):
        from apps.catalog.models import Product
        from apps.customers.models import Customer
        from apps.fulfilment.models import DeliveryArea
        from apps.inbox.models import Conversation, Message
        from apps.orders.models import Order
        from apps.setup.models import BusinessProfile, SetupProgress
        from apps.tickets.models import Ticket

        with schema_context("test_butchery"):
            profile = BusinessProfile.objects.get()
            assert (profile.address, profile.suburb, profile.city, profile.postcode) == ("2 White Street", "Auckland City", "Auckland", "1010")
            assert SetupProgress.objects.get().completed_at is not None
            assert Product.objects.count() == 10 and Product.objects.filter(is_available=False).count() == 1
            assert all(p.cost_price and p.search_terms and p.description and p.category_id for p in Product.objects.all())
            customers = list(Customer.objects.all())
            assert len(customers) == 16 and all(c.email.endswith("@example.com") and "1010" in c.address for c in customers)
            statuses = set(Order.objects.values_list("status", flat=True))
            assert {"draft", "awaiting_confirmation", "confirmed", "preparing", "ready", "out_for_delivery", "completed",
                    "cancelled_by_customer", "expired"} <= statuses
            assert Order.objects.filter(fulfilment="delivery", delivery_area__name="Auckland City").exists()
            assert Order.objects.filter(status="completed", is_paid=True).count() == 12
            assert DeliveryArea.objects.filter(is_active=True).count() == 2
            # 3 written chats (7 messages), plus the made-up order messages of task 2.3 in each customer's chat
            assert Message.objects.filter(conversation__last_message_preview__contains="(made-up test messages)").exists()
            from apps.ai.models import AIRun

            scripted = (Message.objects.exclude(text__contains="made-up test message").exclude(kind="interactive")
                        .exclude(pk__in=AIRun.objects.values("message")))  # the AI chats of task 2.4
            assert scripted.count() == 7 and scripted.values("conversation").distinct().count() == 3
            assert Ticket.objects.count() == 3

    def test_platform_test_accounts_keep_two_step_verification(self, butchery):
        from apps.accounts.models import User

        accounts = User.objects.filter(email__startswith="roleas")
        assert accounts.count() == 3 and not accounts.filter(mfa_exempt=True).exists()
        assert not accounts.filter(email="roleassuperadmin@anish1989.com.np").exists()  # never a test Super Admin

    def test_stock(self, butchery):
        """Task 2.2: counted products, a delivery before the orders, then waste, one low and one out of stock."""
        from apps.catalog import stock
        from apps.catalog.models import Product, StockMovement
        from apps.orders.models import Order

        with schema_context("test_butchery"):
            assert Product.objects.filter(track_stock=True).count() == 9
            assert [(r["name"], r["state"]) for r in stock.low_stock()] == [("Sukuti (dried meat) 250 g", "out"), ("Lamb chops", "low")]
            assert {"received", "order", "weight", "cancelled", "waste", "counted"} <= set(StockMovement.objects.values_list("reason", flat=True))
            took = set(Order.objects.filter(stock_taken=True).values_list("status", flat=True))
            assert took == {"confirmed", "preparing", "ready", "out_for_delivery", "completed"}
            assert not Order.objects.filter(status__in=["draft", "awaiting_confirmation", "expired", "cancelled_by_customer"], stock_taken=True).exists()

    def test_whatsapp_messages_are_made_up_and_never_sent(self, butchery):
        """Task 2.3: messages about the orders look sent (some read, some answered Yes), but WhatsApp is never connected."""
        from apps.inbox.models import Message
        from apps.orders.models import Order, OrderMessage
        from apps.vault.models import Connection

        with schema_context("test_butchery"):
            assert not Connection.objects.filter(provider="whatsapp_cloud").exists()
            rows = OrderMessage.objects.all()
            assert rows.exists() and not rows.exclude(status="sent").exists()
            assert {"confirm_request", "confirmed", "final_price", "ready", "out_for_delivery"} <= set(rows.values_list("kind", flat=True))
            assert rows.filter(kind="final_price", answer="yes").count() >= 1
            waiting = Order.objects.get(status="awaiting_confirmation")
            assert rows.get(order=waiting, kind="confirm_request").is_open
            assert all("(made-up test message, never sent)" in m.inbox_message.text for m in rows.select_related("inbox_message"))
            assert not Message.objects.exclude(provider_message_id=None).exists()  # nothing went to Meta

    def test_ai_assistant_is_set_up_but_never_answers(self, butchery):
        """Task 2.4: settings and two made-up AI chats; no AI key, so the AI never answers in a test business."""
        from apps.ai import agent
        from apps.ai.models import AIChat, AIRun
        from apps.vault.models import Connection

        with schema_context("test_butchery"):
            s = agent.current_settings()
            assert s.enabled and "halal" in s.instructions and not agent.is_on()
            assert not Connection.objects.filter(category="ai").exists()
            assert set(AIRun.objects.values_list("result", flat=True)) == {"answered", "handed_over"}
            reorder = AIRun.objects.get(tools="past_orders, reorder")  # task 2.5
            assert reorder.order.status == "draft" and reorder.order.channel == "whatsapp"
            assert [c.handover_reason for c in agent.waiting_chats()] == ["Customer complaint about a late order"]
            assert AIChat.objects.filter(order__status="awaiting_confirmation").exists()
            assert AIChat.objects.get(handed_over_at__isnull=False).handover_reason == "Customer complaint about a late order"
            assert all("made-up test message, never sent" in r.reply.text for r in AIRun.objects.select_related("reply"))

    def test_order_board_has_work_today(self, butchery):
        """Task 2.6: four open orders are moved to today, two of them late; the confirmed delivery stays tomorrow."""
        from apps.orders import board

        with schema_context("test_butchery"):
            both = board.board(tomorrow=True)
            assert {c["key"]: len(c["orders"]) for c in both["columns"]} == {"to_prepare": 2, "preparing": 1, "ready": 1, "out": 1}
            assert both["late"] == 2 and board.board()["count"] >= 2  # late orders are always on the board

    def test_feedback_and_summary_are_made_up_and_never_sent(self, butchery):
        """Task 2.7: star feedback (one low, with a comment), yesterday's summary; the summary email is off and no WhatsApp numbers."""
        from apps.orders.models import OrderFeedback
        from apps.reports import summary
        from apps.reports.models import DailySummary

        with schema_context("test_butchery"):
            stars = sorted(OrderFeedback.objects.exclude(stars=None).values_list("stars", flat=True))
            assert stars == [2, 4, 5, 5, 5] and OrderFeedback.objects.filter(status="skipped").count() == 1
            assert "made-up" in OrderFeedback.objects.get(stars=2).comment
            s = summary.current_settings()
            assert s.enabled and not s.by_email and s.whatsapp_numbers == ""
            row = DailySummary.objects.get()
            assert row.text.startswith("Daily summary for Kathmandu Khasi Pasal") and "never sent" in row.whatsapp_result

    def test_own_domain_is_made_up_and_never_live(self, butchery):
        """Task 2.8: a .example domain waiting for DNS (.example names never exist on the internet)."""
        from apps.tenants.models import CustomDomain

        row = CustomDomain.objects.get(tenant__schema_name="test_butchery")
        assert (row.name, row.status, row.domain) == ("test-butchery.example", "pending", None)

    def test_website_is_published_with_a_draft_change(self, butchery):
        """Task 2.9: version 1 is live; the draft has one change that is not published."""
        from apps.website import content

        with schema_context("test_butchery"):
            assert content.live().number == 1 and "Kathmandu Khasi Pasal" in content.live_content()["hero_heading"]
            assert content.unpublished_changes() and "not published" in content.draft_content()["tagline"]

    def test_enquiries_in_every_status_and_no_email(self, butchery):
        """Task 3.1: six made-up enquiries (website, WhatsApp, staff), one per status, Lost with a reason; staff are not emailed."""
        from apps.audit.models import AuditEvent
        from apps.events.models import Enquiry

        with schema_context("test_butchery"):
            rows = list(Enquiry.objects.order_by("created_at"))
            assert [e.status for e in rows] == ["new", "new", "contacted", "quoted", "won", "lost"]
            assert {e.source for e in rows} == {"website", "whatsapp", "staff"}
            assert rows[1].conversation is not None and rows[1].conversation.customer_id == rows[1].customer_id
            assert all(e.event_date > timezone.localdate() for e in rows) and "Made-up" in rows[5].lost_reason
            assert rows[3].activities.filter(kind="note").exists()
            assert not AuditEvent.objects.filter(action="events.enquiry_email").exists()

    def test_packages_and_quotes(self, butchery):
        """Task 3.2: three made-up packages; a sent quote with a draft version 2, and a sent quote with a discount."""
        from apps.events.models import Package, Quote

        with schema_context("test_butchery"):
            assert Package.objects.count() == 3 and all("(test)" in p.name for p in Package.objects.all())
            rows = sorted((q.enquiry.status, q.version, q.status) for q in Quote.objects.select_related("enquiry"))
            assert rows == [("quoted", 1, "sent"), ("quoted", 2, "draft"), ("won", 1, "sent")]
            won = Quote.objects.get(enquiry__status="won")
            assert won.discount_kind == "percent" and won.total > 0 and won.lines.count() == 3

    def test_running_again_changes_nothing(self, butchery):
        assert services.install(only=["test_butchery"]) == ["Kathmandu Khasi Pasal: already there (not changed)"]

    def test_needs_a_password(self, db, settings):
        settings.DEMO_PASSWORD = ""
        with pytest.raises(ValidationError, match="Set DEMO_PASSWORD"):
            services.install(only=["test_butchery"])
        settings.DEMO_PASSWORD = "short"
        with pytest.raises(ValidationError, match="at least 12 characters"):
            services.install(only=["test_butchery"])

    @pytest.mark.parametrize("bad", ["Abcdefghij1", "password1234", "123456789012345"])
    def test_password_must_pass_the_real_rules(self, db, settings, bad):
        """8-11 characters, a common password or only numbers used to pass here and then stop the import half-way at the
        FarmConnect test students (they use the real sign-up rules). Now nothing is made and the message says why."""
        from apps.tenants.models import Tenant

        settings.DEMO_PASSWORD = bad
        with pytest.raises(ValidationError, match="does not meet the password rules"):
            services.install()
        assert not Tenant.objects.filter(is_test=True).exists()

    def test_a_good_password_makes_the_farmconnect_students(self, db, settings):
        from django_tenants.utils import schema_context

        settings.DEMO_PASSWORD = "Kiwi-orchard-test-2026"
        services.install(only=["test_farmconnect"])
        with schema_context("test_farmconnect"):
            from apps.farmconnect.models import StudentProfile

            assert StudentProfile.objects.count() >= 9

    def test_one_at_a_time(self, db, demo_password):
        from django.core.cache import cache

        cache.add(services.LOCK_KEY, 1, 60)
        with pytest.raises(ValidationError, match="right now"):
            services.install(only=["test_butchery"])
        with pytest.raises(ValidationError, match="right now"):
            services.remove()


@pytest.mark.django_db
class TestPage:
    def test_super_admin_only(self, client_for, public_tenant, super_admin):
        support = platform_staff(client_for, public_tenant, "support@platform.test", "platform_support_admin")
        assert support.get("/platform/test-data/").status_code == 403
        assert support.post("/platform/test-data/", {"action": "install"}).status_code == 403
        assert "Test data</a>" not in support.get("/admin/").content.decode()
        assert 'href="/platform/test-data/">Test data</a>' in super_admin.get("/admin/").content.decode()

    def test_install_button_needs_the_password(self, super_admin, settings):
        settings.DEMO_PASSWORD = ""
        page = super_admin.get("/platform/test-data/").content.decode()
        assert "DEMO_PASSWORD is not set" in page and 'value="Install test data" disabled' in page
        assert "Set DEMO_PASSWORD" in super_admin.post("/platform/test-data/", {"action": "install"}, follow=True).content.decode()

    def test_install_starts_in_the_background(self, super_admin, demo_password, monkeypatch, django_capture_on_commit_callbacks):
        from apps.demo import tasks

        started = []
        monkeypatch.setattr(tasks.install_test_data, "delay", lambda email: started.append(email))
        with django_capture_on_commit_callbacks(execute=True):
            response = super_admin.post("/platform/test-data/", {"action": "install"}, follow=True)
        assert started == ["boss@platform.test"] and "Installing test data" in response.content.decode()
        assert 'http-equiv="refresh"' in super_admin.get("/platform/test-data/").content.decode()

    def test_logins_are_listed_with_log_in_as(self, super_admin, butchery):
        page = super_admin.get("/platform/test-data/").content.decode()
        assert "roleasshopstaff@anish1989.com.np" in page and "Bishal Koirala" in page
        assert "/platform/login-as/test_butchery/" in page and "Platform test accounts" in page
        assert PASSWORD not in page

    def test_remove_needs_the_safety_check_and_keeps_real_businesses(self, super_admin, butchery, tenant_a, monkeypatch,
                                                                    django_capture_on_commit_callbacks):
        from apps.demo import tasks

        monkeypatch.setattr(tasks.remove_test_data, "delay", lambda email: services.remove(actor_email=email))
        confirm = super_admin.post("/platform/test-data/", {"action": "remove"})
        assert confirm.status_code == 200 and "Kathmandu Khasi Pasal" in confirm.content.decode()
        assert Tenant.objects.filter(schema_name="test_butchery").exists()
        with django_capture_on_commit_callbacks(execute=True):
            super_admin.post("/platform/test-data/", {"action": "remove", **pass_delete_check(super_admin, confirm)})
        assert not Tenant.objects.filter(schema_name="test_butchery").exists()
        assert Tenant.objects.filter(schema_name="tenant_a").exists()
        from django.db import connection

        with connection.cursor() as cursor:
            cursor.execute("SELECT 1 FROM information_schema.schemata WHERE schema_name = 'test_butchery'")
            assert cursor.fetchone() is None
        from apps.accounts.models import User

        assert not User.objects.filter(email__startswith="roleas").exists()

    def test_platform_test_ai_key_is_made_up_offered_and_removed(self, butchery):
        from apps.tenants.models import PlatformAIGrant
        from apps.vault import services as vault
        from apps.vault.models import Connection

        with schema_context("public"):
            key = Connection.objects.get(label=services.PLATFORM_AI_LABEL)
            assert (key.provider, key.category, vault.read_secrets(key)) == ("deepseek", "ai", {"api_key": "sk-test-not-real"})
        grant = PlatformAIGrant.objects.get(connection_uid=key.uid)
        assert (grant.tenant.schema_name, grant.status, str(grant.monthly_limit_nzd)) == ("test_butchery", "offered", "20.00")
        assert services.install(only=["test_butchery"])[-1] != "Platform test AI key: made (not a real key) and offered to two test businesses"
        report = services.remove()
        assert "Platform test AI key: removed" in report
        with schema_context("public"):
            assert not Connection.objects.filter(label=services.PLATFORM_AI_LABEL).exists()
        assert not PlatformAIGrant.objects.exists()

    def test_remove_never_touches_a_real_business(self, db, demo_password, tenant_a):
        assert services.remove() == []
        assert Tenant.objects.filter(schema_name="tenant_a").exists()


@pytest.mark.django_db
def test_farmconnect_test_business(demo_password, settings, tmp_path, monkeypatch):
    """Task F.1: a seventh test business with made-up students in every step of the queue; no emails; files removed with it."""
    from apps.farmconnect import services as fc
    from apps.farmconnect.models import College, StudentProfile

    settings.MEDIA_ROOT = tmp_path / "media"
    queued = []
    monkeypatch.setattr(fc.transaction, "on_commit", lambda f, *a, **k: queued.append(f))
    report = services.install(actor_email="boss@platform.test", only=["test_farmconnect"])
    assert report[0] == "Nepal Student FarmConnect NZ (test): made" and queued == []  # no student emails
    tenant = Tenant.objects.get(schema_name="test_farmconnect")
    from apps.licensing.services import module_is_active

    assert tenant.industry == "student_community" and module_is_active("farmconnect", tenant)
    with schema_context("test_farmconnect"):
        assert College.objects.count() == 3
        statuses = sorted(StudentProfile.objects.values_list("status", flat=True))
        assert statuses == sorted(["approved"] * 8 + ["under_review", "under_review", "pending_documents", "pending_documents",
                                                     "expired", "suspended", "pending_email"])  # task F.5: six more verified students
        emails = sorted(StudentProfile.objects.values_list("user__email", flat=True))
        assert emails == sorted(f"student{n}@farmconnect-test.example.com" for n in range(1, 16))
        assert StudentProfile.objects.get(user__email="student10@farmconnect-test.example.com").status == "approved"
        assert StudentProfile.objects.values("college").distinct().count() == 3
        assert all(p.user.email.endswith(".example.com") for p in StudentProfile.objects.select_related("user"))
        assert not StudentProfile.objects.exclude(status="pending_email").filter(public_username__isnull=True).exists()
        # Task F.2: regions; availability for every verified student; an exam week and hours for the first two
        from apps.farmconnect.models import Availability, AvailabilityException, Region, WorkHoursRecord

        def student(n):  # student{n+1}@...
            return StudentProfile.objects.get(user__email=f"student{n + 1}@farmconnect-test.example.com")

        assert list(Region.objects.filter(work_region=True).values_list("name", flat=True)) == ["Tauranga", "Te Puke", "Katikati", "Matamata"]
        verified = set(StudentProfile.objects.filter(status="approved").values_list("pk", flat=True))
        assert set(Availability.objects.values_list("student", flat=True)) == verified and Availability.objects.count() == 19
        first_two = {student(0).pk, student(1).pk}
        assert set(AvailabilityException.objects.values_list("student", flat=True)) == first_two
        assert set(WorkHoursRecord.objects.values_list("student", flat=True)) == first_two
        # 21 recent entries, plus 3 days a week 4 to 6 weeks ago for each of the two (task F.8a)
        assert WorkHoursRecord.objects.count() == 21 + 18 and WorkHoursRecord.objects.filter(flagged=True).count() == 2  # one each
        assert not WorkHoursRecord.objects.filter(actual_hours__isnull=True).exists()
        assert StudentProfile.objects.filter(status="approved", desired_weekly_hours__isnull=False, preferred_region__isnull=False).count() == 8
        # Task F.3: a trip-only region, routes, farms, jobs and applications in several steps
        from apps.farmconnect import jobs as jb
        from apps.farmconnect.models import ApplicationEvent, Farm, Job, JobApplication, Route

        assert list(Region.objects.filter(work_region=False).values_list("name", flat=True)) == ["Auckland"]
        assert [str(r) for r in Route.objects.all()] == ["Auckland to Tauranga", "Auckland to Te Puke"]
        assert sorted(Farm.objects.values_list("status", flat=True)) == ["draft", "published", "published", "published"]
        assert not Farm.objects.exclude(contact_phone="").exists()  # no phone numbers: they could belong to real people
        assert sorted(Job.objects.values_list("status", flat=True)) == ["closed", "draft", "published", "published", "published", "published"]
        assert jb.open_jobs().count() == 4 and Job.objects.filter(status="published", verified_only=False).count() == 2
        assert sorted(JobApplication.objects.values_list("status", flat=True)) == [
            "accepted", "accepted", "applied", "applied", "shortlisted", "shortlisted", "shortlisted", "withdrawn"]
        accepted = JobApplication.objects.get(status="accepted", student=student(0))
        assert list(accepted.events.values_list("to_status", flat=True)) == ["applied", "under_review", "accepted"]
        assert JobApplication.objects.get(status="applied", student=student(2)).student.status == "under_review"
        assert JobApplication.objects.get(status="accepted", student=student(11)).student_was_verified is True
        assert set(JobApplication.objects.filter(student__in=[student(n) for n in range(9, 13)]).values_list("status", flat=True)) == {
            "applied", "shortlisted", "accepted"}
        assert ApplicationEvent.objects.count() == 16  # 3 + 2 + 2 + 1, and 1 + 2 + 3 + 2 for the new students
        # Task F.4: an approved driver with a checked car (WoF due in 20 days), and a driver and car waiting for a check
        from apps.farmconnect import drivers as dv
        from apps.farmconnect.models import DriverProfile, StudentDocument, Vehicle

        first, second = student(0), student(1)
        driver = DriverProfile.objects.get(student=first)
        assert driver.status == "approved" and dv.can_publish_trips(driver) and dv.licence_number(driver) == "ZZ000001"
        car = Vehicle.objects.get(driver=driver)
        assert car.status == "approved" and dv.registration(car) == "TEST01" and car.wof_expires == timezone.localdate() + timedelta(days=20)
        waiting = DriverProfile.objects.get(student=second)
        assert waiting.status == "under_review" and Vehicle.objects.get(driver=waiting).status == "under_review"
        assert not dv.can_publish_trips(waiting)
        third = DriverProfile.objects.get(student=student(9))  # task F.5: a second approved driver
        assert third.status == "approved" and dv.can_publish_trips(third) and dv.licence_number(third) == "ZZ000010"
        assert dv.registration(Vehicle.objects.get(driver=third)) == "TEST10"
        assert StudentDocument.objects.filter(kind="driver_licence").count() == 3
        assert DriverProfile.objects.count() == 3 and first.status == second.status == "approved"  # student accounts untouched
        assert WorkHoursRecord.objects.filter(job=accepted.job, student=accepted.student).count() == 1
        # Task F.5: the full picture of rides
        from apps.farmconnect import trips as tp
        from apps.farmconnect.models import Booking, Trip

        def ride(driver_n, destination, status):
            return Trip.objects.get(driver__student=student(driver_n), destination__name=destination, status=status)

        def seats(trip):
            return sorted((b.passenger.user.email.split("@")[0], b.seats, b.status, b.payment_status) for b in trip.bookings.all())

        assert Trip.objects.count() == 6 + 7 and sorted(Trip.objects.values_list("status", flat=True)) == [
            "cancelled"] + ["completed"] * 8 + ["published"] * 4  # 7 history rides for the dashboards (task F.8a)
        full = Trip.objects.get(driver__student=student(0), destination__name="Te Puke", origin__name="Auckland")
        assert full.status == "published" and full.share_per_seat == Decimal("25") and full.job is not None and tp.seats_left(full) == 0
        assert seats(full) == [("student10", 1, "accepted", "not_paid"), ("student2", 2, "accepted", "not_paid")]
        assert Booking.objects.get(trip=full, seats=2).total == Decimal("50")
        free = ride(9, "Katikati", "published")
        assert free.share_per_seat is None and free.job.farm.region.name == "Katikati"
        assert seats(free) == [("student11", 1, "accepted", "not_needed"), ("student12", 1, "pending", "not_needed"),
                               ("student13", 1, "pending", "not_needed")]
        empty = Trip.objects.get(origin__name="Tauranga")
        assert empty.share_per_seat is None and empty.bookings.count() == 0
        soon = Trip.objects.get(driver__student=student(9), destination__name="Te Puke")
        assert timezone.now() < soon.departs_at <= timezone.now() + timedelta(hours=8) and soon.job is not None
        late = Booking.objects.get(trip=soon, status="cancelled")
        assert (late.passenger, late.cancelled_by, late.late_cancel) == (student(13), "passenger", True)
        assert Booking.objects.get(trip=soon, status="accepted").passenger == student(14)
        cancelled = ride(0, "Tauranga", "cancelled")
        assert cancelled.cancel_reason == data.TRIP_CANCEL_REASON and cancelled.departs_at > timezone.now()
        assert {(b.status, b.cancelled_by, b.cancel_reason) for b in cancelled.bookings.all()} == {("cancelled", "driver", data.TRIP_CANCEL_REASON)}
        assert cancelled.bookings.count() == 2
        past = ride(0, "Tauranga", "completed")
        assert past.departs_at < timezone.now() and past.completed_at is not None
        assert seats(past) == [("student10", 1, "completed", "not_paid"), ("student11", 1, "no_show", "not_paid"),
                               ("student2", 1, "completed", "paid")]
        assert Booking.objects.get(trip=past, payment_status="paid").payment_method == "bank_transfer"
        assert Trip.objects.exclude(job=None).count() == 3
        assert not Booking.objects.filter(passenger__status__in=["under_review", "suspended", "pending_email"]).exists()
        # Task F.8a: history spread over past weeks, so the dashboards have shape
        from apps.farmconnect import dashboard as dash
        from apps.farmconnect.availability import week_start

        history = Trip.objects.filter(notes="Made-up past ride for the dashboard.")
        assert history.count() == len(data.HISTORY_TRIPS) and not history.filter(origin__name="Tauranga").exists()
        assert all(timezone.localtime(t.departs_at).weekday() == 5 and t.departs_at < timezone.now() for t in history)
        assert len({week_start(timezone.localtime(t.departs_at).date()) for t in history}) == 7
        assert Booking.objects.filter(trip__in=history).count() == 15
        assert not Booking.objects.filter(trip__in=history, trip__share_per_seat=None).exclude(payment_status="not_needed").exists()
        joined = [timezone.localtime(p.created_at).date() for p in StudentProfile.objects.all()]
        assert len({week_start(d) for d in joined}) >= 9 and max(joined) <= timezone.localdate()
        assert all(p.verified_at > p.created_at for p in StudentProfile.objects.exclude(verified_at=None))
        assert len({week_start(timezone.localtime(a.applied_at).date()) for a in JobApplication.objects.all()}) == 8
        staff = dash.staff_dashboard(12)
        assert sum(staff["students"]["joined_per_week"]) == 15 and sum(staff["rides"]["trips_per_week"]["completed"]) == 8
        assert staff["rides"]["fill_rate_percent"] is not None and staff["drivers"]["can_offer_rides"] == 2
        assert sum(1 for v in staff["hours"]["actual_per_week"] if v != "0.00") == 6
    folder = tmp_path / "media" / "test_farmconnect" / "farmconnect"
    assert len(list(folder.iterdir())) == 16  # one test picture each for the 13 who uploaded a student ID, and three licence photos
    services.remove(actor_email="boss@platform.test")
    assert not (tmp_path / "media" / "test_farmconnect").exists()
