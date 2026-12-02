"""
Task F.3: farms, job listings and applications (D-194 to D-198).

- Farms and jobs are kept by staff (no employer logins in Phase 1). Farm
  contact details are for staff only; students apply through FarmConnect.
- Students see only open jobs of published farms, and only when logged in.
  "Open" = published, not ended, and the application deadline (if any) not passed.
- A student with a checked email may apply; a job marked "Verified students
  only" (the default) takes only verified students. One active application per
  student and job; at most 20 applications a day.
- Pay is free text as the farm gave it: never a promise. Accepting an
  application does not add hours (staff may link an hours entry to a job).
"""
from __future__ import annotations

import logging
import re
import uuid as uuidlib
from datetime import date

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.db import IntegrityError, connection, transaction
from django.db.models import Q
from django.utils import timezone

from apps.audit.services import audit

from .models import ApplicationEvent, Farm, Job, JobApplication, Region, StudentProfile

log = logging.getLogger(__name__)
S = StudentProfile.Status
A = JobApplication.Status
MAX_PER_DAY = 20
ACTIVE = [A.APPLIED, A.UNDER_REVIEW, A.SHORTLISTED, A.ACCEPTED, A.COMPLETED]
CAN_APPLY = {S.PENDING_DOCUMENTS, S.UNDER_REVIEW, S.APPROVED}
WITHDRAWABLE = {A.APPLIED, A.UNDER_REVIEW, A.SHORTLISTED}
MOVES = {
    A.APPLIED: {A.UNDER_REVIEW, A.SHORTLISTED, A.REJECTED},
    A.UNDER_REVIEW: {A.SHORTLISTED, A.ACCEPTED, A.REJECTED},
    A.SHORTLISTED: {A.ACCEPTED, A.REJECTED},
    A.ACCEPTED: {A.COMPLETED, A.REJECTED},
}
EMAILED = {A.APPLIED, A.SHORTLISTED, A.ACCEPTED, A.REJECTED}
# Fields a student sees: a change while published makes a new version (applications keep the version they saw)
STUDENT_FIELDS = ["farm_id", "title", "description", "work_type", "location", "workers_required", "pay_text", "start_date", "end_date",
                  "working_days", "working_hours", "requirements", "transport_text", "accommodation_text", "application_deadline",
                  "verified_only"]
NOT_OPEN = "This job is no longer taking applications."
VERIFIED_ONLY = "Only verified students can apply for this job."


class Conflict(Exception):
    """409: already applied."""


class TooMany(Exception):
    """429: daily limit."""


# ---------------------------------------------------------------------------
# Reading values
# ---------------------------------------------------------------------------
def _text(data: dict, current, key: str, label: str, limit: int, *, required: bool = False) -> str:
    value = data[key] if key in data else getattr(current, key, "")
    text = str(value or "").strip()
    if required and not text:
        raise ValidationError({key: f"Enter the {label}."})
    if len(text) > limit:
        raise ValidationError({key: f"Keep the {label} to {limit} characters."})
    return text


def _choice(data: dict, current, key: str, choices, message: str) -> str:
    value = data[key] if key in data else getattr(current, key, "")
    if value not in choices.values:
        raise ValidationError({key: message})
    return value


def _date(data: dict, current, key: str, label: str, *, required: bool) -> date | None:
    value = data[key] if key in data else getattr(current, key, None)
    if isinstance(value, date):
        return value
    if value in (None, ""):
        if required:
            raise ValidationError({key: f"Enter the {label}."})
        return None
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        raise ValidationError({key: f"Enter the {label} as YYYY-MM-DD."}) from None


def _uuid(value) -> uuidlib.UUID | None:
    try:
        return uuidlib.UUID(str(value))
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Farms
# ---------------------------------------------------------------------------
def _clean_farm(data: dict, farm: Farm | None) -> dict:
    current = farm or Farm()
    out = {
        "name": _text(data, current, "name", "farm name", 120, required=True),
        "business_name": _text(data, current, "business_name", "business name", 120),
        "category": _choice(data, current, "category", Farm.Category, "Choose a category."),
        "address": _text(data, current, "address", "address", 200),
        "contact_person": _text(data, current, "contact_person", "contact person", 120),
        "transport_notes": _text(data, current, "transport_notes", "transport notes", 500),
        "accommodation_notes": _text(data, current, "accommodation_notes", "accommodation notes", 500),
        "about": _text(data, current, "about", "description", 1000),
        "status": _choice(data, current, "status", Farm.Status, "Choose draft, published or archived.") if (farm or "status" in data) else Farm.Status.DRAFT,
    }
    nzbn = _text(data, current, "nzbn", "NZBN", 13)
    if nzbn and not re.fullmatch(r"\d{13}", nzbn):
        raise ValidationError({"nzbn": "An NZBN has 13 digits."})
    out["nzbn"] = nzbn
    website = _text(data, current, "website", "website", 200)
    if website:
        try:
            URLValidator(schemes=["http", "https"])(website)
        except ValidationError:
            raise ValidationError({"website": "Enter a full web address, for example https://example.co.nz."}) from None
    out["website"] = website
    phone = _text(data, current, "contact_phone", "phone", 30)
    if phone and not re.fullmatch(r"[0-9+()\- ]{6,30}", phone):
        raise ValidationError({"contact_phone": "Use digits, spaces and + ( ) - only."})
    out["contact_phone"] = phone
    email = _text(data, current, "contact_email", "email", 254)
    if email:
        from apps.customers.services import clean_email

        try:
            email = clean_email(email)
        except ValidationError:
            email = ""
        if not email:
            raise ValidationError({"contact_email": "Enter a valid email address."})
    out["contact_email"] = email
    if "region" in data or farm is None:
        region = Region.objects.filter(pk=data.get("region") if str(data.get("region") or "").isdigit() else None,
                                       active=True, work_region=True).first()
        if region is None:
            raise ValidationError({"region": "Choose a work region from the list."})
        out["region"] = region
    return out


