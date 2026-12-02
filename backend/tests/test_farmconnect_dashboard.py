"""
FarmConnect task F.8a: the staff dashboard and each student's (and driver's) own dashboard.

- Counts and sums only: never names, phone numbers, emails, usernames, licence numbers or plates.
- Weeks start on Monday in New Zealand time: a ride at 00:30 on Monday in Auckland (still Sunday in UTC) is in the
  new week, and a ride at 23:30 on Sunday in Auckland is in the week before.
- Staff need FarmConnect - View; a student sees only their own numbers (email checked first).

tenant_b gets the farmconnect module (fixtures from test_farmconnect_accounts.py).
"""
import json
from datetime import datetime, time, timedelta
from decimal import Decimal

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from django_tenants.utils import schema_context

from apps.farmconnect import dashboard as dash
from apps.farmconnect import jobs as jb
from apps.farmconnect.availability import week_start
from apps.farmconnect.models import Booking, DriverProfile, JobApplication, StudentDocument, StudentProfile, Trip, Vehicle, WorkHoursRecord
from apps.licensing import services as licensing
from tests.conftest import make_user
from tests.test_farmconnect_accounts import checker, fc, private_media  # noqa: F401 (fixtures)
from tests.test_farmconnect_drivers import approved_driver, driver_emails  # noqa: F401 (fixtures)
from tests.test_farmconnect_jobs import boss, make_farm, make_job, region, staff, student_in, verified, viewer  # noqa: F401 (fixtures)
from tests.test_farmconnect_trips import another_student, own_phone, places, ride_emails  # noqa: F401 (fixtures)
from tests.test_rbac import api_client, give_role

S = StudentProfile.Status
T = Trip.Status
B = Booking.Status
P = Booking.Payment
URL = "/api/farmconnect/staff/dashboard/"
ME = "/api/farmconnect/me/dashboard/"


def monday() -> datetime.date:
    return week_start(timezone.localdate())


def at(day, hour: int, minute: int = 0) -> datetime:
    """A New Zealand clock time on `day`."""
    return timezone.make_aware(datetime.combine(day, time(hour, minute)))


def trip(driver, places, when, *, seats=4, status=T.PUBLISHED, share="25") -> Trip:
    with schema_context("tenant_b"):
        return Trip.objects.create(driver=driver["driver"], vehicle=driver["vehicle"], origin=places["auckland"],
                                   destination=places["te_puke"], pickup="Library", dropoff="Farm gate", departs_at=when,
                                   seats_offered=seats, share_per_seat=Decimal(share) if share else None, status=status)


def book(ride, profile, *, seats=1, status=B.ACCEPTED, payment=P.NOT_PAID, late=False) -> Booking:
    with schema_context("tenant_b"):
        price = ride.share_per_seat
        return Booking.objects.create(trip=ride, passenger=profile, seats=seats, status=status, share_per_seat=price,
                                      total=price * seats if price is not None else None,
                                      payment_status=payment if price is not None else P.NOT_NEEDED, late_cancel=late)


@pytest.fixture
def driver(verified, checker):
    """Sita: an approved driver with a checked car (4 passenger seats)."""
    profile, client = verified
    own_phone(profile)
    driver, vehicle = approved_driver(profile, checker)
    return {"profile": profile, "client": client, "driver": driver, "vehicle": vehicle}


@pytest.fixture
def riders(fc, client_for):
    """Hari and Mina: verified passengers; Ram: still being checked."""
    return {"hari": another_student(fc, client_for, "hari@example.com"),
            "mina": another_student(fc, client_for, "mina@example.com"),
            "ram": another_student(fc, client_for, "ram@example.com", S.UNDER_REVIEW)}


