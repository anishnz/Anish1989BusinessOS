"""
Task F.2: weekly availability, exceptions, work preferences and hours (D-190 to D-193).

- Students keep their own weekly time slots (exact start and end times, several
  a day, never overlapping) and date exceptions. Only verified students may
  change them; the platform never promises work or hours.
- Desired hours are a wish on the profile. Scheduled and actual hours are
  separate values on WorkHoursRecord, entered by staff only; the student sees
  them and can flag a wrong entry. A staff change clears the flag.
- No visa-hour rule is built in (D-191): the pages only show a notice.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.audit.services import audit

from .models import Availability, AvailabilityException, Region, StudentProfile, WorkHoursRecord

S = StudentProfile.Status
MAX_SLOTS = 21
MAX_EXCEPTION_DAYS = 120
MAX_WEEKLY_HOURS = Decimal("80")
MAX_DAY_HOURS = Decimal("24")
HISTORY_WEEKS = 26
NOT_VERIFIED = "Your account must be verified first."
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


# ---------------------------------------------------------------------------
# Reading values
# ---------------------------------------------------------------------------
def _time(value, key: str, label: str) -> time:
    text = str(value or "").strip()
    try:
        parsed = datetime.strptime(text, "%H:%M").time()
    except ValueError:
        raise ValidationError({key: f"Enter the {label} as HH:MM, for example 08:30."})
    return parsed


def _date(value, key: str, label: str, *, required: bool) -> date | None:
    if value in (None, ""):
        if required:
            raise ValidationError({key: f"Enter the {label}."})
        return None
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        raise ValidationError({key: f"Enter the {label} as YYYY-MM-DD."})


def _hours(value, key: str, label: str, top: Decimal) -> Decimal | None:
    if value in (None, ""):
        return None
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        raise ValidationError({key: f"Enter the {label} as a number."})
    if not number.is_finite() or number < 0 or number > top:
        raise ValidationError({key: f"The {label} must be between 0 and {top}."})
    if (number * 4) % 1:
        raise ValidationError({key: f"Use quarter hours for the {label} (for example 7.25 or 7.5)."})
    return number.quantize(Decimal("0.01"))


def _text(value, key: str, limit: int) -> str:
    text = str(value or "").strip()
    if len(text) > limit:
        raise ValidationError({key: f"Keep it to {limit} characters."})
    return text


def hours_text(value: Decimal | None) -> str | None:
    return None if value is None else f"{value:.2f}"


def slot_hours(start: time, end: time) -> Decimal:
    minutes = (end.hour * 60 + end.minute) - (start.hour * 60 + start.minute)
    return (Decimal(minutes) / 60).quantize(Decimal("0.01"))


def require_verified(profile: StudentProfile) -> None:
    if profile.status != S.APPROVED:
        raise PermissionError(NOT_VERIFIED)


def _lock(profile: StudentProfile) -> StudentProfile:
    """One change at a time per student, so two tabs cannot add overlapping slots."""
    return StudentProfile.objects.select_for_update().get(pk=profile.pk)


# ---------------------------------------------------------------------------
# Preferences
# ---------------------------------------------------------------------------
@transaction.atomic
def update_preferences(profile: StudentProfile, data: dict, *, actor=None) -> StudentProfile:
    require_verified(profile)
    profile = _lock(profile)
    changed = []
    if "preferred_region" in data:
        value = data.get("preferred_region")
        region = None
        if value not in (None, ""):
            region = Region.objects.filter(pk=value if str(value).isdigit() else None, active=True).first()
            if region is None:
                raise ValidationError({"preferred_region": "Choose a region from the list."})
        if region != profile.preferred_region:
            profile.preferred_region = region
            changed.append("preferred_region")
    if "desired_weekly_hours" in data:
        hours = _hours(data.get("desired_weekly_hours"), "desired_weekly_hours", "hours you would like each week", MAX_WEEKLY_HOURS)
        if hours is not None and hours == 0:
            raise ValidationError({"desired_weekly_hours": "Enter more than 0 hours, or leave it empty."})
        if hours != profile.desired_weekly_hours:
            profile.desired_weekly_hours = hours
            changed.append("desired_weekly_hours")
    if "available_from" in data:
        start = _date(data.get("available_from"), "available_from", "start date", required=False)
        if start != profile.available_from:
            profile.available_from = start
            changed.append("available_from")
    if changed:
        profile.save(update_fields=changed + ["updated_at"])
        audit("farmconnect.preferences_update", target=profile, actor=actor, metadata={"fields": sorted(changed)})
    return profile


# ---------------------------------------------------------------------------
# Weekly slots
# ---------------------------------------------------------------------------
def _ranges_meet(a_from, a_until, b_from, b_until) -> bool:
    """Do two date ranges share a day? None means open-ended."""
    return (a_until is None or b_from is None or b_from <= a_until) and (b_until is None or a_from is None or a_from <= b_until)


def _clean_slot(profile: StudentProfile, data: dict, slot: Availability | None) -> dict:
    current = slot or Availability(student=profile)
    raw_day = data.get("weekday", current.weekday)
    try:
        weekday = int(raw_day)
    except (TypeError, ValueError):
        raise ValidationError({"weekday": "Choose a day of the week."})
    if not 0 <= weekday <= 6 or isinstance(raw_day, bool):
        raise ValidationError({"weekday": "Choose a day of the week."})
    start = _time(data.get("start_time"), "start_time", "start time") if "start_time" in data or slot is None else current.start_time
    end = _time(data.get("end_time"), "end_time", "end time") if "end_time" in data or slot is None else current.end_time
    if end <= start:
        raise ValidationError({"end_time": "The end time must be after the start time."})
    valid_from = _date(data["effective_from"], "effective_from", "first date", required=False) if "effective_from" in data else current.effective_from
    valid_until = _date(data["effective_until"], "effective_until", "last date", required=False) if "effective_until" in data else current.effective_until
    if valid_from and valid_until and valid_until < valid_from:
        raise ValidationError({"effective_until": "The last date must be on or after the first date."})
    others = Availability.objects.filter(student=profile, weekday=weekday, start_time__lt=end, end_time__gt=start)
    if slot is not None:
        others = others.exclude(pk=slot.pk)
    for other in others:
        if _ranges_meet(valid_from, valid_until, other.effective_from, other.effective_until):
            raise ValidationError({"start_time": f"This overlaps your {WEEKDAYS[weekday]} time "
                                                 f"{other.start_time:%H:%M} to {other.end_time:%H:%M}."})
    return {"weekday": weekday, "start_time": start, "end_time": end, "effective_from": valid_from, "effective_until": valid_until}


@transaction.atomic
def add_slot(profile: StudentProfile, data: dict, *, actor=None) -> Availability:
    require_verified(profile)
    profile = _lock(profile)
    if Availability.objects.filter(student=profile).count() >= MAX_SLOTS:
        raise ValidationError({"weekday": f"You can keep up to {MAX_SLOTS} time slots. Remove one first."})
    return Availability.objects.create(student=profile, **_clean_slot(profile, data, None))


@transaction.atomic
def change_slot(slot: Availability, data: dict, *, actor=None) -> Availability:
    require_verified(slot.student)
    profile = _lock(slot.student)
    slot = Availability.objects.get(pk=slot.pk)
    for field, value in _clean_slot(profile, data, slot).items():
        setattr(slot, field, value)
    slot.save()
    return slot


def delete_slot(slot: Availability, *, actor=None) -> None:
    require_verified(slot.student)
    slot.delete()


def active_slots(profile: StudentProfile, today: date | None = None):
    today = today or timezone.localdate()
    return [s for s in profile.availability.all()
            if (s.effective_from is None or s.effective_from <= today) and (s.effective_until is None or s.effective_until >= today)]


def weekly_hours(profile: StudentProfile, today: date | None = None) -> Decimal:
    return sum((slot_hours(s.start_time, s.end_time) for s in active_slots(profile, today)), Decimal("0.00"))


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------
def _clean_exception(data: dict, current: AvailabilityException | None) -> dict:
    current = current or AvailabilityException()

    def pick(key):
        return data[key] if key in data else getattr(current, key)

    start = _date(pick("start_date"), "start_date", "first date", required=True)
    end = _date(pick("end_date"), "end_date", "last date", required=True)
    if end < start:
        raise ValidationError({"end_date": "The last date must be on or after the first date."})
    if (end - start).days + 1 > MAX_EXCEPTION_DAYS:
        raise ValidationError({"end_date": f"Keep one change to {MAX_EXCEPTION_DAYS} days or fewer."})
    if end < timezone.localdate():
        raise ValidationError({"end_date": "The dates are in the past."})
    kind = pick("kind")
    if kind not in AvailabilityException.Kind.values:
        raise ValidationError({"kind": "Choose Not available or Extra time available."})
    reason = pick("reason")
    if reason not in AvailabilityException.Reason.values:
        raise ValidationError({"reason": "Choose a reason."})
    raw_start, raw_end = pick("start_time"), pick("end_time")
    if (raw_start in (None, "")) != (raw_end in (None, "")):
        raise ValidationError({"end_time": "Enter both times, or leave both empty."})
    start_time = end_time = None
    if raw_start not in (None, ""):
        start_time = raw_start if isinstance(raw_start, time) else _time(raw_start, "start_time", "start time")
        end_time = raw_end if isinstance(raw_end, time) else _time(raw_end, "end_time", "end time")
        if end_time <= start_time:
            raise ValidationError({"end_time": "The end time must be after the start time."})
    elif kind == AvailabilityException.Kind.AVAILABLE:
        raise ValidationError({"start_time": "Enter the extra time you are available (start and end)."})
    return {"start_date": start, "end_date": end, "kind": kind, "reason": reason, "start_time": start_time, "end_time": end_time,
            "note": _text(pick("note"), "note", 200)}


def _not_past(exception: AvailabilityException) -> None:
    if exception.end_date < timezone.localdate():
        raise ValidationError({"end_date": "This change is in the past and cannot be changed."})


@transaction.atomic
def add_exception(profile: StudentProfile, data: dict, *, actor=None) -> AvailabilityException:
    require_verified(profile)
    profile = _lock(profile)
    return AvailabilityException.objects.create(student=profile, **_clean_exception(data, None))


@transaction.atomic
def change_exception(exception: AvailabilityException, data: dict, *, actor=None) -> AvailabilityException:
    require_verified(exception.student)
    _not_past(exception)
    for field, value in _clean_exception(data, exception).items():
        setattr(exception, field, value)
    exception.save()
    return exception


def delete_exception(exception: AvailabilityException, *, actor=None) -> None:
    require_verified(exception.student)
    _not_past(exception)
    exception.delete()


# ---------------------------------------------------------------------------
# Hours (staff enter, the student sees and can flag)
# ---------------------------------------------------------------------------
def _clean_hours(data: dict, current: WorkHoursRecord | None) -> dict:
    current = current or WorkHoursRecord()

    def pick(key):
        return data[key] if key in data else getattr(current, key)

    day = _date(pick("date"), "date", "date", required=True)
    scheduled = _hours(pick("scheduled_hours"), "scheduled_hours", "scheduled hours", MAX_DAY_HOURS)
    actual = _hours(pick("actual_hours"), "actual_hours", "actual hours", MAX_DAY_HOURS)
    if scheduled is None and actual is None:
        raise ValidationError({"scheduled_hours": "Enter the scheduled hours, the actual hours, or both."})
    if actual is not None and day > timezone.localdate():
        raise ValidationError({"actual_hours": "Actual hours cannot be for a future date."})
    out = {"date": day, "scheduled_hours": scheduled, "actual_hours": actual, "note": _text(pick("note"), "note", 300)}
    if "job" in data:  # task F.3: optionally the job the hours were for
        out["job"] = None
        if data["job"] not in (None, ""):
            from .jobs import _uuid
            from .models import Job

            job_id = _uuid(data["job"])
            out["job"] = Job.objects.filter(pk=job_id).first() if job_id else None
            if out["job"] is None:
                raise ValidationError({"job": "Choose a job from the list."})
    return out


def _audit_values(record: WorkHoursRecord) -> dict:
    return {"date": record.date.isoformat(), "scheduled": hours_text(record.scheduled_hours), "actual": hours_text(record.actual_hours)}


@transaction.atomic
def add_hours(profile: StudentProfile, data: dict, *, actor=None) -> WorkHoursRecord:
    if profile.status == S.CLOSED:
        raise ValidationError({"date": "This account is closed."})
    record = WorkHoursRecord.objects.create(student=profile, created_by=actor, updated_by=actor, **_clean_hours(data, None))
    audit("farmconnect.hours_add", target=record, actor=actor, metadata=_audit_values(record))
    return record


@transaction.atomic
def change_hours(record: WorkHoursRecord, data: dict, *, actor=None) -> WorkHoursRecord:
    record = WorkHoursRecord.objects.select_for_update(of=("self",)).get(pk=record.pk)
    before = _audit_values(record)
    for field, value in _clean_hours(data, record).items():
        setattr(record, field, value)
    was_flagged = record.flagged
    record.flagged, record.updated_by = False, actor
    record.save()
    after = _audit_values(record)
    audit("farmconnect.hours_change", target=record, actor=actor,
          changes={k: [before[k], after[k]] for k in after if before[k] != after[k]}, metadata={"cleared_flag": was_flagged})
    return record


def delete_hours(record: WorkHoursRecord, *, actor=None) -> None:
    audit("farmconnect.hours_delete", target=record, actor=actor, metadata=_audit_values(record))
    record.delete()


@transaction.atomic
def flag_hours(record: WorkHoursRecord, note, *, actor=None) -> WorkHoursRecord:
    text = str(note or "").strip()
    if len(text) < 3 or len(text) > 300:
        raise ValidationError({"note": "Say what is wrong (3 to 300 characters)."})
    record = WorkHoursRecord.objects.select_for_update(of=("self",)).get(pk=record.pk)
    record.flagged, record.flag_note, record.flagged_at = True, text, timezone.now()
    record.save(update_fields=["flagged", "flag_note", "flagged_at", "updated_at"])
    audit("farmconnect.hours_flag", target=record, actor=actor, metadata={"date": record.date.isoformat()})
    return record


def week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


def hours_history(profile: StudentProfile, today: date | None = None) -> tuple[list[WorkHoursRecord], list[dict]]:
    """Records of the last 26 weeks (newest first) and the totals for each week that has any."""
    first = week_start(today or timezone.localdate()) - timedelta(weeks=HISTORY_WEEKS - 1)
    records = list(WorkHoursRecord.objects.filter(student=profile, date__gte=first).select_related("created_by", "updated_by", "job")
                   .order_by("-date", "-created_at"))
    weeks: dict[date, dict] = {}
    for record in records:
        week = weeks.setdefault(week_start(record.date), {"scheduled": Decimal("0.00"), "actual": Decimal("0.00")})
        week["scheduled"] += record.scheduled_hours or 0
        week["actual"] += record.actual_hours or 0
    rows = [{"week_start": start.isoformat(), "scheduled": hours_text(v["scheduled"]), "actual": hours_text(v["actual"])}
            for start, v in sorted(weeks.items(), reverse=True)]
    return records, rows
