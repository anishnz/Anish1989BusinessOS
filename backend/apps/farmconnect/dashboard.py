"""
FarmConnect dashboards (task F.8a): the staff dashboard and each student's (and driver's) own numbers.

Read-only counts and sums. Never names, phone numbers, licence numbers or plates. Weeks start on Monday in
New Zealand time (settings.TIME_ZONE = Pacific/Auckland): a booking at 23:30 on a Sunday in Auckland belongs to that
week, even though it is already Monday in UTC. Data is fetched in a few flat queries and bucketed in Python
(at most 26 weeks), so the number of queries does not grow with the data.
"""
from __future__ import annotations

from collections import Counter
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.db.models import Count, Q
from django.utils import timezone

from . import availability as av
from . import drivers as drv
from . import jobs as jb
from .models import (
    Booking,
    DriverProfile,
    JobApplication,
    StudentDocument,
    StudentProfile,
    Trip,
    Vehicle,
    WorkHoursRecord,
)

DEFAULT_WEEKS = 12
MIN_WEEKS, MAX_WEEKS = 4, 26
SOON_DAYS = 30
SEATED = (Booking.Status.ACCEPTED, Booking.Status.COMPLETED, Booking.Status.NO_SHOW)


def parse_weeks(value) -> int:
    """The ?weeks= value, 4 to 26 (default 12). ValueError for anything else."""
    if value in (None, ""):
        return DEFAULT_WEEKS
    weeks = int(str(value))
    if not MIN_WEEKS <= weeks <= MAX_WEEKS:
        raise ValueError("out of range")
    return weeks


def week_list(n: int, today: date | None = None) -> list[date]:
    """The last n week starts (Mondays), oldest first, ending with the current week."""
    current = av.week_start(today or timezone.localdate())
    return [current - timedelta(weeks=n - 1 - i) for i in range(n)]


def _start(weeks: list[date]) -> datetime:
    """The first moment of the first week, in New Zealand time."""
    return timezone.make_aware(datetime.combine(weeks[0], time.min))


def _end(weeks: list[date]) -> datetime:
    """The first moment after the current week, in New Zealand time."""
    return timezone.make_aware(datetime.combine(weeks[-1] + timedelta(days=7), time.min))


def _day(value) -> date:
    return timezone.localtime(value).date() if isinstance(value, datetime) else value


def _index(weeks: list[date], value) -> int | None:
    """Which week a date or datetime falls in (NZ time), or None when outside the weeks."""
    offset = (av.week_start(_day(value)) - weeks[0]).days // 7
    return offset if 0 <= offset < len(weeks) else None


def per_week(weeks: list[date], values, amounts=None) -> list:
    """Count values (or add their amounts) per week."""
    totals = [Decimal("0") if amounts is not None else 0 for _ in weeks]
    for position, value in enumerate(values):
        if value is None:
            continue
        i = _index(weeks, value)
        if i is not None:
            totals[i] += (amounts[position] or 0) if amounts is not None else 1
    return totals


def _money(value) -> str:
    return f"{Decimal(value or 0):.2f}"


def _by_status(rows, choices) -> dict:
    counts = {value: 0 for value in choices.values}
    for row in rows:
        counts[row["status"]] = row["n"]
    return counts


def _percent(part, whole) -> int | None:
    return round(part * 100 / whole) if whole else None


def _hours(weeks: list[date], records) -> dict:
    rows = list(records.filter(date__gte=weeks[0], date__lt=weeks[-1] + timedelta(days=7))
                .values_list("date", "scheduled_hours", "actual_hours"))
    days = [r[0] for r in rows]
    return {"scheduled_per_week": [_money(v) for v in per_week(weeks, days, [r[1] for r in rows])],
            "actual_per_week": [_money(v) for v in per_week(weeks, days, [r[2] for r in rows])]}


def _can_offer_count(today: date) -> int:
    approved = (DriverProfile.objects.filter(status=DriverProfile.Status.APPROVED)
                .select_related("student").prefetch_related("vehicles"))
    return sum(1 for driver in approved if drv.can_publish_trips(driver, today))