@pytest.fixture
def picture(driver, riders, places, region):
    """
    Four weeks with known numbers:
    - last week, Sunday 23:30 NZ: a completed ride (4 seats), Hari came with 2 seats and paid, Mina did not come (1 seat)
    - this week, Monday 00:30 NZ (still Sunday in UTC): an open ride (4 seats), Mina accepted (1), Hari waiting (1),
      and a third student's late cancel
    - this week, Monday 08:00: a cancelled ride (2 seats) with a cancelled booking
    - ten weeks ago: a completed ride, outside the four weeks
    """
    hari, mina = riders["hari"]["profile"], riders["mina"]["profile"]
    sunday = monday() - timedelta(days=1)
    done = trip(driver, places, at(sunday, 23, 30), status=T.COMPLETED)
    book(done, hari, seats=2, status=B.COMPLETED, payment=P.PAID)
    book(done, mina, status=B.NO_SHOW)
    open_ride = trip(driver, places, at(monday(), 0, 30))
    book(open_ride, mina)
    book(open_ride, hari, status=B.PENDING)
    book(open_ride, riders["ram"]["profile"], status=B.CANCELLED, late=True)
    cancelled = trip(driver, places, at(monday(), 8), seats=2, status=T.CANCELLED)
    book(cancelled, hari, status=B.CANCELLED)
    trip(driver, places, at(monday() - timedelta(weeks=10), 7), status=T.COMPLETED)
    with schema_context("tenant_b"):
        # Hari joined last Sunday at 23:30 NZ time and was verified on Monday at 00:30 (this week)
        StudentProfile.objects.filter(pk=hari.pk).update(created_at=at(sunday, 23, 30), verified_at=at(monday(), 0, 30))
        WorkHoursRecord.objects.create(student=hari, date=sunday, scheduled_hours=Decimal("8"), actual_hours=Decimal("7.5"))
        WorkHoursRecord.objects.create(student=hari, date=monday(), scheduled_hours=Decimal("4"))
        Vehicle.objects.filter(pk=driver["vehicle"].pk).update(wof_expires=timezone.localdate() + timedelta(days=5))
        StudentDocument.objects.filter(student=mina, kind=StudentDocument.Kind.STUDENT_ID).update(
            expires_on=timezone.localdate() + timedelta(days=10))
        # not counted as "student ID expiring": Sita's driver licence photo (expiring too) and Hari's ID that already expired
        StudentDocument.objects.filter(student=driver["profile"], kind=StudentDocument.Kind.DRIVER_LICENCE).update(
            expires_on=timezone.localdate() + timedelta(days=12))
        StudentDocument.objects.filter(student=hari, kind=StudentDocument.Kind.STUDENT_ID).update(
            expires_on=timezone.localdate() - timedelta(days=1))
        # a second checked car whose registration (not WoF) runs out soon
        Vehicle.objects.create(driver=driver["driver"], make="Mazda", model="Demio", year=2012, colour="Red", passenger_seats=3,
                               rego_expires=timezone.localdate() + timedelta(days=7), wof_expires=timezone.localdate() + timedelta(days=300),
                               insured=True, status=Vehicle.Status.APPROVED)
        job = make_job(make_farm(region))
        jb.apply(StudentProfile.objects.get(pk=hari.pk), job, "")
    return {"done": done, "open": open_ride}