def _changed(obj, values: dict) -> list[str]:
    return sorted(k for k, v in values.items() if getattr(obj, k) != v)


@transaction.atomic
def create_farm(data: dict, *, actor=None) -> Farm:
    farm = Farm.objects.create(created_by=actor, updated_by=actor, **_clean_farm(data, None))
    audit("farmconnect.farm_create", target=farm, actor=actor, metadata={"status": farm.status})
    return farm


@transaction.atomic
def update_farm(farm: Farm, data: dict, *, actor=None) -> Farm:
    farm = Farm.objects.select_for_update().get(pk=farm.pk)
    values = _clean_farm(data, farm)
    changed = _changed(farm, values)
    if changed:
        for key, value in values.items():
            setattr(farm, key, value)
        farm.updated_by = actor
        farm.save()
        audit("farmconnect.farm_update", target=farm, actor=actor, metadata={"fields": changed})
    return farm


# ---------------------------------------------------------------------------
# Jobs
# ---------------------------------------------------------------------------
def _clean_job(data: dict, job: Job | None) -> dict:
    current = job or Job()
    out = {
        "title": _text(data, current, "title", "job title", 120, required=True),
        "description": _text(data, current, "description", "description", 3000, required=True),
        "work_type": _choice(data, current, "work_type", Job.WorkType, "Choose the type of work."),
        "location": _text(data, current, "location", "location", 120),
        "pay_text": _text(data, current, "pay_text", "pay", 120),
        "working_days": _text(data, current, "working_days", "working days", 120),
        "working_hours": _text(data, current, "working_hours", "working hours", 120),
        "requirements": _text(data, current, "requirements", "requirements", 1000),
        "transport_text": _text(data, current, "transport_text", "transport details", 500),
        "accommodation_text": _text(data, current, "accommodation_text", "accommodation details", 500),
    }
    raw = data["workers_required"] if "workers_required" in data else (current.workers_required if job else 1)
    if isinstance(raw, bool):
        raise ValidationError({"workers_required": "Enter how many workers are needed (1 to 500)."})
    try:
        workers = int(str(raw))
    except (TypeError, ValueError):
        raise ValidationError({"workers_required": "Enter how many workers are needed (1 to 500)."}) from None
    if not 1 <= workers <= 500:
        raise ValidationError({"workers_required": "Enter how many workers are needed (1 to 500)."})
    out["workers_required"] = workers
    start = _date(data, current, "start_date", "start date", required=True)
    end = _date(data, current, "end_date", "end date", required=True)
    if end < start:
        raise ValidationError({"end_date": "The end date must be on or after the start date."})
    deadline = _date(data, current, "application_deadline", "application deadline", required=False)
    if deadline and deadline > end:
        raise ValidationError({"application_deadline": "The deadline must be on or before the end date."})
    out.update(start_date=start, end_date=end, application_deadline=deadline)
    if "verified_only" in data:
        if not isinstance(data["verified_only"], bool):
            raise ValidationError({"verified_only": "Say true or false."})
        out["verified_only"] = data["verified_only"]
    elif job is None:
        out["verified_only"] = True
    if "farm" in data or job is None:
        farm_id = _uuid(data.get("farm"))
        farm = Farm.objects.filter(pk=farm_id).exclude(status=Farm.Status.ARCHIVED).first() if farm_id else None
        if farm is None:
            raise ValidationError({"farm": "Choose a farm from the list."})
        out["farm"] = farm
    return out


@transaction.atomic
def create_job(data: dict, *, actor=None) -> Job:
    job = Job.objects.create(created_by=actor, updated_by=actor, **_clean_job(data, None))
    audit("farmconnect.job_create", target=job, actor=actor)
    return job


