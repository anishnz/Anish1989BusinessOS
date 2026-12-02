"""
Student accounts and verification (task F.1, D-185 to D-188).

Flow: sign up -> check email -> upload a student ID -> a Verification Officer
approves (with the ID's expiry date) or rejects (with a reason; the student
uploads again). Staff can also mark an account Not eligible or Suspended
(with a reason) and reinstate it. When an approved ID expires the account is
Expired until a new one is approved. Closing an account deletes the files and
the personal details; the decisions stay in the audit log.

The audit log never gets names, phone numbers, file names or file contents.
"""
from __future__ import annotations

import contextvars
import logging
import secrets
from contextlib import contextmanager
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core import signing
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.utils import timezone

from apps.audit.services import audit
from apps.customers.services import clean_email, normalise_phone

from . import files
from .models import College, FarmConnectSettings, StudentDocument, StudentProfile

log = logging.getLogger(__name__)
S = StudentProfile.Status
D = StudentDocument.Status
User = get_user_model()

VERIFY_SALT = "farmconnect.verify-email"
VERIFY_MAX_AGE = 48 * 3600
REMIND_DAYS = 30
USERNAME_LETTERS = "abcdefghjkmnpqrstuvwxyz23456789"  # no 0/o, 1/l/i
OPEN = (S.PENDING_DOCUMENTS, S.UNDER_REVIEW, S.APPROVED, S.EXPIRED)  # statuses that follow the documents
K = StudentDocument.Kind


def current_settings() -> FarmConnectSettings:
    row, _ = FarmConnectSettings.objects.get_or_create(pk=1)
    return row


def module_on() -> bool:
    from apps.rbac.policy import module_enabled

    return module_enabled("farmconnect")


def profile_of(user) -> StudentProfile | None:
    if user is None or not getattr(user, "is_authenticated", False):
        return None
    return StudentProfile.objects.select_related("college").filter(user=user).first()


def _actor_email(actor) -> str:
    return getattr(actor, "email", "") if actor is not None and getattr(actor, "is_authenticated", False) else ""


# ---------------------------------------------------------------------------
# Checking details
# ---------------------------------------------------------------------------
def _text(value, key: str, label: str, limit: int, *, required: bool = False) -> str:
    value = str(value or "").strip()
    if required and not value:
        raise ValidationError({key: f"{label}: required."})
    if len(value) > limit:
        raise ValidationError({key: f"{label}: at most {limit} characters."})
    return value


def _nz_mobile(value) -> str:
    try:
        number = normalise_phone(str(value or ""))
    except ValidationError:
        raise ValidationError({"nz_mobile": "Use an NZ mobile number, for example 021 123 4567."}) from None
    if not number.startswith("+642"):
        raise ValidationError({"nz_mobile": "Use an NZ mobile number, for example 021 123 4567."})
    return number


def _phone(value, key: str) -> str:
    try:
        return normalise_phone(str(value or ""))
    except ValidationError as exc:
        raise ValidationError({key: " ".join(exc.messages)}) from None


PROFILE_FIELDS = ("first_name", "middle_name", "last_name", "nz_mobile", "whatsapp", "telegram", "college", "course", "study_ends")


def clean_profile(data: dict, *, partial: bool = False) -> dict:
    out: dict = {}
    errors: dict[str, str] = {}

    def run(key, fn):
        if partial and key not in data:
            return
        try:
            out[key] = fn(data.get(key))
        except ValidationError as exc:
            errors.update({k: " ".join(v) for k, v in exc.message_dict.items()})

    run("first_name", lambda v: _text(v, "first_name", "First name", 60, required=True))
    run("middle_name", lambda v: _text(v, "middle_name", "Middle name", 60))
    run("last_name", lambda v: _text(v, "last_name", "Last name", 60, required=True))
    run("nz_mobile", _nz_mobile)
    run("whatsapp", lambda v: _phone(v, "whatsapp"))

    def telegram(v):
        v = _text(v, "telegram", "Telegram username", 40).lstrip("@")
        if v and not all(c.isalnum() or c == "_" for c in v):
            raise ValidationError({"telegram": "Telegram username: letters, numbers and _ only."})
        return v

    def college(v):
        if v in (None, ""):
            return None
        found = College.objects.filter(pk=v if str(v).isdigit() else 0, is_active=True).first()
        if found is None:
            raise ValidationError({"college": "Choose a college from the list."})
        return found

    def study_ends(v):
        if v in (None, ""):
            return None
        try:
            value = v if isinstance(v, date) else date.fromisoformat(str(v)[:10])
        except ValueError:
            raise ValidationError({"study_ends": "Use a date like 2027-06-30."}) from None
        if value < timezone.localdate() - timedelta(days=365):
            raise ValidationError({"study_ends": "This date is too far in the past."})
        return value

    run("telegram", telegram)
    run("college", college)
    run("course", lambda v: _text(v, "course", "Course", 150))
    run("study_ends", study_ends)
    if errors:
        raise ValidationError(errors)
    return out


