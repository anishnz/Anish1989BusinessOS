"""
Task F.5: shared rides (carpools) and seat bookings.

- An approved driver with a current licence and a checked car (F.4,
  drivers.can_publish_trips) offers a ride: from and to a region, the date and
  time in New Zealand time, pickup and drop-off, the car, seats and either free
  or a share per seat.
- A verified student asks for 1-3 seats; the driver accepts or turns it down.
  Accepting locks the trip row and counts the accepted seats, so two drivers'
  clicks or two passengers can never take more seats than offered.
- Anyone can cancel with a reason; an accepted seat cancelled within 12 hours
  of leaving is marked "late". After the ride the driver marks each passenger
  completed (the default) or did not come.
- Money: FarmConnect never handles it. Each booking only records free, not paid
  or paid (cash, bank transfer or other), as told by the driver or passenger.
- Phone numbers are shared only between a passenger and their driver while the
  seat is accepted (or completed), until 2 days after the ride.
"""
from __future__ import annotations

import logging
import uuid as uuidlib
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.db.models import Sum
from django.utils import timezone

from apps.audit.services import audit

from . import drivers as dv
from .models import Booking, DriverProfile, Region, StudentProfile, Trip, Vehicle

log = logging.getLogger(__name__)
S = StudentProfile.Status
T = Trip.Status
B = Booking.Status
P = Booking.Payment

WINDOW_DAYS = 60          # a ride can be offered up to 60 days ahead
MAX_RETURN_DAYS = 3       # the return is at most 3 days after leaving
MAX_FUTURE_TRIPS = 10     # open rides per driver
MAX_PENDING = 10          # requests waiting for an answer, per passenger
MAX_SEATS_PER_BOOKING = 3
MAX_SHARE = Decimal("200")
LATE_HOURS = 12           # cancelling an accepted seat within 12 hours of leaving is "late"
CONTACT_DAYS = 2          # phone numbers are shown until 2 days after the ride
ATTENDANCE_DAYS = 7       # the driver can switch completed / did not come for 7 days after the ride
ACTIVE = (B.PENDING, B.ACCEPTED)
TAKEN = (B.ACCEPTED, B.COMPLETED)
NOT_VERIFIED = "Your account must be verified first."
NOTICE = "FarmConnect does not handle money or guarantee any ride. Agree the share with the driver and travel safely."


class Conflict(Exception):
    """409: already asked, or not enough seats left."""


class TooMany(Exception):
    """429: too many requests waiting."""


# ---------------------------------------------------------------------------
# Reading values
# ---------------------------------------------------------------------------
def _uuid(value) -> uuidlib.UUID | None:
    try:
        return uuidlib.UUID(str(value))
    except (TypeError, ValueError):
        return None


def _text(data: dict, current, key: str, label: str, limit: int, *, required: bool = False) -> str:
    value = data[key] if key in data else getattr(current, key, "")
    text = str(value or "").strip()
    if required and not text:
        raise ValidationError({key: f"Enter the {label}."})
    if len(text) > limit:
        raise ValidationError({key: f"Keep the {label} to {limit} characters."})
    return text


def _reason(value) -> str:
    text = str(value or "").strip()
    if not 3 <= len(text) <= 300:
        raise ValidationError({"reason": "Give a short reason (3 to 300 characters)."})
    return text


def _region(data: dict, current, key: str, label: str) -> Region:
    if key not in data and current is not None:
        return getattr(current, key)
    value = data.get(key)
    region = None
    if value not in (None, "") and str(value).isdigit():
        region = Region.objects.filter(pk=int(value), active=True).first()
    if region is None:
        raise ValidationError({key: f"Choose where the ride goes {label}."})
    return region


def _when(value, key: str, label: str) -> datetime:
    """An ISO date and time. Without an offset it is New Zealand time."""
    if isinstance(value, datetime):
        moment = value
    else:
        try:
            moment = datetime.fromisoformat(str(value or "").strip().replace("Z", "+00:00"))
        except ValueError:
            raise ValidationError({key: f"Enter the {label} date and time, like 2027-01-20T07:00."}) from None
    if timezone.is_naive(moment):
        moment = timezone.make_aware(moment, timezone.get_current_timezone())
    return moment