@transaction.atomic
def update_job(job: Job, data: dict, *, actor=None) -> Job:
    job = Job.objects.select_for_update().get(pk=job.pk)
    if job.status == Job.Status.CLOSED:
        raise ValidationError({"status": "This job is closed. Publish it again to change it."})
    values = _clean_job(data, job)
    before = {f: getattr(job, f) for f in STUDENT_FIELDS}
    changed = sorted(k for k, v in values.items() if getattr(job, k) != v)
    if not changed:
        return job
    for key, value in values.items():
        setattr(job, key, value)
    if job.status == Job.Status.PUBLISHED and any(before[f] != getattr(job, f) for f in STUDENT_FIELDS):
        job.version += 1
    job.updated_by = actor
    job.save()
    audit("farmconnect.job_update", target=job, actor=actor, metadata={"fields": changed, "version": job.version})
    return job


@transaction.atomic
def publish_job(job: Job, *, actor=None) -> Job:
    job = Job.objects.select_for_update(of=("self",)).select_related("farm").get(pk=job.pk)
    if job.status == Job.Status.PUBLISHED:
        return job
    if job.farm.status != Farm.Status.PUBLISHED:
        raise ValidationError({"farm": "Publish the farm first."})
    if job.end_date < timezone.localdate():
        raise ValidationError({"end_date": "This job has already ended. Change the dates first."})
    job.status, job.published_at, job.closed_at, job.updated_by = Job.Status.PUBLISHED, timezone.now(), None, actor
    job.save()
    audit("farmconnect.job_publish", target=job, actor=actor, metadata={"version": job.version})
    return job


@transaction.atomic
def close_job(job: Job, *, actor=None) -> Job:
    job = Job.objects.select_for_update().get(pk=job.pk)
    if job.status == Job.Status.CLOSED:
        return job
    job.status, job.closed_at, job.updated_by = Job.Status.CLOSED, timezone.now(), actor
    job.save()
    audit("farmconnect.job_close", target=job, actor=actor)
    return job


def open_q(today: date | None = None) -> Q:
    today = today or timezone.localdate()
    return (Q(status=Job.Status.PUBLISHED, farm__status=Farm.Status.PUBLISHED, end_date__gte=today)
            & (Q(application_deadline__isnull=True) | Q(application_deadline__gte=today)))


def open_jobs(today: date | None = None):
    return Job.objects.filter(open_q(today)).select_related("farm", "farm__region")


def is_open(job: Job, today: date | None = None) -> bool:
    return open_jobs(today).filter(pk=job.pk).exists()


# ---------------------------------------------------------------------------
# Applications
# ---------------------------------------------------------------------------
def why_not(profile: StudentProfile, job: Job) -> str:
    """Empty when the student may apply now, else the reason in plain words."""
    if profile.status not in CAN_APPLY:
        if profile.status == S.EXPIRED:
            return "Upload your new student ID first."
        return "Your account cannot apply for jobs now."
    if job.verified_only and profile.status != S.APPROVED:
        return VERIFIED_ONLY
    if not is_open(job):
        return NOT_OPEN
    if JobApplication.objects.filter(job=job, student=profile, status__in=ACTIVE).exists():
        return "You have already applied for this job."
    return ""


def _event(application: JobApplication, before: str, actor, note: str = "") -> None:
    ApplicationEvent.objects.create(application=application, from_status=before, to_status=application.status, actor=actor, note=note)
    audit("farmconnect.application_status", target=application, actor=actor, metadata={"from": before, "to": application.status})


def apply(profile: StudentProfile, job: Job, cover_note, *, actor=None) -> JobApplication:
    note = str(cover_note or "").strip()
    if len(note) > 1000:
        raise ValidationError({"cover_note": "Keep the note to 1000 characters."})
    if profile.status not in CAN_APPLY:
        raise PermissionError(why_not(profile, job))
    try:
        with transaction.atomic():
            job = Job.objects.select_for_update(of=("self",)).select_related("farm").get(pk=job.pk)
            StudentProfile.objects.select_for_update().filter(pk=profile.pk).first()  # one apply at a time per student
            if job.verified_only and profile.status != S.APPROVED:
                raise ValidationError(VERIFIED_ONLY)
            if not is_open(job):
                raise ValidationError(NOT_OPEN)
            if JobApplication.objects.filter(student=profile, applied_at__date=timezone.localdate()).count() >= MAX_PER_DAY:
                raise TooMany(f"You can apply for up to {MAX_PER_DAY} jobs a day. Try again tomorrow.")
            # one active application per job: the database refuses a second one (IntegrityError below -> 409)
            application = JobApplication.objects.create(job=job, student=profile, cover_note=note, job_version=job.version,
                                                        job_title=job.title, student_was_verified=profile.status == S.APPROVED)
            _event(application, "", actor)
            schedule_email(application, A.APPLIED)
    except IntegrityError:
        raise Conflict("You have already applied for this job.") from None
    return application