# ---------------------------------------------------------------------------
# Signing up and checking the email
# ---------------------------------------------------------------------------
def register(data: dict) -> StudentProfile | None:
    """
    Make the account and send the email check. Returns None, without telling
    the caller, when the email address already has an account: the page shows
    the same answer, so nobody can find out who has an account.
    """
    if not module_on() or not current_settings().sign_up_open:
        raise ValidationError("Sign-up is closed.")
    errors: dict[str, str] = {}
    try:
        email = clean_email(data.get("email"))
    except ValidationError:
        email = ""
    if not email:
        errors["email"] = "Give a valid email address."
    password = str(data.get("password") or "")
    try:
        validate_password(password, User(email=email))
    except ValidationError as exc:
        errors["password"] = " ".join(exc.messages)
    if data.get("declared_nepali_student") is not True:
        errors["declared_nepali_student"] = "This community is for Nepali students in New Zealand. Tick the box to confirm."
    if data.get("accept_terms") is not True:
        errors["accept_terms"] = "Tick the box to accept the rules and the privacy notice."
    try:
        values = clean_profile(data)
    except ValidationError as exc:
        errors.update({k: " ".join(v) for k, v in exc.message_dict.items()})
        values = {}
    if errors:
        raise ValidationError(errors)
    if User.objects.filter(email=email).exists():  # emails are stored in lower case
        audit("farmconnect.register_existing", metadata={})
        return None
    with transaction.atomic():
        user = User.objects.create_user(email=email, password=password, first_name=values["first_name"], last_name=values["last_name"])
        profile = StudentProfile.objects.create(user=user, declared_nepali_student=True, terms_accepted_at=timezone.now(), **values)
        audit("farmconnect.register", target=profile, actor=user)
    schedule_email(profile, "verify")
    return profile


def verify_token(profile: StudentProfile) -> str:
    return signing.dumps({"p": str(profile.pk), "e": profile.user.email}, salt=VERIFY_SALT)


def _new_username() -> str:
    for _ in range(20):
        name = "student-" + "".join(secrets.choice(USERNAME_LETTERS) for _ in range(5))
        if not StudentProfile.objects.filter(public_username=name).exists():
            return name
    raise RuntimeError("Could not make a free username.")


@transaction.atomic
def verify_email(token: str) -> StudentProfile:
    try:
        data = signing.loads(token or "", salt=VERIFY_SALT, max_age=VERIFY_MAX_AGE)
    except signing.SignatureExpired:
        raise ValidationError("This link has expired. Log in and ask for a new one.") from None
    except signing.BadSignature:
        raise ValidationError("This link is not valid.") from None
    profile = StudentProfile.objects.select_for_update(of=("self",)).select_related("user").filter(pk=data.get("p")).first()
    if profile is None or profile.user.email != data.get("e") or not profile.user.is_active:
        raise ValidationError("This link is not valid.")
    if profile.email_verified_at:
        return profile  # the link was opened twice
    settings_row = FarmConnectSettings.objects.select_for_update().filter(pk=1).first() or current_settings()
    year = timezone.localdate().year
    profile.student_code = f"FC-{year}-{settings_row.next_code:04d}"
    settings_row.next_code += 1
    settings_row.save(update_fields=["next_code", "updated_at"])
    profile.public_username = _new_username()
    profile.email_verified_at = timezone.now()
    profile.status = S.PENDING_DOCUMENTS
    profile.save()
    audit("farmconnect.email_verified", target=profile, actor=profile.user)
    return profile


def resend_verification(profile: StudentProfile) -> bool:
    if profile.email_verified_at:
        return False
    schedule_email(profile, "verify")
    return True