@pytest.mark.django_db
class TestStaffDashboard:
    def test_exact_numbers_in_new_zealand_weeks(self, picture, viewer):
        response = viewer.get(URL + "?weeks=4")
        assert response.status_code == 200
        body = response.json()
        weeks = [(monday() - timedelta(weeks=n)).isoformat() for n in (3, 2, 1, 0)]
        assert body["weeks"] == weeks
        rides = body["rides"]
        assert rides["trips_per_week"] == {"published": [0, 0, 0, 1], "cancelled": [0, 0, 0, 1], "completed": [0, 0, 1, 0]}
        assert rides["seats_offered_per_week"] == [0, 0, 4, 4]  # the cancelled ride's seats are not offered
        assert rides["seats_booked_per_week"] == [0, 0, 3, 1]  # completed 2 + did not come 1; accepted 1
        assert rides["fill_rate_percent"] == 75  # 3 of 4 seats on the one completed ride in the weeks
        assert rides["bookings_by_status"] == {"pending": 1, "accepted": 1, "rejected": 0, "cancelled": 2, "completed": 1, "no_show": 1}
        assert (rides["no_shows"], rides["late_cancels"]) == (1, 1)
        assert rides["top_routes"] == [{"from": "Auckland", "to": "Te Puke", "trips": 2}]
        assert rides["payments"] == {"not_needed": 0, "not_paid": 2, "paid": 1}
        students = body["students"]
        assert students["by_status"] == {"pending_email": 0, "pending_documents": 0, "under_review": 1, "approved": 3, "rejected": 0,
                                         "suspended": 0, "expired": 0, "closed": 0}
        assert students["joined_per_week"] == [0, 0, 1, 3]  # Hari last Sunday 23:30 NZ; Sita, Mina and Ram this week
        assert students["verified_per_week"] == [0, 0, 0, 3]
        assert (students["ids_waiting"], students["ids_expiring_30_days"]) == (1, 1)
        drivers = body["drivers"]
        assert drivers["by_status"]["approved"] == 1 and sum(drivers["by_status"].values()) == 1
        assert drivers["cars_by_status"] == {"under_review": 0, "approved": 2, "rejected": 0, "expired": 0, "retired": 0}
        assert (drivers["licences_expiring_30_days"], drivers["cars_rego_or_wof_expiring_30_days"], drivers["can_offer_rides"]) == (0, 2, 1)
        assert body["jobs"] == {"open": 1, "applications_by_status": {"applied": 1, "under_review": 0, "shortlisted": 0, "accepted": 0,
                                                                        "rejected": 0, "withdrawn": 0, "completed": 0},
                                "applications_per_week": [0, 0, 0, 1]}
        assert body["hours"] == {"scheduled_per_week": ["0.00", "0.00", "8.00", "4.00"], "actual_per_week": ["0.00", "0.00", "7.50", "0.00"]}
        assert body["as_of"].endswith(("+13:00", "+12:00"))  # New Zealand time

    def test_new_zealand_monday_is_still_sunday_in_utc(self, picture):
        # the test's premise: 00:30 Monday in Auckland is a Sunday in UTC, so bucketing by the UTC date would be wrong
        leaves = picture["open"].departs_at
        assert leaves.astimezone(timezone.get_fixed_timezone(0)).weekday() == 6 and timezone.localtime(leaves).weekday() == 0
        weeks = dash.week_list(2)
        assert dash.per_week(weeks, [leaves]) == [0, 1]
        assert dash.per_week(weeks, [leaves - timedelta(hours=1)]) == [1, 0]  # 23:30 on Sunday
        assert dash.per_week(weeks, [leaves - timedelta(weeks=2)]) == [0, 0]  # before the weeks
        assert dash.per_week(weeks, [leaves + timedelta(weeks=1)]) == [0, 0]  # after the weeks
        assert dash.per_week(weeks, [None, leaves]) == [0, 1]
        assert dash.per_week(weeks, [leaves, leaves], [Decimal("2.5"), None]) == [0, Decimal("2.5")]

    def test_weeks_choice(self, fc, viewer):
        assert len(viewer.get(URL).json()["weeks"]) == 12
        assert len(viewer.get(URL + "?weeks=26").json()["weeks"]) == 26
        assert len(viewer.get(URL + "?weeks=4").json()["weeks"]) == 4
        for bad in ("3", "27", "abc", "-5", "4.5"):
            response = viewer.get(URL + f"?weeks={bad}")
            assert response.status_code == 400 and "4 to 26" in response.json()["detail"]
        assert dash.week_list(3)[-1] == monday() and dash.week_list(3)[0] == monday() - timedelta(weeks=2)

    def test_top_routes_most_trips_first(self, driver, places, viewer):
        for hour in (6, 7):
            trip(driver, places, at(monday(), hour))
        with schema_context("tenant_b"):
            Trip.objects.create(driver=driver["driver"], vehicle=driver["vehicle"], origin=places["auckland"], destination=places["tauranga"],
                                pickup="x", dropoff="y", departs_at=at(monday(), 8), seats_offered=2, status=T.PUBLISHED)
        assert viewer.get(URL).json()["rides"]["top_routes"] == [{"from": "Auckland", "to": "Te Puke", "trips": 2},
                                                                 {"from": "Auckland", "to": "Tauranga", "trips": 1}]

    def test_only_drivers_ready_to_drive_count(self, driver, riders, checker, viewer):
        approved_driver(riders["mina"]["profile"], checker, with_car=False)  # approved, but no checked car
        drivers = viewer.get(URL).json()["drivers"]
        assert drivers["by_status"]["approved"] == 2 and drivers["can_offer_rides"] == 1

    def test_fill_rate_is_empty_without_completed_rides(self, driver, places, viewer):
        trip(driver, places, at(monday(), 9))
        assert viewer.get(URL).json()["rides"]["fill_rate_percent"] is None

    def test_no_people_details(self, picture, viewer, driver, riders):
        text = json.dumps(viewer.get(URL).json())
        with schema_context("tenant_b"):
            people = list(StudentProfile.objects.select_related("user"))
        for profile in people:
            for private in (profile.first_name, profile.last_name, profile.nz_mobile, profile.user.email, profile.public_username or "x" * 9):
                assert private not in text
        for secret in ("AB123456", "ABC123", "Library", "Farm gate"):
            assert secret not in text

    def test_who_may_see_it(self, picture, viewer, staff, driver, fc, client_for):
        assert staff.get(URL).status_code == 200  # FarmConnect - View and Edit
        assert driver["client"].get(URL).status_code == 403  # a student
        assert client_for(fc).get(URL).status_code in (401, 403)  # not logged in

    def test_staff_without_view_cannot_see_it(self, fc, client_for):
        make_user("tenant_b", "plain@b.test")
        assert api_client(client_for, fc, "plain@b.test").get(URL).status_code == 403  # no FarmConnect - View

    def test_another_business_sees_only_its_own(self, picture, tenant_a, client_for):
        licensing.set_entitlements(tenant_a, licensing.active_modules(tenant_a) - licensing.CORE_MODULES | {"farmconnect"})
        licensing.set_module_enabled(tenant_a, "farmconnect", True)
        user = make_user("tenant_a", "boss-a@a.test")
        give_role("tenant_a", user, "business_owner")
        body = api_client(client_for, tenant_a, "boss-a@a.test").get(URL).json()
        assert sum(body["students"]["by_status"].values()) == 0 and sum(body["rides"]["bookings_by_status"].values()) == 0
        assert body["rides"]["top_routes"] == [] and body["drivers"]["can_offer_rides"] == 0

    def test_query_count_does_not_grow_with_data(self, picture, driver, riders, places, viewer):
        with CaptureQueriesContext(connection) as first:
            viewer.get(URL)
        for n in range(5):
            ride = trip(driver, places, at(monday() - timedelta(weeks=1), 9 + n), status=T.COMPLETED)
            book(ride, riders["hari"]["profile"], status=B.COMPLETED)
        with CaptureQueriesContext(connection) as second:
            viewer.get(URL)
        assert len(second) == len(first) and len(first) < 60  # login and permission checks included