@transaction.atomic
def withdraw(application: JobApplication, *, actor=None) -> JobApplication:
    application = JobApplication.objects.select_for_update().get(pk=application.pk)
    if application.status not in WITHDRAWABLE:
        raise ValidationError("This application can no longer be withdrawn.")
    before = application.status
    application.status, application.withdrawn_at = A.WITHDRAWN, timezone.now()
    application.save()
    _event(application, before, actor)
    return application


@transaction.atomic
def set_status(application: JobApplication, new_status: str, reason="", *, actor=None) -> tuple[JobApplication, str]:
    """Staff move an application on. Returns the application and a warning ("" when none)."""
    application = JobApplication.objects.select_for_update(of=("self",)).select_related("job").get(pk=application.pk)
    if new_status not in MOVES.get(application.status, set()):
        raise ValidationError({"status": f"An application that is {application.get_status_display().lower()} cannot move to that status."})
    text = str(reason or "").strip()
    if new_status == A.REJECTED and not 3 <= len(text) <= 300:
        raise ValidationError({"reason": "Give the reason the student will see (3 to 300 characters)."})
    if len(text) > 300:
        raise ValidationError({"reason": "Keep the reason to 300 characters."})
    before = application.status
    application.status, application.decided_by, application.decided_at = new_status, actor, timezone.now()
    if new_status == A.REJECTED or text:
        application.reason = text
    application.save()
    _event(application, before, actor, note=text)
    if new_status in EMAILED:
        schedule_email(application, new_status)
    warning = ""
    if new_status == A.ACCEPTED:
        taken = JobApplication.objects.filter(job=application.job, status__in=[A.ACCEPTED, A.COMPLETED]).count()
        if taken > application.job.workers_required:
            warning = "More students accepted than workers needed."
    return application, warning


def withdraw_all_for(profile: StudentProfile) -> int:
    """When an account closes: open applications are withdrawn (a system event, no email)."""
    count = 0
    for application in JobApplication.objects.select_for_update().filter(student=profile, status__in=list(WITHDRAWABLE) + [A.ACCEPTED]):
        before = application.status
        application.status, application.withdrawn_at = A.WITHDRAWN, timezone.now()
        application.save()
        _event(application, before, None, note="The account was closed.")
        count += 1
    return count


# ---------------------------------------------------------------------------
# Emails to the student about an application
# ---------------------------------------------------------------------------
SUBJECTS = {
    A.APPLIED: "We got your application",
    A.SHORTLISTED: "You are shortlisted",
    A.ACCEPTED: "Your application was accepted",
    A.REJECTED: "Your application was not successful",
}


def schedule_email(application: JobApplication, kind: str) -> None:
    from .services import _quiet

    if _quiet.get():
        return
    schema, pk = connection.schema_name, str(application.pk)

    def start():
        from .tasks import application_email_task

        application_email_task.delay(schema, pk, kind)

    transaction.on_commit(start)


def email_body(application: JobApplication, kind: str, link_base: str) -> str:
    hello = f"Kia ora {application.student.first_name},\n\n"
    mine = f"{link_base}/app/student/applications"
    job = f"{application.job_title} ({application.job.farm.name})"
    if kind == A.APPLIED:
        text = f"We got your application for {job}. The FarmConnect team will look at it and tell you what happens next."
    elif kind == A.SHORTLISTED:
        text = f"You are shortlisted for {job}. The FarmConnect team will contact you about the next step."
    elif kind == A.ACCEPTED:
        text = f"Your application for {job} was accepted. The FarmConnect team will contact you with the details."
    else:
        text = f"Your application for {job} was not successful.\nReason: {application.reason}"
    return (hello + text + f"\n\nYour applications: {mine}\n\n"
            "FarmConnect does not promise a job, hours or pay. Check your own visa conditions with Immigration New Zealand.\n")


def send_email(application: JobApplication, kind: str) -> bool:
    from django.core.mail import send_mail

    from apps.health.services import current_tenant
    from apps.tenants.domains import main_address, site_url

    profile = application.student
    if profile.status == S.CLOSED or not profile.user.is_active:
        return False
    tenant = current_tenant()
    base = site_url(main_address(tenant), None, "").rstrip("/") if tenant else ""
    try:
        send_mail(SUBJECTS[kind], email_body(application, kind, base), None, [profile.user.email])
    except Exception:  # noqa: BLE001 - an email problem must not break anything
        log.exception("FarmConnect application email could not be sent")
        audit("farmconnect.email_failed", target=profile, metadata={"kind": f"application_{kind}"})
        return False
    audit("farmconnect.email_sent", target=profile, metadata={"kind": f"application_{kind}"})
    return True