# ---------------------------------------------------------------------------
# The student's own details and documents
# ---------------------------------------------------------------------------
def update_profile(profile: StudentProfile, data: dict, *, actor=None) -> list[str]:
    values = clean_profile(dict(data or {}), partial=True)  # only PROFILE_FIELDS are read
    changed = [k for k, v in values.items() if getattr(profile, k) != v]
    for key in changed:
        setattr(profile, key, values[key])
    if changed:
        profile.save()
        if {"first_name", "last_name"} & set(changed):
            profile.user.first_name, profile.user.last_name = profile.first_name, profile.last_name
            profile.user.save(update_fields=["first_name", "last_name"])
        audit("farmconnect.profile_update", target=profile, actor=actor, metadata={"fields": sorted(changed)})
    return changed


def _can_upload(profile: StudentProfile, kind: str) -> None:
    if profile.status == S.PENDING_EMAIL:
        raise ValidationError("Check your email first: open the link we sent you.")
    if profile.status in (S.REJECTED, S.SUSPENDED, S.CLOSED):
        raise ValidationError("Your account cannot upload documents now. Contact the FarmConnect team.")
    if profile.documents.filter(kind=kind, status=D.UNDER_REVIEW).exists():
        what = "licence photo" if kind == K.DRIVER_LICENCE else "student ID"
        raise ValidationError(f"Your {what} is already being checked. Wait for the answer, or delete it and upload again.")


@transaction.atomic
def upload_document(profile: StudentProfile, upload, *, kind: str = StudentDocument.Kind.STUDENT_ID, actor=None) -> StudentDocument:
    profile = StudentProfile.objects.select_for_update().get(pk=profile.pk)
    if kind not in StudentDocument.Kind.values:
        raise ValidationError({"kind": "Unknown document type."})
    _can_upload(profile, kind)
    data, content_type, name = files.check(upload)
    document = StudentDocument(student=profile, kind=kind, original_name=name, content_type=content_type)
    files.store(document, data)
    try:
        document.save()
    except Exception:
        files.delete(document)  # no record, so no file either
        raise
    if kind == K.STUDENT_ID and profile.status in (S.PENDING_DOCUMENTS, S.EXPIRED):
        profile.status = S.UNDER_REVIEW
        profile.save(update_fields=["status", "updated_at"])
    audit("farmconnect.document_upload", target=document, actor=actor, metadata={"kind": kind, "size": document.size})
    return document


def delete_document(document: StudentDocument, *, actor=None) -> None:
    """The student takes back a document that is still being checked."""
    if document.status != D.UNDER_REVIEW:
        raise ValidationError("Only a document that is still being checked can be deleted.")
    with transaction.atomic():
        profile = StudentProfile.objects.select_for_update().get(pk=document.student_id)
        files.delete(document)
        audit("farmconnect.document_delete", target=document, actor=actor)
        kind = document.kind
        document.delete()
        if kind == K.DRIVER_LICENCE:
            from .drivers import licence_withdrawn

            licence_withdrawn(profile)
        else:
            refresh_status(profile)


# ---------------------------------------------------------------------------
# Verification decisions
# ---------------------------------------------------------------------------
def refresh_status(profile: StudentProfile) -> StudentProfile:
    """Work the account status out from the student-ID documents (only for accounts that follow them; licence photos never count)."""
    if profile.status not in OPEN:
        return profile
    docs = profile.documents.filter(kind=K.STUDENT_ID)
    if docs.filter(status=D.APPROVED).exists():
        status = S.APPROVED
    elif docs.filter(status=D.UNDER_REVIEW).exists():
        status = S.UNDER_REVIEW
    elif docs.filter(status=D.EXPIRED).exists() and profile.verified_at:
        status = S.EXPIRED
    else:
        status = S.PENDING_DOCUMENTS
    if status != profile.status:
        profile.status = status
        profile.save(update_fields=["status", "updated_at"])
    return profile