# ---------------------------------------------------------------------------
# Staff dashboard
# ---------------------------------------------------------------------------
def staff_dashboard(weeks_count: int = DEFAULT_WEEKS) -> dict:
    today = timezone.localdate()
    soon = today + timedelta(days=SOON_DAYS)
    weeks = week_list(weeks_count, today)
    start, end = _start(weeks), _end(weeks)

    # Students
    students = StudentProfile.objects
    joined = list(students.filter(created_at__gte=start, created_at__lt=end).values_list("created_at", flat=True))
    verified = list(students.filter(verified_at__gte=start, verified_at__lt=end).values_list("verified_at", flat=True))
    ids = StudentDocument.objects.filter(kind=StudentDocument.Kind.STUDENT_ID)
    id_counts = ids.aggregate(
        waiting=Count("pk", filter=Q(status=StudentDocument.Status.UNDER_REVIEW)),
        expiring=Count("pk", filter=Q(status=StudentDocument.Status.APPROVED, expires_on__gte=today, expires_on__lte=soon)))

    # Drivers and cars
    driver_rows = DriverProfile.objects.values("status").annotate(n=Count("pk")).order_by()
    car_rows = Vehicle.objects.values("status").annotate(n=Count("pk")).order_by()
    licences_soon = DriverProfile.objects.filter(status=DriverProfile.Status.APPROVED, licence_expires__gte=today,
                                                 licence_expires__lte=soon).count()
    cars_soon = Vehicle.objects.filter(status=Vehicle.Status.APPROVED).filter(
        Q(rego_expires__gte=today, rego_expires__lte=soon) | Q(wof_expires__gte=today, wof_expires__lte=soon)).count()

    # Jobs and applications
    applied = list(JobApplication.objects.filter(applied_at__gte=start, applied_at__lt=end).values_list("applied_at", flat=True))
    application_rows = JobApplication.objects.values("status").annotate(n=Count("pk")).order_by()

    # Rides in the period (by departure week)
    trips = list(Trip.objects.filter(departs_at__gte=start, departs_at__lt=end)
                 .values_list("pk", "status", "departs_at", "seats_offered", "origin__name", "destination__name"))
    trip_week = {pk: departs for pk, _status, departs, *_ in trips}
    trip_status = {pk: status for pk, status, *_ in trips}
    by_trip_status = {s: per_week(weeks, [t[2] for t in trips if t[1] == s]) for s in Trip.Status.values}
    live = [t for t in trips if t[1] != Trip.Status.CANCELLED]
    bookings = list(Booking.objects.filter(trip_id__in=list(trip_week))
                    .values_list("trip_id", "status", "seats", "late_cancel", "payment_status"))
    seated = [b for b in bookings if b[1] in SEATED]
    completed_trips = [t for t in trips if t[1] == Trip.Status.COMPLETED]
    filled = sum(b[2] for b in seated if trip_status[b[0]] == Trip.Status.COMPLETED)
    offered_done = sum(t[3] for t in completed_trips)
    booking_counts = Counter(b[1] for b in bookings)
    routes = Counter((t[4], t[5]) for t in live)
    payments = Counter(b[4] for b in seated)

    return {
        "as_of": timezone.localtime().isoformat(timespec="seconds"),
        "weeks": [w.isoformat() for w in weeks],
        "students": {
            "by_status": _by_status(students.values("status").annotate(n=Count("pk")).order_by(), StudentProfile.Status),
            "joined_per_week": per_week(weeks, joined),
            "verified_per_week": per_week(weeks, verified),
            "ids_waiting": id_counts["waiting"],
            "ids_expiring_30_days": id_counts["expiring"],
        },
        "drivers": {
            "by_status": _by_status(driver_rows, DriverProfile.Status),
            "cars_by_status": _by_status(car_rows, Vehicle.Status),
            "licences_expiring_30_days": licences_soon,
            "cars_rego_or_wof_expiring_30_days": cars_soon,
            "can_offer_rides": _can_offer_count(today),
        },
        "jobs": {
            "open": jb.open_jobs(today).count(),
            "applications_by_status": _by_status(application_rows, JobApplication.Status),
            "applications_per_week": per_week(weeks, applied),
        },
        "rides": {
            "trips_per_week": by_trip_status,
            "seats_offered_per_week": [int(v) for v in per_week(weeks, [t[2] for t in live], [t[3] for t in live])],
            "seats_booked_per_week": [int(v) for v in per_week(weeks, [trip_week[b[0]] for b in seated], [b[2] for b in seated])],
            "fill_rate_percent": _percent(filled, offered_done),  # None when no ride was completed (no seats)
            "bookings_by_status": {s: booking_counts.get(s, 0) for s in Booking.Status.values},
            "no_shows": booking_counts.get(Booking.Status.NO_SHOW, 0),
            "late_cancels": sum(1 for b in bookings if b[3]),
            "top_routes": [{"from": f, "to": t, "trips": n}
                           for (f, t), n in sorted(routes.items(), key=lambda kv: (-kv[1], kv[0][0], kv[0][1]))[:5]],
            "payments": {p: payments.get(p, 0) for p in Booking.Payment.values},
        },
        "hours": _hours(weeks, WorkHoursRecord.objects),
    }