@pytest.mark.django_db
class TestMyDashboard:
    def test_a_passenger_sees_their_own_numbers(self, picture, driver, riders, places):
        hari = riders["hari"]
        ahead = trip(driver, places, timezone.now() + timedelta(days=2))
        book(ahead, hari["profile"])  # upcoming
        waiting = trip(driver, places, timezone.now() + timedelta(days=3))
        book(waiting, hari["profile"], status=B.PENDING)  # a second request waiting (the one on the open ride may have left)
        late = trip(driver, places, timezone.now() + timedelta(days=4))
        book(late, hari["profile"], status=B.CANCELLED, late=True)
        with schema_context("tenant_b"):
            StudentProfile.objects.filter(pk=hari["profile"].pk).update(desired_weekly_hours=Decimal("20"))
        body = hari["client"].get(ME).json()
        mine = body["student"]
        assert len(body["weeks"]) == 12 and body["weeks"][-1] == monday().isoformat()
        assert mine["status"] == "approved" and mine["desired_weekly_hours"] == "20.00" and mine["available_hours_per_week"] == "0.00"
        assert mine["hours"]["scheduled_per_week"][-2:] == ["8.00", "4.00"] and mine["hours"]["actual_per_week"][-2:] == ["7.50", "0.00"]
        assert mine["applications_by_status"]["applied"] == 1 and sum(mine["applications_by_status"].values()) == 1
        open_waiting = 1 if picture["open"].departs_at > timezone.now() else 0  # Monday 00:30 may already be past
        assert mine["rides"] == {"upcoming": 1, "completed": 1, "no_shows": 0, "late_cancels": 1, "waiting": 1 + open_waiting}
        assert body["driver"] is None

    def test_a_driver_sees_their_driving(self, picture, driver, places):
        trip(driver, places, timezone.now() + timedelta(days=2))  # an upcoming ride with no bookings yet
        body = driver["client"].get(ME).json()
        mine = body["driver"]
        open_upcoming = 1 if picture["open"].departs_at > timezone.now() else 0
        assert mine["status"] == "approved" and mine["can_publish_trips"] is True
        assert mine["trips"] == {"upcoming": 1 + open_upcoming, "completed": 2, "cancelled": 1}
        assert mine["trips_per_week"] == [0, 1] + [0] * 8 + [1, 0]  # ten weeks ago and last Sunday, in the last 12 weeks
        assert (mine["seats_offered_total"], mine["seats_filled_total"], mine["passengers_carried"]) == (8, 3, 2)
        assert mine["fill_rate_percent"] == 38  # 3 of 8 seats over both completed rides
        assert mine["payments"] == {"paid": 1, "not_paid": 2} and mine["shares_paid_total"] == "50.00"
        assert mine["next_expiry"] == {"what": "wof", "date": (timezone.localdate() + timedelta(days=5)).isoformat(), "days": 5}  # before the rego in 7
        assert body["student"]["rides"] == {"upcoming": 0, "completed": 0, "no_shows": 0, "late_cancels": 0, "waiting": 0}

    def test_driver_without_completed_rides(self, driver):
        mine = driver["client"].get(ME).json()["driver"]
        assert mine["fill_rate_percent"] is None and mine["trips"] == {"upcoming": 0, "completed": 0, "cancelled": 0}
        assert mine["shares_paid_total"] == "0.00" and mine["next_expiry"]["what"] == "wof"

    def test_next_expiry_picks_the_soonest_and_ignores_retired_cars(self, driver):
        with schema_context("tenant_b"):
            Vehicle.objects.filter(pk=driver["vehicle"].pk).update(status=Vehicle.Status.RETIRED)
            DriverProfile.objects.filter(pk=driver["driver"].pk).update(licence_expires=timezone.localdate() + timedelta(days=9))
        assert driver["client"].get(ME).json()["driver"]["next_expiry"]["what"] == "licence"
        with schema_context("tenant_b"):
            DriverProfile.objects.filter(pk=driver["driver"].pk).update(licence_expires=None)
        assert driver["client"].get(ME).json()["driver"]["next_expiry"] is None

    def test_only_own_numbers_and_no_people_details(self, picture, riders):
        mina = riders["mina"]
        body = mina["client"].get(ME).json()
        assert body["student"]["rides"]["no_shows"] == 1 and body["student"]["applications_by_status"]["applied"] == 0
        text = json.dumps(body)
        with schema_context("tenant_b"):
            people = list(StudentProfile.objects.select_related("user"))
        for profile in people:
            for private in (profile.first_name, profile.last_name, profile.nz_mobile, profile.user.email):
                assert private not in text

    def test_who_may_see_it(self, fc, client_for, viewer):
        student_in(S.PENDING_EMAIL, "new@example.com")
        assert viewer.get(ME).status_code == 403  # staff without a student account
        assert client_for(fc).get(ME).status_code in (401, 403)  # not logged in
        response = api_client(client_for, fc, "new@example.com").get(ME)  # email not checked yet
        assert response.status_code == 403 and response.json()["detail"] == "Check your email first."


@pytest.mark.django_db
def test_application_counts_use_their_own_statuses(picture, viewer):
    with schema_context("tenant_b"):
        JobApplication.objects.update(status=JobApplication.Status.SHORTLISTED)
    assert viewer.get(URL).json()["jobs"]["applications_by_status"]["shortlisted"] == 1