@transaction.atomic
def decide(document: StudentDocument, approve: bool, *, reason: str = "", expires_on=None, actor=None) -> StudentDocument:
    document = StudentDocument.objects.select_for_update().get(pk=document.pk)
    profile = StudentProfile.objects.select_for_update().get(pk=document.student_id)
    if document.status != D.UNDER_REVIEW:
        raise ValidationError("This document was already decided.")
    if profile.user_id == getattr(actor, "pk", None):
        raise ValidationError("You cannot check your own document.")
    reason = _text(reason, "reason", "Reason", 300, required=not approve)
    licence = document.kind == K.DRIVER_LICENCE
    what = "licence" if licence else "student ID"
    if approve:
        try:
            expiry = expires_on if isinstance(expires_on, date) else date.fromisoformat(str(expires_on or "")[:10])
        except ValueError:
            raise ValidationError({"expires_on": f"Give the date the {what} expires, like 2027-12-31."}) from None
        if expiry <= timezone.localdate():
            raise ValidationError({"expires_on": f"This {what} has already expired. Reject it and ask for a current one."})
        # The older approved document of the same kind is replaced by this one
        for old in profile.documents.filter(kind=document.kind, status__in=[D.APPROVED, D.EXPIRED]).exclude(pk=document.pk):
            old.status = D.REPLACED
            old.save(update_fields=["status"])
        document.status, document.expires_on, document.reason = D.APPROVED, expiry, ""
        if not licence:
            profile.verified_at = timezone.now()
            profile.verified_by_email = _actor_email(actor)
            profile.save(update_fields=["verified_at", "verified_by_email", "updated_at"])
    else:
        document.status, document.reason = D.REJECTED, reason
    document.reviewed_by_email = _actor_email(actor)
    document.reviewed_at = timezone.now()
    document.save()
    audit("farmconnect.document_decision", target=document, actor=actor,
          metadata={"decision": "approved" if approve else "rejected", "student": str(profile.pk), "kind": document.kind})
    if licence:
        from .drivers import licence_decided

        licence_decided(document, approve, reason=reason, actor=actor)
        return document
    refresh_status(profile)
    schedule_email(profile, "approved" if approve else "rejected")
    return document


ACCOUNT_ACTIONS = {"reject": S.REJECTED, "suspend": S.SUSPENDED}


@transaction.atomic
def set_account(profile: StudentProfile, action: str, *, reason: str = "", actor=None) -> StudentProfile:
    """Staff: mark an account Not eligible or Suspended (with a reason), or reinstate it."""
    profile = StudentProfile.objects.select_for_update().get(pk=profile.pk)
    if profile.status == S.CLOSED:
        raise ValidationError("This account is closed.")
    if profile.user_id == getattr(actor, "pk", None):
        raise ValidationError("You cannot change your own account.")
    before = profile.status
    if action in ACCOUNT_ACTIONS:
        profile.status_reason = _text(reason, "reason", "Reason", 300, required=True)
        profile.status = ACCOUNT_ACTIONS[action]
        profile.save(update_fields=["status", "status_reason", "updated_at"])
        if action == "suspend":  # task F.4: a suspended student cannot drive others either
            from .drivers import suspend_for_account

            suspend_for_account(profile, actor=actor)
    elif action == "reinstate":
        if profile.status not in ACCOUNT_ACTIONS.values():
            raise ValidationError("Only a Not eligible or Suspended account can be reinstated.")
        profile.status_reason = ""
        profile.status = S.PENDING_DOCUMENTS if profile.email_verified_at else S.PENDING_EMAIL
        profile.save(update_fields=["status", "status_reason", "updated_at"])
        refresh_status(profile)
    else:
        raise ValidationError("Unknown action.")
    audit("farmconnect.account_status", target=profile, actor=actor, changes={"status": [before, profile.status]})
    if action in ACCOUNT_ACTIONS:
        schedule_email(profile, action)
    return profile


@transaction.atomic
def close_account(profile: StudentProfile, *, actor=None) -> StudentProfile:
    """
    Closing deletes every document file and the personal details (D-186:
    documents are kept until the account is closed). The username and code
    stay so old records still point somewhere; the person can no longer log in.
    """
    profile = StudentProfile.objects.select_for_update().select_related("user").get(pk=profile.pk)
    if profile.status == S.CLOSED:
        return profile
    now = timezone.now()
    for document in profile.documents.all():
        files.delete(document)
    profile.documents.update(file_deleted_at=now, original_name="", wrapped_key=b"", key_nonce=b"", nonce=b"")
    profile.first_name, profile.middle_name, profile.last_name = "Closed", "", "account"
    profile.nz_mobile = profile.whatsapp = profile.telegram = profile.course = profile.status_reason = ""
    profile.college, profile.study_ends = None, None
    # Task F.2: the weekly pattern and wishes go too; hours records stay as the work history
    profile.availability.all().delete()
    profile.exceptions.all().delete()
    profile.preferred_region, profile.desired_weekly_hours, profile.available_from = None, None, None
    # Task F.3: open applications are withdrawn (the farms are not waiting for someone who left)
    from .jobs import withdraw_all_for

    withdraw_all_for(profile)
    # Task F.5: the person's open rides and seats are cancelled
    from .trips import close_for_account as close_rides

    close_rides(profile)
    # Task F.4: the licence number and number plates are deleted; the driver can no longer drive
    from .drivers import close_for_account

    close_for_account(profile, actor=actor)
    profile.status, profile.closed_at = S.CLOSED, now
    profile.save()
    user = profile.user
    user.is_active = False
    user.email = f"closed-{profile.pk}@closed.invalid"
    user.first_name, user.last_name = "", ""
    user.set_unusable_password()
    user.save()
    audit("farmconnect.account_closed", target=profile, actor=actor, metadata={"by_student": getattr(actor, "pk", None) == user.pk})
    return profile