def _int(value, key: str, label: str, low: int, high: int) -> int:
    try:  # True and False are refused too: int("True") fails
        number = int(str(value).strip())
    except (TypeError, ValueError):
        raise ValidationError({key: f"Enter the {label} as a number."}) from None
    if not low <= number <= high:
        raise ValidationError({key: f"The {label} must be between {low} and {high}."})
    return number


def _share(value) -> Decimal | None:
    if value in (None, "", "free"):
        return None
    try:
        amount = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        raise ValidationError({"share_per_seat": "Enter the share per seat in dollars, like 25 or 25.50, or leave it empty for a free ride."}) from None
    if not amount.is_finite() or amount <= 0 or amount > MAX_SHARE or amount != amount.quantize(Decimal("0.01")):
        raise ValidationError({"share_per_seat": f"The share per seat must be between $0.01 and ${MAX_SHARE:.0f}, in dollars and cents. Leave it empty for a free ride."})
    return amount.quantize(Decimal("0.01"))


# ---------------------------------------------------------------------------
# Seats and times
# ---------------------------------------------------------------------------
def seats_taken(trip: Trip, *, exclude: Booking | None = None) -> int:
    rows = trip.bookings.filter(status__in=TAKEN)
    if exclude is not None:
        rows = rows.exclude(pk=exclude.pk)
    return rows.aggregate(n=Sum("seats"))["n"] or 0


def seats_left(trip: Trip) -> int:
    return max(0, trip.seats_offered - seats_taken(trip))


def trip_end(trip: Trip) -> datetime:
    return trip.returns_at or trip.departs_at


def attendance_until(trip: Trip) -> datetime:
    return trip_end(trip) + timedelta(days=ATTENDANCE_DAYS)


def has_left(trip: Trip, now: datetime | None = None) -> bool:
    return trip.departs_at <= (now or timezone.now())


def bookable_trips(now: datetime | None = None):
    """Open rides students can find: published and not yet left."""
    return Trip.objects.filter(status=T.PUBLISHED, departs_at__gt=now or timezone.now())


# ---------------------------------------------------------------------------
# Offering, changing, cancelling and completing rides (the driver)
# ---------------------------------------------------------------------------
def _driver_for(profile: StudentProfile) -> DriverProfile:
    driver = dv.driver_of(profile)
    if driver is None:
        raise PermissionError("Become a driver first (Driving page).")
    reasons = dv.why_not(driver)
    if reasons:
        raise PermissionError("You cannot offer rides yet: " + " ".join(reasons))
    return driver


def _clean_trip(driver: DriverProfile, data: dict, trip: Trip | None) -> dict:
    now = timezone.now()
    origin = _region(data, trip, "origin", "from")
    destination = _region(data, trip, "destination", "to")
    if origin.pk == destination.pk:
        raise ValidationError({"destination": "The ride must go to a different place."})
    pickup = _text(data, trip, "pickup", "pickup place", 200, required=True)
    dropoff = _text(data, trip, "dropoff", "drop-off place", 200, required=True)
    departs_at = _when(data["departs_at"], "departs_at", "leaving") if "departs_at" in data or trip is None else trip.departs_at
    if "departs_at" in data or trip is None:
        if departs_at <= now:
            raise ValidationError({"departs_at": "The leaving time must be in the future."})
        if departs_at > now + timedelta(days=WINDOW_DAYS):
            raise ValidationError({"departs_at": f"You can offer rides up to {WINDOW_DAYS} days ahead."})
    if "returns_at" in data:
        returns_at = _when(data["returns_at"], "returns_at", "return") if data["returns_at"] not in (None, "") else None
    else:
        returns_at = trip.returns_at if trip else None
    if returns_at is not None:
        if returns_at <= departs_at:
            raise ValidationError({"returns_at": "The return must be after leaving."})
        if returns_at > departs_at + timedelta(days=MAX_RETURN_DAYS):
            raise ValidationError({"returns_at": f"The return must be within {MAX_RETURN_DAYS} days of leaving."})
    if "vehicle" in data or trip is None:
        vehicle = Vehicle.objects.filter(pk=_uuid(data.get("vehicle")), driver=driver).first()
    else:
        vehicle = trip.vehicle
    if vehicle is None or not dv.vehicle_current(vehicle):
        raise ValidationError({"vehicle": "Choose one of your checked cars with current registration, WoF and insurance."})
    seats = _int(data["seats_offered"], "seats_offered", "number of seats", 1, 7) if "seats_offered" in data or trip is None \
        else trip.seats_offered
    if seats > vehicle.passenger_seats:
        raise ValidationError({"seats_offered": f"This car has {vehicle.passenger_seats} passenger seats."})
    taken = seats_taken(trip) if trip is not None else 0
    if seats < taken:
        raise ValidationError({"seats_offered": f"{taken} seats are already accepted. Cancel a booking first to offer fewer."})
    share = _share(data["share_per_seat"]) if "share_per_seat" in data else (trip.share_per_seat if trip else None)
    if trip is not None and share != trip.share_per_seat and trip.bookings.filter(status__in=TAKEN).exists():
        raise ValidationError({"share_per_seat": "The share cannot change after a seat is accepted."})
    if "job" in data:
        job_id = data.get("job")
        job = None
        if job_id not in (None, ""):
            from .jobs import open_jobs

            job = open_jobs().filter(pk=_uuid(job_id)).first()
            if job is None:
                raise ValidationError({"job": "Choose an open farm job, or none."})
    else:
        job = trip.job if trip else None
    notes = _text(data, trip, "notes", "notes", 500)
    return {"origin": origin, "destination": destination, "pickup": pickup, "dropoff": dropoff, "departs_at": departs_at,
            "returns_at": returns_at, "vehicle": vehicle, "seats_offered": seats, "share_per_seat": share, "job": job, "notes": notes}


