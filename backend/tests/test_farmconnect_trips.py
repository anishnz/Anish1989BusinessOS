"""
FarmConnect task F.5: shared rides (carpools) and seat bookings.

- Only a driver who can offer rides (F.4) offers a ride, with one of their own current cars.
- Verified students ask for 1-3 seats; the driver accepts or turns it down. Accepting locks the
  trip row and never gives away more seats than offered.
- Anyone can cancel with a reason; an accepted seat cancelled within 12 hours is "late".
- After the ride the driver marks each passenger completed or did not come (for 7 days).
- Money is never handled: each booking records free, not paid or paid (and how).
- Phone numbers only between a passenger and their driver, while the seat is accepted, until 2
  days after the ride; never for staff or in the audit log; the number plate is never shown.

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

from apps.audit.models import AuditEvent
from apps.farmconnect import services, tasks
from apps.farmconnect import trips as tp
from apps.farmconnect.models import Booking, DriverProfile, Region, StudentProfile, Trip, Vehicle
from apps.licensing import services as licensing
from tests.conftest import make_user
from tests.test_farmconnect_accounts import PNG, checker, emails, fc, new_student, private_media, upload  # noqa: F401 (fixtures)
from tests.test_farmconnect_drivers import apply as become_driver
from tests.test_farmconnect_drivers import approved_driver, car, driver_emails  # noqa: F401 (fixtures)
from tests.test_farmconnect_jobs import boss, make_farm, make_job, region, staff, student_in, verified, viewer  # noqa: F401 (fixtures)
from tests.test_rbac import api_client, give_role

S = StudentProfile.Status
T = Trip.Status
B = Booking.Status
J = {"content_type": "application/json"}


@pytest.fixture(autouse=True)
def ride_emails(monkeypatch):
    sent = []
    monkeypatch.setattr(tasks.booking_email_task, "delay", lambda schema, pk, kind: sent.append((pk, kind)))
    monkeypatch.setattr(tp.transaction, "on_commit", lambda fn, *a, **k: fn())
    return sent


def nz(days: int, hour: int = 7, minute: int = 0) -> datetime:
    """A New Zealand clock time `days` from today."""
    return timezone.make_aware(datetime.combine(timezone.localdate() + timedelta(days=days), time(hour, minute)))


@pytest.fixture
def places(region):
    with schema_context("tenant_b"):
        return {"auckland": Region.objects.create(name="Auckland", work_region=False, sort_order=9),
                "te_puke": region, "tauranga": Region.objects.create(name="Tauranga", sort_order=2)}


@pytest.fixture
def driver(verified, checker):
    """Sita: an approved driver with a checked car (4 passenger seats)."""
    profile, client = verified
    driver, vehicle = approved_driver(profile, checker)
    return {"profile": profile, "client": client, "driver": driver, "vehicle": vehicle}


@pytest.fixture
def rider(fc, client_for):
    """Hari: another verified student, a passenger."""
    profile = own_phone(student_in(S.APPROVED, "hari@example.com"))
    return {"profile": profile, "client": api_client(client_for, fc, "hari@example.com")}


def ride_data(places, vehicle, **more) -> dict:
    return {"origin": places["auckland"].pk, "destination": places["te_puke"].pk, "pickup": "Library steps", "dropoff": "Farm gate",
            "departs_at": nz(3).isoformat(), "vehicle": str(vehicle.pk), "seats_offered": 3, "share_per_seat": "25", **more}


def offer(driver, places, **more) -> Trip:
    with schema_context("tenant_b"):
        return tp.publish_trip(StudentProfile.objects.get(pk=driver["profile"].pk), ride_data(places, driver["vehicle"], **more))


def ask(rider, trip, seats=1, note="I can bring snacks."):
    return rider["client"].post(f"/api/farmconnect/trips/{trip.pk}/bookings/", {"seats": seats, "note": note}, **J)


def accepted(driver, rider, trip, seats=1) -> Booking:
    booking_id = ask(rider, trip, seats).json()["id"]
    response = driver["client"].post(f"/api/farmconnect/me/trip-bookings/{booking_id}/decision/", {"accept": True}, **J)
    assert response.status_code == 200
    return fetch(Booking, booking_id)


def fetch(model, pk):
    with schema_context("tenant_b"):
        return model.objects.get(pk=pk)


def move_trip(trip, **values):
    with schema_context("tenant_b"):
        Trip.objects.filter(pk=trip.pk).update(**values)


def mobile(profile) -> str:
    return fetch(StudentProfile, profile.pk).nz_mobile


PHONES = iter(f"+6421555{n:04d}" for n in range(300, 9999))


def own_phone(profile) -> StudentProfile:
    """Test students all sign up with the same mobile; give each one their own so the right number is checked."""
    with schema_context("tenant_b"):
        StudentProfile.objects.filter(pk=profile.pk).update(nz_mobile=next(PHONES))
        return StudentProfile.objects.get(pk=profile.pk)


def another_student(fc, client_for, email, status=S.APPROVED):
    profile = own_phone(student_in(status, email))
    return {"profile": profile, "client": api_client(client_for, fc, email)}


# ---------------------------------------------------------------------------
# Offering a ride
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestOffering:
    def test_offer_a_ride_in_new_zealand_time(self, driver, places):
        data = ride_data(places, driver["vehicle"], departs_at=f"{(timezone.localdate() + timedelta(days=3)).isoformat()}T07:00")
        response = driver["client"].post("/api/farmconnect/me/trips/", data, **J)
        assert response.status_code == 201
        body = response.json()
        assert body["status"] == T.PUBLISHED and body["seats_left"] == 3 and body["share_per_seat"] == "25.00" and body["free"] is False
        assert body["origin_name"] == "Auckland" and body["destination_name"] == "Te Puke" and body["is_mine"] is True
        leaves = datetime.fromisoformat(body["departs_at"])
        assert (leaves.hour, leaves.minute) == (7, 0) and leaves.utcoffset() in (timedelta(hours=12), timedelta(hours=13))
        trip = fetch(Trip, body["id"])
        assert trip.departs_at == nz(3) and trip.published_at is not None
        assert body["car"] == {"make": "Toyota", "model": "Corolla", "colour": "Silver"}
        assert "ABC123" not in json.dumps(body) and "registration" not in json.dumps(body)
        with schema_context("tenant_b"):
            event = AuditEvent.objects.get(action="farmconnect.trip_publish")
            assert event.metadata == {"seats": 3, "free": False}

    def test_only_drivers_who_can_offer_rides(self, verified, checker, places, rider):
        profile, client = verified
        assert client.get("/api/farmconnect/me/trips/").status_code == 403  # not a driver yet
        become_driver(profile)
        with schema_context("tenant_b"):
            vehicle = Vehicle.objects.create(driver=DriverProfile.objects.get(student=profile), make="Mazda", model="Demio", year=2014,
                                             colour="Red", passenger_seats=4, rego_expires=nz(200).date(), wof_expires=nz(200).date(),
                                             insured=True, status=Vehicle.Status.APPROVED)
        response = client.post("/api/farmconnect/me/trips/", ride_data(places, vehicle), **J)
        assert response.status_code == 403 and "cannot offer rides yet" in response.json()["detail"]
        assert "A photo of the licence is needed." in response.json()["detail"]
        assert rider["client"].get("/api/farmconnect/me/trips/").json()["detail"] == "Become a driver first (Driving page)."
        with schema_context("tenant_b"):
            assert not Trip.objects.exists()

    def test_a_suspended_driver_cannot_offer(self, driver, places, checker):
        with schema_context("tenant_b"):
            from apps.farmconnect import drivers as dv

            dv.suspend(DriverProfile.objects.get(pk=driver["driver"].pk), "Checking a complaint.", actor=checker)
        response = driver["client"].post("/api/farmconnect/me/trips/", ride_data(places, driver["vehicle"]), **J)
        assert response.status_code == 403 and "The driver account is suspended." in response.json()["detail"]

    def test_the_car_must_be_your_own_and_current(self, driver, places, fc, client_for, checker):
        other = another_student(fc, client_for, "ram@example.com")
        _, other_car = approved_driver(other["profile"], checker)
        response = driver["client"].post("/api/farmconnect/me/trips/", ride_data(places, other_car), **J)
        assert response.status_code == 400 and "vehicle" in response.json()["fields"]
        with schema_context("tenant_b"):
            Vehicle.objects.filter(pk=driver["vehicle"].pk).update(wof_expires=timezone.localdate() - timedelta(days=1))
        assert driver["client"].post("/api/farmconnect/me/trips/", ride_data(places, driver["vehicle"]), **J).status_code == 403
        with schema_context("tenant_b"):  # a second checked car, while the first is still current: a car under review is refused
            Vehicle.objects.filter(pk=driver["vehicle"].pk).update(wof_expires=timezone.localdate() + timedelta(days=50))
            waiting = Vehicle.objects.create(driver=driver["driver"], make="Mazda", model="Demio", year=2014, colour="Red",
                                             passenger_seats=4, rego_expires=nz(200).date(), wof_expires=nz(200).date(), insured=True)
        response = driver["client"].post("/api/farmconnect/me/trips/", ride_data(places, waiting), **J)
        assert response.status_code == 400 and "vehicle" in response.json()["fields"]

    @pytest.mark.parametrize("seats, ok", [(4, True), (5, False), (0, False), ("two", False), (True, False)])
    def test_seats_up_to_the_car(self, driver, places, seats, ok):
        response = driver["client"].post("/api/farmconnect/me/trips/", ride_data(places, driver["vehicle"], seats_offered=seats), **J)
        assert response.status_code == (201 if ok else 400)
        if not ok:
            assert "seats_offered" in response.json()["fields"]

    @pytest.mark.parametrize("change, field", [
        ({"departs_at": "yesterday"}, "departs_at"),
        ({"returns_at": "later"}, "returns_at"),
        ({"origin": "te_puke"}, "destination"),
        ({"origin": None}, "origin"),
        ({"destination": "x"}, "destination"),
        ({"pickup": ""}, "pickup"),
        ({"dropoff": "x" * 201}, "dropoff"),
        ({"notes": "x" * 501}, "notes"),
    ])
    def test_bad_values(self, driver, places, change, field):
        data = ride_data(places, driver["vehicle"])
        for key, value in change.items():
            data[key] = places[value].pk if value in places else value
        response = driver["client"].post("/api/farmconnect/me/trips/", data, **J)
        assert response.status_code == 400 and field in response.json()["fields"]

    def test_time_window(self, driver, places):
        post = lambda **more: driver["client"].post("/api/farmconnect/me/trips/", ride_data(places, driver["vehicle"], **more), **J)  # noqa: E731
        assert "departs_at" in post(departs_at=(timezone.now() - timedelta(minutes=5)).isoformat()).json()["fields"]
        assert "departs_at" in post(departs_at=(timezone.now() + timedelta(days=60, minutes=5)).isoformat()).json()["fields"]
        assert post(departs_at=(timezone.now() + timedelta(days=59, hours=23)).isoformat()).status_code == 201
        assert "returns_at" in post(returns_at=nz(3, 6).isoformat()).json()["fields"]  # before leaving
        assert "returns_at" in post(returns_at=nz(3).isoformat()).json()["fields"]  # not after leaving
        assert "returns_at" in post(returns_at=(nz(3) + timedelta(days=3, minutes=1)).isoformat()).json()["fields"]
        response = post(returns_at=(nz(3) + timedelta(days=3)).isoformat())
        assert response.status_code == 201 and datetime.fromisoformat(response.json()["returns_at"]) == nz(6)

    @pytest.mark.parametrize("share, stored", [("", None), (None, None), ("free", None), ("25", Decimal("25.00")),
                                               ("0.01", Decimal("0.01")), ("200", Decimal("200.00")), ("12.5", Decimal("12.50"))])
    def test_free_or_a_share(self, driver, places, share, stored):
        response = driver["client"].post("/api/farmconnect/me/trips/", ride_data(places, driver["vehicle"], share_per_seat=share), **J)
        assert response.status_code == 201
        assert fetch(Trip, response.json()["id"]).share_per_seat == stored
        assert response.json()["free"] is (stored is None)

    @pytest.mark.parametrize("share", ["0", "-5", "200.01", "25.555", "abc", "NaN", "Infinity"])
    def test_bad_shares(self, driver, places, share):
        response = driver["client"].post("/api/farmconnect/me/trips/", ride_data(places, driver["vehicle"], share_per_seat=share), **J)
        assert response.status_code == 400 and "share_per_seat" in response.json()["fields"]

    def test_at_most_ten_open_rides(self, driver, places):
        for n in range(tp.MAX_FUTURE_TRIPS):
            offer(driver, places, departs_at=nz(n + 1).isoformat())
        response = driver["client"].post("/api/farmconnect/me/trips/", ride_data(places, driver["vehicle"]), **J)
        assert response.status_code == 400 and "up to 10 open rides" in response.json()["detail"]
        with schema_context("tenant_b"):  # a ride that has left does not count
            first = Trip.objects.order_by("departs_at").first()
            Trip.objects.filter(pk=first.pk).update(departs_at=timezone.now() - timedelta(hours=1))
        assert driver["client"].post("/api/farmconnect/me/trips/", ride_data(places, driver["vehicle"]), **J).status_code == 201

    def test_link_to_an_open_farm_job(self, driver, places):
        farm = make_farm(places["te_puke"])
        job = make_job(farm)
        draft = make_job(farm, publish=False, title="Later job")
        response = driver["client"].post("/api/farmconnect/me/trips/", ride_data(places, driver["vehicle"], job=str(job.pk)), **J)
        assert response.status_code == 201 and response.json()["job"] == {"id": str(job.pk), "title": job.title}
        response = driver["client"].post("/api/farmconnect/me/trips/", ride_data(places, driver["vehicle"], job=str(draft.pk)), **J)
        assert response.status_code == 400 and "job" in response.json()["fields"]
        assert driver["client"].post("/api/farmconnect/me/trips/", ride_data(places, driver["vehicle"], job=None), **J).status_code == 201


# ---------------------------------------------------------------------------
# Changing a ride
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestChanging:
    def test_changing_time_or_places_tells_the_passengers(self, driver, rider, places, fc, client_for, ride_emails):
        trip = offer(driver, places)
        accepted(driver, rider, trip)
        waiting = another_student(fc, client_for, "ram@example.com")
        ask(waiting, trip)
        rejected = another_student(fc, client_for, "gita@example.com")
        gone = ask(rejected, trip).json()["id"]
        driver["client"].post(f"/api/farmconnect/me/trip-bookings/{gone}/decision/", {"accept": False}, **J)
        ride_emails.clear()
        response = driver["client"].patch(f"/api/farmconnect/me/trips/{trip.pk}/", {"notes": "Bring a hat."}, **J)
        assert response.status_code == 200 and response.json()["notes"] == "Bring a hat." and ride_emails == []
        response = driver["client"].patch(f"/api/farmconnect/me/trips/{trip.pk}/", {"pickup": "Train station"}, **J)
        assert response.status_code == 200 and response.json()["pickup"] == "Train station"
        assert sorted(kind for _, kind in ride_emails) == ["trip_changed", "trip_changed"]  # the accepted and the waiting one
        ride_emails.clear()
        assert driver["client"].patch(f"/api/farmconnect/me/trips/{trip.pk}/", {"departs_at": nz(4).isoformat()}, **J).status_code == 200
        assert len(ride_emails) == 2 and fetch(Trip, trip.pk).departs_at == nz(4)
        with schema_context("tenant_b"):
            events = list(AuditEvent.objects.filter(action="farmconnect.trip_change").order_by("created_at"))
            assert [e.metadata["fields"] for e in events] == [["notes"], ["pickup"], ["departs_at"]]

    def test_share_is_fixed_once_a_seat_is_accepted(self, driver, rider, places):
        trip = offer(driver, places)
        response = driver["client"].patch(f"/api/farmconnect/me/trips/{trip.pk}/", {"share_per_seat": "30"}, **J)
        assert response.status_code == 200 and response.json()["share_per_seat"] == "30.00"
        accepted(driver, rider, trip)
        response = driver["client"].patch(f"/api/farmconnect/me/trips/{trip.pk}/", {"share_per_seat": "35"}, **J)
        assert response.status_code == 400 and "share_per_seat" in response.json()["fields"]
        response = driver["client"].patch(f"/api/farmconnect/me/trips/{trip.pk}/", {"share_per_seat": "30.00", "notes": "Same share"}, **J)
        assert response.status_code == 200  # the same share again is fine
        response = driver["client"].patch(f"/api/farmconnect/me/trips/{trip.pk}/", {"notes": "No share field"}, **J)
        assert response.status_code == 200 and fetch(Trip, trip.pk).share_per_seat == Decimal("30.00")

    def test_seats_never_below_the_accepted_ones(self, driver, rider, places, fc, client_for):
        trip = offer(driver, places)
        accepted(driver, rider, trip, seats=2)
        response = driver["client"].patch(f"/api/farmconnect/me/trips/{trip.pk}/", {"seats_offered": 1}, **J)
        assert response.status_code == 400 and "2 seats are already accepted" in response.json()["fields"]["seats_offered"]
        response = driver["client"].patch(f"/api/farmconnect/me/trips/{trip.pk}/", {"seats_offered": 2}, **J)
        assert response.status_code == 200 and response.json()["seats_left"] == 0

    def test_no_changes_after_leaving_or_cancelling(self, driver, places):
        trip = offer(driver, places)
        move_trip(trip, departs_at=timezone.now() - timedelta(minutes=1))
        response = driver["client"].patch(f"/api/farmconnect/me/trips/{trip.pk}/", {"notes": "x"}, **J)
        assert response.status_code == 400 and response.json()["detail"] == "This ride can no longer be changed."
        other = offer(driver, places)
        driver["client"].post(f"/api/farmconnect/me/trips/{other.pk}/cancel/", {"reason": "Car trouble"}, **J)
        assert driver["client"].patch(f"/api/farmconnect/me/trips/{other.pk}/", {"notes": "x"}, **J).status_code == 400

    def test_only_your_own_rides(self, driver, places, fc, client_for, checker):
        trip = offer(driver, places)
        other = another_student(fc, client_for, "ram@example.com")
        approved_driver(other["profile"], checker)
        assert other["client"].get(f"/api/farmconnect/me/trips/{trip.pk}/").status_code == 404
        assert other["client"].patch(f"/api/farmconnect/me/trips/{trip.pk}/", {"notes": "mine"}, **J).status_code == 404
        assert other["client"].post(f"/api/farmconnect/me/trips/{trip.pk}/cancel/", {"reason": "mine now"}, **J).status_code == 404
        assert other["client"].get("/api/farmconnect/me/trips/").json() == []


# ---------------------------------------------------------------------------
# Asking for seats
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestRequests:
    def test_ask_for_seats(self, driver, rider, places, ride_emails):
        trip = offer(driver, places)
        response = ask(rider, trip, seats=2)
        assert response.status_code == 201
        body = response.json()
        assert body["status"] == B.PENDING and body["seats"] == 2 and body["total"] == "50.00" and body["share_per_seat"] == "25.00"
        assert body["payment_status"] == "not_paid" and body["contact"] is None and body["can_cancel"] is True
        assert body["driver"] == {"public_username": fetch(StudentProfile, driver["profile"].pk).public_username, "first_name": "Sita"}
        assert ride_emails == [(body["id"], "new_request")]
        assert fetch(Trip, trip.pk).bookings.get().note == "I can bring snacks."
        card = rider["client"].get(f"/api/farmconnect/trips/{trip.pk}/").json()
        assert card["my_booking"] == {"id": body["id"], "status": B.PENDING, "status_label": "Waiting for the driver", "seats": 2}
        assert card["seats_left"] == 3  # a request does not hold seats

    def test_free_rides_need_no_payment(self, driver, rider, places):
        trip = offer(driver, places, share_per_seat=None)
        body = ask(rider, trip, seats=3).json()
        assert body["payment_status"] == "not_needed" and body["total"] is None and body["share_per_seat"] is None

    @pytest.mark.parametrize("status", [S.PENDING_DOCUMENTS, S.UNDER_REVIEW, S.SUSPENDED, S.EXPIRED])
    def test_only_verified_students(self, driver, places, fc, client_for, status):
        trip = offer(driver, places)
        other = another_student(fc, client_for, "ram@example.com", status)
        response = ask(other, trip)
        assert response.status_code == 403
        with schema_context("tenant_b"):
            assert not Booking.objects.exists()

    def test_email_must_be_checked_to_see_rides(self, driver, places, fc, client_for):
        offer(driver, places)
        new_student("new@example.com", verify=False)
        client = api_client(client_for, fc, "new@example.com")
        assert client.get("/api/farmconnect/trips/").status_code == 403

    def test_not_on_your_own_ride(self, driver, places):
        trip = offer(driver, places)
        response = ask(driver, trip)
        assert response.status_code == 400 and response.json()["detail"] == "You cannot ask for a seat on your own ride."

    @pytest.mark.parametrize("seats", [0, 4, -1, "x", None, True])
    def test_one_to_three_seats(self, driver, rider, places, seats):
        trip = offer(driver, places)
        response = rider["client"].post(f"/api/farmconnect/trips/{trip.pk}/bookings/", {"seats": seats}, **J)
        assert response.status_code == 400 and "seats" in response.json()["fields"]

    def test_seats_default_to_one_and_note_is_limited(self, driver, rider, places):
        trip = offer(driver, places)
        response = rider["client"].post(f"/api/farmconnect/trips/{trip.pk}/bookings/", {"note": "x" * 301}, **J)
        assert response.status_code == 400 and "note" in response.json()["fields"]
        response = rider["client"].post(f"/api/farmconnect/trips/{trip.pk}/bookings/", {}, **J)
        assert response.status_code == 201 and response.json()["seats"] == 1

    def test_not_more_than_the_seats_left(self, driver, rider, places, fc, client_for):
        trip = offer(driver, places, seats_offered=2)
        accepted(driver, rider, trip, seats=2)
        other = another_student(fc, client_for, "ram@example.com")
        response = ask(other, trip)
        assert response.status_code == 400 and response.json()["fields"]["seats"] == "This ride is full."
        trip2 = offer(driver, places, seats_offered=3)
        accepted(driver, rider, trip2, seats=2)
        response = ask(other, trip2, seats=2)
        assert response.status_code == 400 and response.json()["fields"]["seats"] == "Only 1 seat is left on this ride."
        assert ask(other, trip2, seats=1).status_code == 201

    def test_one_active_request_per_ride(self, driver, rider, places):
        trip = offer(driver, places)
        first = ask(rider, trip).json()["id"]
        response = ask(rider, trip)
        assert response.status_code == 409 and response.json()["detail"] == "You have already asked for a seat on this ride."
        rider["client"].post(f"/api/farmconnect/me/bookings/{first}/cancel/", {"reason": "Plans changed"}, **J)
        assert ask(rider, trip).status_code == 201  # after cancelling you can ask again

    def test_at_most_ten_waiting_requests(self, driver, rider, places, fc, client_for, checker):
        trips = [offer(driver, places, departs_at=nz(n + 1).isoformat()) for n in range(tp.MAX_PENDING)]
        for trip in trips:
            assert ask(rider, trip).status_code == 201
        second = another_student(fc, client_for, "ram@example.com")  # a second driver: the first has 10 open rides
        second["driver"], second["vehicle"] = approved_driver(second["profile"], checker)
        extra, another = offer(second, places), offer(second, places, departs_at=nz(4).isoformat())
        response = ask(rider, extra)
        assert response.status_code == 429 and "10 requests waiting" in response.json()["detail"]
        move_trip(trips[0], departs_at=timezone.now() - timedelta(minutes=1))  # a request on a ride that left no longer counts
        assert ask(rider, extra).status_code == 201
        assert ask(rider, another).status_code == 429

    def test_rides_that_left_or_were_cancelled(self, driver, rider, places):
        trip = offer(driver, places)
        move_trip(trip, departs_at=timezone.now() - timedelta(minutes=1))
        assert ask(rider, trip).json()["detail"] == "This ride is no longer taking requests."
        trip = offer(driver, places)
        move_trip(trip, status=T.CANCELLED)
        assert ask(rider, trip).status_code == 400


# ---------------------------------------------------------------------------
# The driver answers
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestDecisions:
    def test_accept_and_reject(self, driver, rider, places, fc, client_for, ride_emails):
        trip = offer(driver, places)
        booking_id = ask(rider, trip, seats=2).json()["id"]
        ride_emails.clear()
        response = driver["client"].post(f"/api/farmconnect/me/trip-bookings/{booking_id}/decision/", {"accept": True}, **J)
        assert response.status_code == 200 and response.json()["seats_left"] == 1
        row = response.json()["bookings"][0]
        assert row["id"] == booking_id and row["status"] == B.ACCEPTED and row["contact"] == mobile(rider["profile"])
        assert fetch(Booking, booking_id).decided_at is not None and ride_emails == [(booking_id, "accepted")]
        other = another_student(fc, client_for, "ram@example.com")
        second = ask(other, trip).json()["id"]
        ride_emails.clear()
        response = driver["client"].post(f"/api/farmconnect/me/trip-bookings/{second}/decision/", {"accept": False, "reason": "Full of tools"}, **J)
        assert response.status_code == 200
        booking = fetch(Booking, second)
        assert booking.status == B.REJECTED and booking.reject_reason == "Full of tools" and ride_emails == [(second, "rejected")]
        assert other["client"].get("/api/farmconnect/me/bookings/").json()[0]["reject_reason"] == "Full of tools"
        again = driver["client"].post(f"/api/farmconnect/me/trip-bookings/{second}/decision/", {"accept": True}, **J)
        assert again.status_code == 400 and again.json()["detail"] == "This request is already answered or cancelled."

    def test_two_requests_cannot_overbook(self, driver, rider, places, fc, client_for):
        trip = offer(driver, places)  # 3 seats
        other = another_student(fc, client_for, "ram@example.com")
        first, second = ask(rider, trip, seats=2).json()["id"], ask(other, trip, seats=2).json()["id"]
        assert driver["client"].post(f"/api/farmconnect/me/trip-bookings/{first}/decision/", {"accept": True}, **J).status_code == 200
        response = driver["client"].post(f"/api/farmconnect/me/trip-bookings/{second}/decision/", {"accept": True}, **J)
        assert response.status_code == 409 and response.json()["detail"] == "Not enough seats left."
        assert fetch(Booking, second).status == B.PENDING
        with schema_context("tenant_b"):
            assert tp.seats_taken(Trip.objects.get(pk=trip.pk)) == 2

    def test_accepting_locks_the_trip_row_first(self, driver, rider, places):
        trip = offer(driver, places)
        booking = fetch(Booking, ask(rider, trip).json()["id"])
        with schema_context("tenant_b"), CaptureQueriesContext(connection) as queries:
            tp.decide_booking(booking, True)
        sql = [q["sql"] for q in queries.captured_queries]
        locks = [i for i, q in enumerate(sql) if "FOR UPDATE" in q]
        assert locks and 'FROM "farmconnect_trip"' in sql[locks[0]]
        count = next(i for i, q in enumerate(sql) if "SUM(" in q and "farmconnect_booking" in q)
        assert locks[0] < count  # the seats are counted under the trip lock

    @pytest.mark.parametrize("accept", ["yes", 1, None])
    def test_accept_must_be_true_or_false(self, driver, rider, places, accept):
        trip = offer(driver, places)
        booking_id = ask(rider, trip).json()["id"]
        response = driver["client"].post(f"/api/farmconnect/me/trip-bookings/{booking_id}/decision/", {"accept": accept}, **J)
        assert response.status_code == 400 and fetch(Booking, booking_id).status == B.PENDING

    def test_reject_reason_is_limited(self, driver, rider, places):
        trip = offer(driver, places)
        booking_id = ask(rider, trip).json()["id"]
        response = driver["client"].post(f"/api/farmconnect/me/trip-bookings/{booking_id}/decision/", {"accept": False, "reason": "x" * 301}, **J)
        assert response.status_code == 400 and fetch(Booking, booking_id).status == B.PENDING

    def test_no_answers_after_the_ride_left(self, driver, rider, places):
        trip = offer(driver, places)
        booking_id = ask(rider, trip).json()["id"]
        move_trip(trip, departs_at=timezone.now() - timedelta(minutes=1))
        with schema_context("tenant_b"):
            with pytest.raises(Exception) as caught:
                tp.decide_booking(Booking.objects.get(pk=booking_id), True)
            assert "no longer taking requests" in str(caught.value)

    def test_only_the_rides_driver_answers(self, driver, rider, places, fc, client_for, checker):
        trip = offer(driver, places)
        booking_id = ask(rider, trip).json()["id"]
        other = another_student(fc, client_for, "ram@example.com")
        approved_driver(other["profile"], checker)
        assert other["client"].post(f"/api/farmconnect/me/trip-bookings/{booking_id}/decision/", {"accept": True}, **J).status_code == 404
        assert rider["client"].post(f"/api/farmconnect/me/trip-bookings/{booking_id}/decision/", {"accept": True}, **J).status_code == 403


# ---------------------------------------------------------------------------
# Cancelling
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestCancelling:
    def test_passenger_cancels_a_waiting_or_accepted_seat(self, driver, rider, places, ride_emails):
        trip = offer(driver, places)
        booking = accepted(driver, rider, trip, seats=2)
        ride_emails.clear()
        response = rider["client"].post(f"/api/farmconnect/me/bookings/{booking.pk}/cancel/", {"reason": "Exam moved"}, **J)
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == B.CANCELLED and body["cancelled_by"] == "passenger" and body["late_cancel"] is False
        assert body["cancel_reason"] == "Exam moved" and ride_emails == [(str(booking.pk), "cancelled_by_passenger")]
        with schema_context("tenant_b"):
            assert tp.seats_left(Trip.objects.get(pk=trip.pk)) == 3  # the seats are free again
            assert AuditEvent.objects.get(action="farmconnect.booking_cancel").metadata == {"by": "passenger", "late": False}
        waiting = ask(rider, trip).json()["id"]
        assert rider["client"].post(f"/api/farmconnect/me/bookings/{waiting}/cancel/", {"reason": "No"}, **J).status_code == 400
        assert rider["client"].post(f"/api/farmconnect/me/bookings/{waiting}/cancel/", {"reason": "Not now"}, **J).json()["late_cancel"] is False

    def test_late_only_for_accepted_seats_within_12_hours(self, driver, rider, places, fc, client_for):
        trip = offer(driver, places)
        booking = accepted(driver, rider, trip)
        other = another_student(fc, client_for, "ram@example.com")
        waiting = ask(other, trip).json()["id"]
        move_trip(trip, departs_at=timezone.now() + timedelta(hours=11, minutes=59))
        response = rider["client"].post(f"/api/farmconnect/me/bookings/{booking.pk}/cancel/", {"reason": "Sick today"}, **J)
        assert response.json()["late_cancel"] is True
        response = other["client"].post(f"/api/farmconnect/me/bookings/{waiting}/cancel/", {"reason": "Sick today"}, **J)
        assert response.json()["late_cancel"] is False
        trip2 = offer(driver, places)
        booking2 = accepted(driver, rider, trip2)
        move_trip(trip2, departs_at=timezone.now() + timedelta(hours=12, minutes=1))
        assert rider["client"].post(f"/api/farmconnect/me/bookings/{booking2.pk}/cancel/", {"reason": "Sick"}, **J).json()["late_cancel"] is False

    def test_driver_cancels_accepted_seats_only(self, driver, rider, places, fc, client_for, ride_emails):
        trip = offer(driver, places)
        booking = accepted(driver, rider, trip)
        other = another_student(fc, client_for, "ram@example.com")
        waiting = ask(other, trip).json()["id"]
        response = driver["client"].post(f"/api/farmconnect/me/trip-bookings/{waiting}/cancel/", {"reason": "Not needed"}, **J)
        assert response.status_code == 400 and "Turn down a waiting request instead" in response.json()["detail"]
        move_trip(trip, departs_at=timezone.now() + timedelta(hours=2))
        ride_emails.clear()
        response = driver["client"].post(f"/api/farmconnect/me/trip-bookings/{booking.pk}/cancel/", {"reason": "Car broke down"}, **J)
        assert response.status_code == 200
        cancelled = fetch(Booking, booking.pk)
        assert (cancelled.status, cancelled.cancelled_by, cancelled.late_cancel) == (B.CANCELLED, "driver", True)
        assert ride_emails == [(str(booking.pk), "cancelled_by_driver")]

    def test_no_cancelling_after_the_ride_left(self, driver, rider, places):
        trip = offer(driver, places)
        booking = accepted(driver, rider, trip)
        move_trip(trip, departs_at=timezone.now() - timedelta(minutes=1))
        response = rider["client"].post(f"/api/farmconnect/me/bookings/{booking.pk}/cancel/", {"reason": "Too late"}, **J)
        assert response.status_code == 400 and response.json()["detail"] == "The ride has already left."
        assert rider["client"].get("/api/farmconnect/me/bookings/").json()[0]["can_cancel"] is False

    def test_driver_cancels_the_ride(self, driver, rider, places, fc, client_for, ride_emails):
        trip = offer(driver, places)
        booking = accepted(driver, rider, trip)
        other = another_student(fc, client_for, "ram@example.com")
        waiting = ask(other, trip).json()["id"]
        third = another_student(fc, client_for, "gita@example.com")
        turned_down = ask(third, trip).json()["id"]
        driver["client"].post(f"/api/farmconnect/me/trip-bookings/{turned_down}/decision/", {"accept": False}, **J)
        ride_emails.clear()
        assert driver["client"].post(f"/api/farmconnect/me/trips/{trip.pk}/cancel/", {"reason": "x"}, **J).status_code == 400
        response = driver["client"].post(f"/api/farmconnect/me/trips/{trip.pk}/cancel/", {"reason": "Farm closed for rain"}, **J)
        assert response.status_code == 200 and response.json()["status"] == T.CANCELLED
        for pk in (booking.pk, waiting):
            row = fetch(Booking, pk)
            assert (row.status, row.cancelled_by, row.cancel_reason) == (B.CANCELLED, "driver", "Farm closed for rain")
        assert fetch(Booking, turned_down).status == B.REJECTED
        assert sorted(kind for _, kind in ride_emails) == ["trip_cancelled", "trip_cancelled"]
        assert driver["client"].post(f"/api/farmconnect/me/trips/{trip.pk}/cancel/", {"reason": "again"}, **J).status_code == 400
        assert rider["client"].get(f"/api/farmconnect/trips/{trip.pk}/").status_code == 200  # still visible to people on it

    def test_staff_can_cancel_a_ride(self, driver, rider, places, staff, viewer):
        trip = offer(driver, places)
        booking = accepted(driver, rider, trip)
        assert viewer.get("/api/farmconnect/staff/trips/").status_code == 200
        assert viewer.post(f"/api/farmconnect/staff/trips/{trip.pk}/cancel/", {"reason": "Complaint"}, **J).status_code == 403
        response = staff.post(f"/api/farmconnect/staff/trips/{trip.pk}/cancel/", {"reason": "Driver complaint"}, **J)
        assert response.status_code == 200 and response.json()["status"] == T.CANCELLED
        assert fetch(Booking, booking.pk).cancelled_by == "staff"
        with schema_context("tenant_b"):
            assert AuditEvent.objects.get(action="farmconnect.trip_cancel").metadata == {"by": "staff"}


# ---------------------------------------------------------------------------
# After the ride
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestCompleting:
    def test_complete_only_after_leaving(self, driver, rider, places, fc, client_for):
        trip = offer(driver, places)
        booking = accepted(driver, rider, trip)
        other = another_student(fc, client_for, "ram@example.com")
        waiting = ask(other, trip).json()["id"]
        response = driver["client"].post(f"/api/farmconnect/me/trips/{trip.pk}/complete/", **J)
        assert response.status_code == 400 and "after it has left" in response.json()["detail"]
        assert response.status_code == 400 and driver["client"].get(f"/api/farmconnect/me/trips/{trip.pk}/").json()["can_complete"] is False
        move_trip(trip, departs_at=timezone.now() - timedelta(hours=1))
        body = driver["client"].get(f"/api/farmconnect/me/trips/{trip.pk}/").json()
        assert body["can_complete"] is True and body["can_change"] is False
        response = driver["client"].post(f"/api/farmconnect/me/trips/{trip.pk}/complete/", **J)
        assert response.status_code == 200 and response.json()["status"] == T.COMPLETED and response.json()["attendance_open"] is True
        assert fetch(Booking, booking.pk).status == B.COMPLETED and fetch(Booking, booking.pk).completed_at is not None
        assert (fetch(Booking, waiting).status, fetch(Booking, waiting).cancelled_by) == (B.CANCELLED, "system")
        assert driver["client"].post(f"/api/farmconnect/me/trips/{trip.pk}/complete/", **J).status_code == 400

    def test_completed_or_did_not_come_for_seven_days(self, driver, rider, places):
        trip = offer(driver, places)
        booking = accepted(driver, rider, trip)
        url = f"/api/farmconnect/me/trip-bookings/{booking.pk}/attendance/"
        assert driver["client"].post(url, {"status": "no_show"}, **J).json()["detail"] == "Mark the ride completed first."
        move_trip(trip, departs_at=timezone.now() - timedelta(hours=1))
        driver["client"].post(f"/api/farmconnect/me/trips/{trip.pk}/complete/", **J)
        assert driver["client"].post(url, {"status": "no_show"}, **J).status_code == 200
        assert fetch(Booking, booking.pk).status == B.NO_SHOW
        assert driver["client"].post(url, {"status": "cancelled"}, **J).status_code == 400
        assert driver["client"].post(url, {"status": "completed"}, **J).status_code == 200
        assert fetch(Booking, booking.pk).status == B.COMPLETED
        with schema_context("tenant_b"):
            assert AuditEvent.objects.filter(action="farmconnect.booking_attendance").count() == 2
        move_trip(trip, departs_at=timezone.now() - timedelta(days=tp.ATTENDANCE_DAYS, minutes=1))
        response = driver["client"].post(url, {"status": "no_show"}, **J)
        assert response.status_code == 400 and "7 days" in response.json()["detail"]
        assert driver["client"].get(f"/api/farmconnect/me/trips/{trip.pk}/").json()["attendance_open"] is False

    def test_the_return_time_counts_as_the_end(self, driver, rider, places):
        trip = offer(driver, places, returns_at=(nz(3) + timedelta(days=2)).isoformat())
        booking = accepted(driver, rider, trip)
        move_trip(trip, departs_at=timezone.now() - timedelta(days=8), returns_at=timezone.now() - timedelta(days=6))
        driver["client"].post(f"/api/farmconnect/me/trips/{trip.pk}/complete/", **J)
        url = f"/api/farmconnect/me/trip-bookings/{booking.pk}/attendance/"
        assert driver["client"].post(url, {"status": "no_show"}, **J).status_code == 200  # 6 days after the return

    def test_a_waiting_booking_cannot_be_marked(self, driver, rider, places, fc, client_for):
        trip = offer(driver, places)
        waiting = ask(rider, trip).json()["id"]
        move_trip(trip, departs_at=timezone.now() - timedelta(hours=1))
        driver["client"].post(f"/api/farmconnect/me/trips/{trip.pk}/complete/", **J)
        response = driver["client"].post(f"/api/farmconnect/me/trip-bookings/{waiting}/attendance/", {"status": "completed"}, **J)
        assert response.status_code == 400 and fetch(Booking, waiting).status == B.CANCELLED


# ---------------------------------------------------------------------------
# Money (recorded only)
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestPayment:
    def test_passenger_or_driver_marks_paid(self, driver, rider, places):
        trip = offer(driver, places)
        booking = accepted(driver, rider, trip, seats=2)
        url = f"/api/farmconnect/me/bookings/{booking.pk}/payment/"
        response = rider["client"].post(url, {"status": "paid"}, **J)
        assert response.status_code == 400 and "method" in response.json()["fields"]
        assert rider["client"].post(url, {"status": "paid", "method": "card"}, **J).status_code == 400
        response = rider["client"].post(url, {"status": "paid", "method": "bank_transfer"}, **J)
        assert response.status_code == 200 and response.json()["payment_status"] == "paid" and response.json()["payment_method"] == "bank_transfer"
        row = fetch(Booking, booking.pk)
        assert row.payment_marked_by_id == fetch(StudentProfile, rider["profile"].pk).user_id and row.payment_marked_at is not None
        response = driver["client"].post(f"/api/farmconnect/me/trip-bookings/{booking.pk}/payment/", {"status": "not_paid", "method": "cash"}, **J)
        assert response.status_code == 200
        row = fetch(Booking, booking.pk)
        assert (row.payment_status, row.payment_method) == ("not_paid", "")
        assert row.payment_marked_by_id == fetch(StudentProfile, driver["profile"].pk).user_id
        assert row.total == Decimal("50.00")  # the amount never changes
        assert rider["client"].post(url, {"status": "refunded"}, **J).status_code == 400
        with schema_context("tenant_b"):
            rows = AuditEvent.objects.filter(action="farmconnect.booking_payment").order_by("created_at", "id")
            assert list(rows.values_list("metadata", flat=True)) == [{"status": "paid", "method": "bank_transfer"},
                                                                    {"status": "not_paid", "method": ""}]

    def test_free_rides_and_waiting_seats(self, driver, rider, places, fc, client_for):
        free = offer(driver, places, share_per_seat=None)
        booking = accepted(driver, rider, free)
        response = rider["client"].post(f"/api/farmconnect/me/bookings/{booking.pk}/payment/", {"status": "paid", "method": "cash"}, **J)
        assert response.status_code == 400 and fetch(Booking, booking.pk).payment_status == "not_needed"
        assert rider["client"].get("/api/farmconnect/me/bookings/").json()[0]["can_mark_payment"] is False
        paid_ride = offer(driver, places)
        other = another_student(fc, client_for, "ram@example.com")
        waiting = ask(other, paid_ride).json()["id"]
        response = other["client"].post(f"/api/farmconnect/me/bookings/{waiting}/payment/", {"status": "paid", "method": "cash"}, **J)
        assert response.status_code == 400 and fetch(Booking, waiting).payment_status == "not_paid"

    def test_only_your_own_bookings(self, driver, rider, places, fc, client_for):
        trip = offer(driver, places)
        booking = accepted(driver, rider, trip)
        other = another_student(fc, client_for, "ram@example.com")
        assert other["client"].post(f"/api/farmconnect/me/bookings/{booking.pk}/payment/", {"status": "paid", "method": "cash"}, **J).status_code == 404
        assert other["client"].post(f"/api/farmconnect/me/bookings/{booking.pk}/cancel/", {"reason": "not mine"}, **J).status_code == 404
        assert other["client"].get("/api/farmconnect/me/bookings/").json() == []


# ---------------------------------------------------------------------------
# Phone numbers and what each person sees
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestContactAndPrivacy:
    def test_phone_numbers_only_for_accepted_seats(self, driver, rider, places):
        trip = offer(driver, places)
        booking_id = ask(rider, trip).json()["id"]
        assert rider["client"].get("/api/farmconnect/me/bookings/").json()[0]["contact"] is None
        assert driver["client"].get(f"/api/farmconnect/me/trips/{trip.pk}/").json()["bookings"][0]["contact"] is None
        driver["client"].post(f"/api/farmconnect/me/trip-bookings/{booking_id}/decision/", {"accept": True}, **J)
        assert rider["client"].get("/api/farmconnect/me/bookings/").json()[0]["contact"] == mobile(driver["profile"])
        assert driver["client"].get(f"/api/farmconnect/me/trips/{trip.pk}/").json()["bookings"][0]["contact"] == mobile(rider["profile"])
        rider["client"].post(f"/api/farmconnect/me/bookings/{booking_id}/cancel/", {"reason": "Plans changed"}, **J)
        assert rider["client"].get("/api/farmconnect/me/bookings/").json()[0]["contact"] is None

    def test_until_two_days_after_the_ride(self, driver, rider, places):
        trip = offer(driver, places)
        accepted(driver, rider, trip)
        move_trip(trip, departs_at=timezone.now() - timedelta(days=1))
        driver["client"].post(f"/api/farmconnect/me/trips/{trip.pk}/complete/", **J)
        assert rider["client"].get("/api/farmconnect/me/bookings/").json()[0]["contact"] == mobile(driver["profile"])
        move_trip(trip, departs_at=timezone.now() - timedelta(days=2, minutes=1))
        assert rider["client"].get("/api/farmconnect/me/bookings/").json()[0]["contact"] is None
        assert driver["client"].get(f"/api/farmconnect/me/trips/{trip.pk}/").json()["bookings"][0]["contact"] is None

    def test_staff_never_see_phones_and_no_one_sees_the_plate(self, driver, rider, places, viewer):
        trip = offer(driver, places)
        booking = accepted(driver, rider, trip)
        rider["client"].post(f"/api/farmconnect/me/bookings/{booking.pk}/payment/", {"status": "paid", "method": "cash"}, **J)
        phones = [mobile(driver["profile"]), mobile(rider["profile"])]
        staff_list = viewer.get("/api/farmconnect/staff/trips/").json()
        staff_one = viewer.get(f"/api/farmconnect/staff/trips/{trip.pk}/").json()
        assert staff_one["bookings"][0]["status"] == B.ACCEPTED and "contact" not in staff_one["bookings"][0]
        assert staff_one["driver"]["public_username"] and staff_one["car"] == {"make": "Toyota", "model": "Corolla", "colour": "Silver"}
        assert staff_list[0]["driver"]["first_name"] == "Sita" and staff_list[0]["car"]["make"] == "Toyota"
        answers = [staff_list, staff_one, rider["client"].get("/api/farmconnect/trips/").json(),
                   rider["client"].get(f"/api/farmconnect/trips/{trip.pk}/").json(), rider["client"].get("/api/farmconnect/me/bookings/").json(),
                   driver["client"].get(f"/api/farmconnect/me/trips/{trip.pk}/").json()]
        text = json.dumps(answers)
        assert "ABC123" not in text and "registration" not in text
        assert not any(p in json.dumps([staff_list, staff_one]) for p in phones)
        with schema_context("tenant_b"):
            audit_text = json.dumps(list(AuditEvent.objects.filter(action__startswith="farmconnect.").values("metadata", "changes", "target_repr")),
                                    default=str)
        assert not any(p in audit_text for p in phones) and "I can bring snacks" not in audit_text


# ---------------------------------------------------------------------------
# Finding rides
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestFinding:
    def test_search_shows_only_open_future_rides(self, driver, rider, places):
        soon = offer(driver, places, departs_at=nz(1, 6).isoformat())
        later = offer(driver, places, departs_at=nz(5).isoformat(), origin=places["tauranga"].pk)
        gone = offer(driver, places, departs_at=nz(2).isoformat())
        cancelled = offer(driver, places, departs_at=nz(2).isoformat())
        move_trip(gone, departs_at=timezone.now() - timedelta(minutes=1))
        move_trip(cancelled, status=T.CANCELLED)
        body = rider["client"].get("/api/farmconnect/trips/").json()
        assert body["count"] == 2 and [t["id"] for t in body["results"]] == [str(soon.pk), str(later.pk)]
        assert body["results"][0]["is_mine"] is False and body["results"][0]["my_booking"] is None
        by_place = rider["client"].get(f"/api/farmconnect/trips/?from={places['tauranga'].pk}&to={places['te_puke'].pk}").json()
        assert [t["id"] for t in by_place["results"]] == [str(later.pk)]
        assert rider["client"].get(f"/api/farmconnect/trips/?to={places['auckland'].pk}").json()["count"] == 0
        day = (timezone.localdate() + timedelta(days=1)).isoformat()
        assert [t["id"] for t in rider["client"].get(f"/api/farmconnect/trips/?date={day}").json()["results"]] == [str(soon.pk)]
        assert rider["client"].get("/api/farmconnect/trips/?from=x").status_code == 400
        assert rider["client"].get("/api/farmconnect/trips/?date=tomorrow").status_code == 400
        assert rider["client"].get(f"/api/farmconnect/trips/{gone.pk}/").status_code == 404
        assert rider["client"].get(f"/api/farmconnect/trips/{cancelled.pk}/").status_code == 404
        assert driver["client"].get(f"/api/farmconnect/trips/{gone.pk}/").json()["is_mine"] is True  # the driver still sees it

    def test_date_filter_uses_new_zealand_days(self, driver, rider, places):
        early = offer(driver, places, departs_at=nz(2, 0, 30).isoformat())  # 00:30 NZ time is the day before in UTC
        day = (timezone.localdate() + timedelta(days=2)).isoformat()
        assert [t["id"] for t in rider["client"].get(f"/api/farmconnect/trips/?date={day}").json()["results"]] == [str(early.pk)]

    def test_pages_of_twenty(self, driver, rider, places, fc, client_for, checker):
        drivers = [driver]
        for n in range(2):  # each driver may have 10 open rides, so three drivers offer 21
            extra = another_student(fc, client_for, f"d{n}@example.com")
            extra["driver"], extra["vehicle"] = approved_driver(extra["profile"], checker)
            drivers.append(extra)
        for n in range(21):
            offer(drivers[n % 3], places, departs_at=(nz(1) + timedelta(minutes=n)).isoformat())
        first = rider["client"].get("/api/farmconnect/trips/").json()
        assert (first["count"], first["pages"], len(first["results"])) == (21, 2, 20)
        assert len(rider["client"].get("/api/farmconnect/trips/?page=2").json()["results"]) == 1

    def test_all_regions_for_ride_forms(self, rider, places):
        work = rider["client"].get("/api/farmconnect/regions/").json()
        assert [r["name"] for r in work] == ["Te Puke", "Tauranga"]
        every = rider["client"].get("/api/farmconnect/regions/?all=1").json()
        assert {r["name"]: r["work_region"] for r in every} == {"Te Puke": True, "Tauranga": True, "Auckland": False}
        assert rider["client"].get("/api/farmconnect/regions/?all=0").json() == work  # only "1" asks for every place
        with schema_context("tenant_b"):
            Region.objects.filter(name="Auckland").update(active=False)
        assert [r["name"] for r in rider["client"].get("/api/farmconnect/regions/?all=1").json()] == ["Te Puke", "Tauranga"]

    def test_another_business_cannot_see_rides(self, driver, places, tenant_a, client_for):
        trip = offer(driver, places)
        licensing.set_entitlements(tenant_a, licensing.active_modules(tenant_a) - licensing.CORE_MODULES | {"farmconnect"})
        licensing.set_module_enabled(tenant_a, "farmconnect", True)
        user = make_user("tenant_a", "boss-a@a.test")
        give_role("tenant_a", user, "business_owner")
        other = api_client(client_for, tenant_a, "boss-a@a.test")
        assert other.get("/api/farmconnect/staff/trips/").json() == []
        assert other.get(f"/api/farmconnect/staff/trips/{trip.pk}/").status_code == 404
        assert other.post(f"/api/farmconnect/staff/trips/{trip.pk}/cancel/", {"reason": "not yours"}, **J).status_code == 404
        assert fetch(Trip, trip.pk).status == T.PUBLISHED

    def test_students_cannot_use_staff_routes(self, driver, rider, places):
        trip = offer(driver, places)
        assert rider["client"].get("/api/farmconnect/staff/trips/").status_code == 403
        assert driver["client"].post(f"/api/farmconnect/staff/trips/{trip.pk}/cancel/", {"reason": "mine"}, **J).status_code == 403

    def test_staff_without_a_student_account_use_the_staff_pages(self, viewer, driver, places):
        trip = offer(driver, places)
        for url in ("trips/", f"trips/{trip.pk}/", "me/bookings/", "me/trips/"):
            assert viewer.get(f"/api/farmconnect/{url}").status_code == 403
        assert viewer.post(f"/api/farmconnect/trips/{trip.pk}/bookings/", {"seats": 1}, **J).status_code == 403

    def test_the_module_off_closes_the_ride_pages(self, rider, fc):
        licensing.set_module_enabled(fc, "farmconnect", False)
        assert rider["client"].get("/api/farmconnect/trips/").status_code in (403, 404)


# ---------------------------------------------------------------------------
# Clean-up, closing an account, emails
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestCleanUp:
    def test_unanswered_requests_end_when_the_ride_leaves(self, driver, rider, places, fc, client_for):
        trip = offer(driver, places)
        waiting = ask(rider, trip).json()["id"]
        other = another_student(fc, client_for, "ram@example.com")
        kept = accepted(driver, other, trip)
        move_trip(trip, departs_at=timezone.now() - timedelta(minutes=1))
        with schema_context("tenant_b"):
            assert tp.expire_pending() == 1
            assert tp.expire_pending() == 0
        row = fetch(Booking, waiting)
        assert (row.status, row.cancelled_by) == (B.CANCELLED, "system") and fetch(Booking, kept.pk).status == B.ACCEPTED

    def test_lazy_on_reading_and_in_the_daily_job(self, driver, rider, places, fc, client_for):
        trip = offer(driver, places)
        waiting = ask(rider, trip).json()["id"]
        move_trip(trip, departs_at=timezone.now() - timedelta(minutes=1))
        assert rider["client"].get("/api/farmconnect/me/bookings/").json()[0]["status"] == B.CANCELLED
        other_trip = offer(driver, places)
        other = another_student(fc, client_for, "ram@example.com")
        second = ask(other, other_trip).json()["id"]
        move_trip(other_trip, departs_at=timezone.now() - timedelta(minutes=1))
        results = tasks.check_expiry_task()
        assert results["tenant_b"]["expired_requests"] == 1 and fetch(Booking, second).status == B.CANCELLED
        assert fetch(Booking, waiting).status == B.CANCELLED

    def test_closing_an_account_cancels_rides_and_seats(self, driver, rider, places, fc, client_for, ride_emails):
        trip = offer(driver, places)
        booking = accepted(driver, rider, trip)
        other = another_student(fc, client_for, "ram@example.com")
        own = offer(driver, places, departs_at=nz(4).isoformat())
        mine = ask(other, own).json()["id"]
        with schema_context("tenant_b"):
            services.close_account(StudentProfile.objects.get(pk=other["profile"].pk))
        assert (fetch(Booking, mine).status, fetch(Booking, mine).cancelled_by) == (B.CANCELLED, "system")
        assert fetch(Trip, own.pk).status == T.PUBLISHED
        with schema_context("tenant_b"):
            services.close_account(StudentProfile.objects.get(pk=driver["profile"].pk))
        assert fetch(Trip, trip.pk).status == T.CANCELLED and fetch(Trip, own.pk).status == T.CANCELLED
        assert fetch(Booking, booking.pk).status == B.CANCELLED and fetch(Booking, booking.pk).cancel_reason == "The account was closed."

    def test_email_texts(self, driver, rider, places, monkeypatch):
        trip = offer(driver, places)
        booking = accepted(driver, rider, trip, seats=2)
        sent = []
        monkeypatch.setattr("django.core.mail.send_mail", lambda subject, body, sender, to: sent.append((subject, body, to)))
        with schema_context("tenant_b"):
            row = Booking.objects.select_related("trip__driver__student__user", "passenger__user").get(pk=booking.pk)
            assert tp.send_email(row, "accepted") is True and tp.send_email(row, "new_request") is True
        (subject, body, to), (subject2, body2, to2) = sent
        assert subject == "Your seat is accepted" and to == ["hari@example.com"] and "2 seats" in body
        assert "Auckland to Te Puke" in body and "7:00 AM (New Zealand time)" in body and tp.NOTICE in body
        assert to2 == ["sita@example.com"] and "asked for 2 seats" in body2 and "/app/student/trips/" in body2
        assert mobile(driver["profile"]) not in body and mobile(rider["profile"]) not in body2

    def test_no_emails_to_closed_accounts(self, driver, rider, places, monkeypatch):
        trip = offer(driver, places)
        booking = accepted(driver, rider, trip)
        sent = []
        monkeypatch.setattr("django.core.mail.send_mail", lambda *a, **k: sent.append(a))
        with schema_context("tenant_b"):
            services.close_account(StudentProfile.objects.get(pk=rider["profile"].pk))
            assert tp.send_email(Booking.objects.get(pk=booking.pk), "accepted") is False
        assert sent == []

    def test_test_data_rides_send_no_emails(self, driver, rider, places, ride_emails):
        with schema_context("tenant_b"), services.no_emails():
            trip = tp.publish_trip(StudentProfile.objects.get(pk=driver["profile"].pk), ride_data(places, driver["vehicle"]))
            tp.request_seats(StudentProfile.objects.get(pk=rider["profile"].pk), trip, {"seats": 1})
        assert ride_emails == []