# ---------------------------------------------------------------------------
# Expiry (daily job)
# ---------------------------------------------------------------------------
def check_expiry(today: date | None = None) -> dict:
    today = today or timezone.localdate()
    expired = reminded = 0
    student_ids = StudentDocument.objects.select_related("student").filter(kind=K.STUDENT_ID)
    for document in student_ids.filter(status=D.APPROVED, expires_on__lte=today):
        with transaction.atomic():
            document.status = D.EXPIRED
            document.save(update_fields=["status"])
            refresh_status(document.student)
            audit("farmconnect.document_expired", target=document)
        schedule_email(document.student, "expired")
        expired += 1
    soon = today + timedelta(days=REMIND_DAYS)
    for document in student_ids.filter(status=D.APPROVED, expires_on__lte=soon, reminded_at__isnull=True):
        document.reminded_at = timezone.now()
        document.save(update_fields=["reminded_at"])
        schedule_email(document.student, "expiring")
        reminded += 1
    return {"expired": expired, "reminded": reminded}


# ---------------------------------------------------------------------------
# Emails to the student
# ---------------------------------------------------------------------------
SUBJECTS = {
    "verify": "Check your email for FarmConnect",
    "approved": "Your student ID is verified",
    "rejected": "Your student ID was not accepted",
    "reject": "Your FarmConnect account",
    "suspend": "Your FarmConnect account is suspended",
    "expired": "Your student ID has expired",
    "expiring": "Your student ID expires soon",
}


_quiet: contextvars.ContextVar[bool] = contextvars.ContextVar("farmconnect_no_emails", default=False)


@contextmanager
def no_emails():
    """Send no student emails inside this block (test data: the addresses are made up)."""
    token = _quiet.set(True)
    try:
        yield
    finally:
        _quiet.reset(token)


def schedule_email(profile: StudentProfile, kind: str) -> None:
    if _quiet.get():
        return
    schema, pk = connection.schema_name, str(profile.pk)

    def start():
        from .tasks import student_email_task

        student_email_task.delay(schema, pk, kind)

    transaction.on_commit(start)


def email_body(profile: StudentProfile, kind: str, link_base: str) -> str:
    hello = f"Kia ora {profile.first_name},\n\n"
    account = f"{link_base}/app/student"
    if kind == "verify":
        return (hello + "Open this link to check your email address (it works for 48 hours):\n"
                f"{link_base}/app/verify-email?token={verify_token(profile)}\n\n"
                "If you did not sign up for Nepal Student FarmConnect NZ, ignore this email.\n")
    if kind == "approved":
        return hello + f"Your student ID is verified. Your account now shows the verified badge.\n\nYour account: {account}\n"
    if kind == "rejected":
        document = profile.documents.filter(status=D.REJECTED).first()
        why = document.reason if document else ""
        return hello + f"Your student ID was not accepted.\nReason: {why}\n\nUpload a new one here: {account}\n"
    if kind in ("reject", "suspend"):
        return hello + f"Your account is now: {profile.get_status_display()}.\nReason: {profile.status_reason}\n\nReply to this email if you think this is wrong.\n"
    if kind == "expired":
        return hello + f"Your student ID has expired, so your account is no longer verified. Upload a current one: {account}\n"
    return hello + f"Your student ID expires within {REMIND_DAYS} days. Upload a new one before then: {account}\n"


def send_email(profile: StudentProfile, kind: str) -> bool:
    from django.core.mail import send_mail

    from apps.health.services import current_tenant
    from apps.tenants.domains import main_address, site_url

    if profile.status == S.CLOSED or not profile.user.is_active:
        return False
    tenant = current_tenant()
    base = site_url(main_address(tenant), None, "").rstrip("/") if tenant else ""
    try:
        send_mail(SUBJECTS[kind], email_body(profile, kind, base), None, [profile.user.email])
    except Exception:  # noqa: BLE001 - an email problem must not break anything
        log.exception("FarmConnect email could not be sent")
        audit("farmconnect.email_failed", target=profile, metadata={"kind": kind})
        return False
    audit("farmconnect.email_sent", target=profile, metadata={"kind": kind})
    return True