@transaction.atomic
def publish_trip(profile: StudentProfile, data: dict, *, actor=None) -> Trip:
    driver = _driver_for(profile)
    DriverProfile.objects.select_for_update().filter(pk=driver.pk).first()  # one new ride at a time per driver
    if Trip.objects.filter(driver=driver, status=T.PUBLISHED, departs_at__gt=timezone.now()).count() >= MAX_FUTURE_TRIPS:
        raise ValidationError(f"You can have up to {MAX_FUTURE_TRIPS} open rides. Cancel or finish one first.")
    values = _clean_trip(driver, data, None)
    trip = Trip.objects.create(driver=driver, status=T.PUBLISHED, published_at=timezone.now(), **values)
    audit("farmconnect.trip_publish", target=trip, actor=actor, metadata={"seats": trip.seats_offered, "free": trip.share_per_seat is None})
    return trip


NOTIFY_FIELDS = ("departs_at", "returns_at", "pickup", "dropoff")


@transaction.atomic
def change_trip(trip: Trip, data: dict, *, actor=None) -> Trip:
    trip = Trip.objects.select_for_update().get(pk=trip.pk)
    if trip.status != T.PUBLISHED or has_left(trip):
        raise ValidationError("This ride can no longer be changed.")
    _driver_for(trip.driver.student)
    values = _clean_trip(trip.driver, data, trip)
    changed = [k for k, v in values.items() if getattr(trip, k) != v]
    for key, value in values.items():
        setattr(trip, key, value)
    trip.save()
    if changed:
        audit("farmconnect.trip_change", target=trip, actor=actor, metadata={"fields": changed})
        if any(k in NOTIFY_FIELDS for k in changed):
            for booking in trip.bookings.filter(status__in=ACTIVE):
                schedule_email(booking, "trip_changed")
    return trip


@transaction.atomic
def cancel_trip(trip: Trip, reason, *, by: str, actor=None) -> Trip:
    """The driver or staff cancel a ride: every waiting or accepted seat is cancelled too."""
    text = _reason(reason)
    trip = Trip.objects.select_for_update().get(pk=trip.pk)
    if trip.status != T.PUBLISHED:
        raise ValidationError("This ride is already cancelled or completed.")
    now = timezone.now()
    trip.status, trip.cancel_reason, trip.cancelled_at = T.CANCELLED, text, now
    trip.save()
    for booking in trip.bookings.select_for_update().filter(status__in=ACTIVE):
        booking.status, booking.cancelled_at, booking.cancelled_by, booking.cancel_reason = B.CANCELLED, now, by, text
        booking.save()
        schedule_email(booking, "trip_cancelled")
    audit("farmconnect.trip_cancel", target=trip, actor=actor, metadata={"by": by})
    return trip