# ---------------------------------------------------------------------------
# A student's (and driver's) own dashboard
# ---------------------------------------------------------------------------
def _driver_part(profile: StudentProfile, weeks: list[date], today: date) -> dict | None:
    driver = drv.driver_of(profile)
    if driver is None:
        return None
    driver = (DriverProfile.objects.select_related("student").prefetch_related("vehicles").get(pk=driver.pk))
    now = timezone.now()
    trips = list(driver.trips.values_list("pk", "status", "departs_at", "seats_offered"))
    done = [t for t in trips if t[1] == Trip.Status.COMPLETED]
    done_ids = [t[0] for t in done]
    bookings = list(Booking.objects.filter(trip__driver=driver, status__in=SEATED)
                    .values_list("trip_id", "status", "seats", "payment_status", "total"))
    filled = sum(b[2] for b in bookings if b[0] in done_ids)
    carried = sum(b[2] for b in bookings if b[1] == Booking.Status.COMPLETED)
    offered = sum(t[3] for t in done)
    paid = [b for b in bookings if b[3] == Booking.Payment.PAID]

    dates = []
    if driver.licence_expires:
        dates.append(("licence", driver.licence_expires))
    for car in driver.vehicles.all():
        if car.status in (Vehicle.Status.APPROVED, Vehicle.Status.EXPIRED):
            dates += [("rego", car.rego_expires), ("wof", car.wof_expires)]
    nearest = min(dates, key=lambda d: d[1]) if dates else None

    return {
        "status": driver.status,
        "can_publish_trips": drv.can_publish_trips(driver, today),
        "trips": {
            "upcoming": sum(1 for t in trips if t[1] == Trip.Status.PUBLISHED and t[2] > now),
            "completed": len(done),
            "cancelled": sum(1 for t in trips if t[1] == Trip.Status.CANCELLED),
        },
        "trips_per_week": per_week(weeks, [t[2] for t in done]),
        "seats_offered_total": offered,
        "seats_filled_total": filled,
        "passengers_carried": carried,
        "fill_rate_percent": _percent(filled, offered),  # None when no ride was completed
        "payments": {"paid": len(paid), "not_paid": sum(1 for b in bookings if b[3] == Booking.Payment.NOT_PAID)},
        "shares_paid_total": _money(sum((b[4] or 0) for b in paid)),
        "next_expiry": ({"what": nearest[0], "date": nearest[1].isoformat(), "days": (nearest[1] - today).days}
                        if nearest else None),
    }


def my_dashboard(profile: StudentProfile) -> dict:
    today = timezone.localdate()
    weeks = week_list(DEFAULT_WEEKS, today)
    now = timezone.now()
    applications = profile.applications.values("status").annotate(n=Count("pk")).order_by()
    bookings = list(profile.bookings.values_list("status", "late_cancel", "trip__departs_at"))
    return {
        "as_of": timezone.localtime().isoformat(timespec="seconds"),
        "weeks": [w.isoformat() for w in weeks],
        "student": {
            "status": profile.status,
            "desired_weekly_hours": av.hours_text(profile.desired_weekly_hours),
            "available_hours_per_week": av.hours_text(av.weekly_hours(profile, today)),
            "hours": _hours(weeks, profile.hours),
            "applications_by_status": _by_status(applications, JobApplication.Status),
            "rides": {
                "upcoming": sum(1 for s, _l, departs in bookings if s == Booking.Status.ACCEPTED and departs > now),
                "completed": sum(1 for b in bookings if b[0] == Booking.Status.COMPLETED),
                "no_shows": sum(1 for b in bookings if b[0] == Booking.Status.NO_SHOW),
                "late_cancels": sum(1 for b in bookings if b[1]),
                "waiting": sum(1 for s, _l, departs in bookings if s == Booking.Status.PENDING and departs > now),
            },
        },
        "driver": _driver_part(profile, weeks, today),
    }