@transaction.atomic
def complete_trip(trip: Trip, *, actor=None) -> Trip:
    trip = Trip.objects.select_for_update().get(pk=trip.pk)
    if trip.status != T.PUBLISHED:
        raise ValidationError("This ride is already cancelled or completed.")
    now = timezone.now()
    if not has_left(trip, now):
        raise ValidationError("You can mark the ride completed after it has left.")
    trip.status, trip.completed_at = T.COMPLETED, now
    trip.save()
    trip.bookings.filter(status=B.ACCEPTED).update(status=B.COMPLETED, completed_at=now, updated_at=now)
    trip.bookings.filter(status=B.PENDING).update(status=B.CANCELLED, cancelled_at=now, cancelled_by=Booking.By.SYSTEM,
                                                  cancel_reason="The ride left before the driver answered.", updated_at=now)
    audit("farmconnect.trip_complete", target=trip, actor=actor)
    return trip


@transaction.atomic
def set_attendance(booking: Booking, value: str, *, actor=None) -> Booking:
    booking = Booking.objects.select_for_update().select_related("trip").get(pk=booking.pk)
    if value not in (B.COMPLETED, B.NO_SHOW):
        raise ValidationError({"status": "Choose completed or did not come."})
    if booking.trip.status != T.COMPLETED or booking.status not in (B.COMPLETED, B.NO_SHOW):
        raise ValidationError("Mark the ride completed first.")
    if timezone.now() > attendance_until(booking.trip):
        raise ValidationError(f"This can only be changed for {ATTENDANCE_DAYS} days after the ride.")
    if booking.status != value:
        booking.status = value
        booking.save()
        audit("farmconnect.booking_attendance", target=booking, actor=actor, metadata={"status": value})
    return booking


# ---------------------------------------------------------------------------
# Seats (the passenger asks, the driver answers)
# ---------------------------------------------------------------------------
def request_seats(profile: StudentProfile, trip: Trip, data: dict, *, actor=None) -> Booking:
    if profile.status != S.APPROVED:
        raise PermissionError(NOT_VERIFIED)
    seats = _int(data.get("seats", 1), "seats", "number of seats", 1, MAX_SEATS_PER_BOOKING)
    note = _text(data, None, "note", "note", 300)
    try:
        with transaction.atomic():
            trip = Trip.objects.select_for_update(of=("self",)).select_related("driver").get(pk=trip.pk)
            StudentProfile.objects.select_for_update().filter(pk=profile.pk).first()  # one request at a time per passenger
            if trip.status != T.PUBLISHED or has_left(trip):
                raise ValidationError("This ride is no longer taking requests.")
            if trip.driver.student_id == profile.pk:
                raise ValidationError("You cannot ask for a seat on your own ride.")
            if Booking.objects.filter(passenger=profile, status=B.PENDING, trip__departs_at__gt=timezone.now()).count() >= MAX_PENDING:
                raise TooMany(f"You have {MAX_PENDING} requests waiting for an answer. Wait for the drivers, or cancel one.")
            left = seats_left(trip)
            if seats > left:
                raise ValidationError({"seats": (f"Only {left} seat{'s are' if left != 1 else ' is'} left on this ride."
                                                if left else "This ride is full.")})
            share = trip.share_per_seat
            # one active booking per ride: the database refuses a second one (IntegrityError below -> 409)
            booking = Booking.objects.create(trip=trip, passenger=profile, seats=seats, note=note, share_per_seat=share,
                                             total=share * seats if share is not None else None,
                                             payment_status=P.NOT_PAID if share is not None else P.NOT_NEEDED)
            audit("farmconnect.booking_request", target=booking, actor=actor, metadata={"seats": seats})
            schedule_email(booking, "new_request")
    except IntegrityError:
        raise Conflict("You have already asked for a seat on this ride.") from None
    return booking


@transaction.atomic
def decide_booking(booking: Booking, accept, reason="", *, actor=None) -> Booking:
    if not isinstance(accept, bool):
        raise ValidationError({"accept": "Say accept true or false."})
    trip = Trip.objects.select_for_update().get(pk=booking.trip_id)  # the trip row first: seats are counted under this lock
    booking = Booking.objects.select_for_update().get(pk=booking.pk)
    if booking.status != B.PENDING:
        raise ValidationError("This request is already answered or cancelled.")
    if trip.status != T.PUBLISHED or has_left(trip):
        raise ValidationError("This ride is no longer taking requests.")
    now = timezone.now()
    if accept:
        if seats_taken(trip) + booking.seats > trip.seats_offered:
            raise Conflict("Not enough seats left.")
        booking.status = B.ACCEPTED
    else:
        text = str(reason or "").strip()
        if len(text) > 300:
            raise ValidationError({"reason": "Keep the reason to 300 characters."})
        booking.status, booking.reject_reason = B.REJECTED, text
    booking.decided_at = now
    booking.save()
    audit("farmconnect.booking_decision", target=booking, actor=actor, metadata={"accepted": accept})
    schedule_email(booking, "accepted" if accept else "rejected")
    return booking


@transaction.atomic
def cancel_booking(booking: Booking, reason, *, by: str, actor=None) -> Booking:
    text = _reason(reason)
    Trip.objects.select_for_update().filter(pk=booking.trip_id).first()
    booking = Booking.objects.select_for_update().select_related("trip").get(pk=booking.pk)
    allowed = ACTIVE if by == Booking.By.PASSENGER else (B.ACCEPTED,)
    if booking.status not in allowed:
        raise ValidationError("This seat can no longer be cancelled." if by == Booking.By.PASSENGER
                              else "Only accepted seats can be cancelled. Turn down a waiting request instead.")
    now = timezone.now()
    if has_left(booking.trip, now):
        raise ValidationError("The ride has already left.")
    booking.late_cancel = booking.status == B.ACCEPTED and booking.trip.departs_at - now <= timedelta(hours=LATE_HOURS)
    booking.status, booking.cancelled_at, booking.cancelled_by, booking.cancel_reason = B.CANCELLED, now, by, text
    booking.save()
    audit("farmconnect.booking_cancel", target=booking, actor=actor, metadata={"by": by, "late": booking.late_cancel})
    schedule_email(booking, "cancelled_by_passenger" if by == Booking.By.PASSENGER else "cancelled_by_driver")
    return booking


@transaction.atomic
def mark_payment(booking: Booking, value, method="", *, actor=None) -> Booking:
    booking = Booking.objects.select_for_update().get(pk=booking.pk)
    if booking.payment_status == P.NOT_NEEDED:
        raise ValidationError("This is a free ride: there is nothing to pay.")
    if booking.status not in TAKEN:
        raise ValidationError("Only accepted or completed seats can be marked paid.")
    if value == P.PAID:
        if method not in (Booking.Method.CASH, Booking.Method.BANK_TRANSFER, Booking.Method.OTHER):
            raise ValidationError({"method": "Choose how it was paid: cash, bank transfer or other."})
    elif value == P.NOT_PAID:
        method = ""
    else:
        raise ValidationError({"status": "Choose paid or not paid."})
    booking.payment_status, booking.payment_method = value, method
    booking.payment_marked_by, booking.payment_marked_at = actor, timezone.now()
    booking.save()
    audit("farmconnect.booking_payment", target=booking, actor=actor, metadata={"status": value, "method": method})
    return booking


def contact_for(booking: Booking, other: StudentProfile, now: datetime | None = None) -> str | None:
    """The other person's NZ mobile, only for an accepted (or completed) seat until 2 days after the ride."""
    if booking.status not in TAKEN:
        return None
    if (now or timezone.now()) > trip_end(booking.trip) + timedelta(days=CONTACT_DAYS):
        return None
    return other.nz_mobile or None


def expire_pending(now: datetime | None = None) -> int:
    """Requests nobody answered before the ride left are cancelled (lazily on reads, and by the daily job)."""
    now = now or timezone.now()
    return Booking.objects.filter(status=B.PENDING, trip__departs_at__lte=now).update(
        status=B.CANCELLED, cancelled_at=now, cancelled_by=Booking.By.SYSTEM,
        cancel_reason="The ride left before the driver answered.", updated_at=now)


def close_for_account(profile: StudentProfile) -> None:
    """Closing an account: the person's open rides and seats are cancelled (nobody waits for someone who left)."""
    now = timezone.now()
    reason = "The account was closed."
    for trip in Trip.objects.select_for_update().filter(driver__student=profile, status=T.PUBLISHED):
        trip.status, trip.cancel_reason, trip.cancelled_at = T.CANCELLED, reason, now
        trip.save()
        for booking in trip.bookings.filter(status__in=ACTIVE):
            booking.status, booking.cancelled_at, booking.cancelled_by, booking.cancel_reason = B.CANCELLED, now, Booking.By.SYSTEM, reason
            booking.save()
            schedule_email(booking, "trip_cancelled")
    for booking in Booking.objects.select_for_update().filter(passenger=profile, status__in=ACTIVE):
        booking.status, booking.cancelled_at, booking.cancelled_by, booking.cancel_reason = B.CANCELLED, now, Booking.By.SYSTEM, reason
        booking.save()
        schedule_email(booking, "cancelled_by_passenger")


# ---------------------------------------------------------------------------
# Emails
# ---------------------------------------------------------------------------
SUBJECTS = {
    "new_request": "Someone asked for a seat on your ride",
    "accepted": "Your seat is accepted",
    "rejected": "Your seat request was not accepted",
    "cancelled_by_passenger": "A passenger cancelled their seat",
    "cancelled_by_driver": "The driver cancelled your seat",
    "trip_changed": "Your ride has changed",
    "trip_cancelled": "Your ride is cancelled",
}
TO_DRIVER = ("new_request", "cancelled_by_passenger")


def schedule_email(booking: Booking, kind: str) -> None:
    from .services import _quiet

    if _quiet.get():
        return
    schema, pk = connection.schema_name, str(booking.pk)

    def start():
        from .tasks import booking_email_task

        booking_email_task.delay(schema, pk, kind)

    transaction.on_commit(start)


def _ride_text(trip: Trip) -> str:
    when = timezone.localtime(trip.departs_at).strftime("%a %d %b %Y, %I:%M %p").replace(" 0", " ")
    return f"{trip.origin.name} to {trip.destination.name}, leaving {when} (New Zealand time) from {trip.pickup}"


def email_body(booking: Booking, kind: str, link_base: str) -> str:
    trip = booking.trip
    to_driver = kind in TO_DRIVER
    person = trip.driver.student if to_driver else booking.passenger
    page = f"{link_base}/app/student/trips/{trip.pk}" if to_driver else f"{link_base}/app/student/bookings"
    seats = f"{booking.seats} seat{'s' if booking.seats != 1 else ''}"
    texts = {
        "new_request": f"{booking.passenger.public_username} asked for {seats} on your ride. Accept or turn it down on your trips page.",
        "accepted": f"The driver accepted your request for {seats}. You can now see the driver's phone number on your rides page.",
        "rejected": f"The driver did not accept your request for {seats}." + (f"\nReason: {booking.reject_reason}" if booking.reject_reason else ""),
        "cancelled_by_passenger": f"{booking.passenger.public_username} cancelled {seats}.\nReason: {booking.cancel_reason}",
        "cancelled_by_driver": f"The driver cancelled your {seats}.\nReason: {booking.cancel_reason}",
        "trip_changed": "The driver changed the time or the pickup or drop-off place. Check the new details.",
        "trip_cancelled": f"This ride is cancelled.\nReason: {booking.cancel_reason or trip.cancel_reason}",
    }
    return (f"Kia ora {person.first_name},\n\n{texts[kind]}\n\nRide: {_ride_text(trip)}\n\nYour page: {page}\n\n{NOTICE}\n")


def send_email(booking: Booking, kind: str) -> bool:
    from django.core.mail import send_mail

    from apps.health.services import current_tenant
    from apps.tenants.domains import main_address, site_url

    profile = booking.trip.driver.student if kind in TO_DRIVER else booking.passenger
    if profile.status == S.CLOSED or not profile.user.is_active:
        return False
    tenant = current_tenant()
    base = site_url(main_address(tenant), None, "").rstrip("/") if tenant else ""
    try:
        send_mail(SUBJECTS[kind], email_body(booking, kind, base), None, [profile.user.email])
    except Exception:  # noqa: BLE001 - an email problem must not break anything
        log.exception("FarmConnect ride email could not be sent")
        audit("farmconnect.email_failed", target=profile, metadata={"kind": f"ride_{kind}"})
        return False
    audit("farmconnect.email_sent", target=profile, metadata={"kind": f"ride_{kind}"})
    return True
