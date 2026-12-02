"""
Task F.4: drivers, their cars and the driver checks (D-199 to D-202).

- Only verified students may become drivers, and only with a FULL New Zealand
  car licence (class 1), which they confirm with a tick and prove with a photo of
  the licence. The photo is a StudentDocument of kind driver_licence: the same
  upload checks, encrypted storage and review rules as the student ID, but it
  never changes the student's own status.
- The licence number and the number plates are encrypted with the vault master
  key (bound to the business and the record). Only the driver and staff with
  FarmConnect – Approve can read them; every staff look is in the audit log.
  Lists show only the last characters.
- Rego, WoF and insurance are typed by the driver (dates and a tick). Any change
  to a car sends it back to be checked.
- can_publish_trips (for carpools, task F.5) needs a verified student, an
  approved driver with a current licence and a checked car with current rego,
  WoF and insurance. A daily job reminds 30 days before a date passes and marks
  the driver or car expired after it.
"""
from __future__ import annotations

import logging
import re
from datetime import date, timedelta

from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.utils import timezone

from apps.audit.services import audit
from apps.vault import crypto

from .models import DriverProfile, StudentDocument, StudentProfile, Vehicle

log = logging.getLogger(__name__)
S = StudentProfile.Status
DS = DriverProfile.Status
VS = Vehicle.Status
D = StudentDocument.Status
K = StudentDocument.Kind
REMIND_DAYS = 30
MAX_VEHICLES = 3
LICENCE_RE = re.compile(r"^[A-Z]{2}[0-9]{6}$")
PLATE_RE = re.compile(r"^[A-Z0-9]{1,6}$")
NOT_VERIFIED = "Your account must be verified first."


# ---------------------------------------------------------------------------
# Encrypted text (licence number, number plate)
# ---------------------------------------------------------------------------
def _aad(kind: str, pk) -> bytes:
    return f"farmconnect|{connection.schema_name}|{kind}|{pk}".encode()


def _seal(obj, prefix: str, kind: str, value: str) -> None:
    sealed = crypto.seal(value.encode(), _aad(kind, obj.pk))
    setattr(obj, f"{prefix}_kid", sealed.kid)
    setattr(obj, f"{prefix}_wrapped_key", sealed.wrapped_key)
    setattr(obj, f"{prefix}_key_nonce", sealed.key_nonce)
    setattr(obj, f"{prefix}_nonce", sealed.nonce)
    setattr(obj, f"{prefix}_ciphertext", sealed.ciphertext)


def _open(obj, prefix: str, kind: str) -> str:
    cipher = getattr(obj, f"{prefix}_ciphertext")
    if not cipher:
        return ""
    sealed = crypto.Sealed(getattr(obj, f"{prefix}_kid"), bytes(getattr(obj, f"{prefix}_wrapped_key")),
                           bytes(getattr(obj, f"{prefix}_key_nonce")), bytes(getattr(obj, f"{prefix}_nonce")), bytes(cipher))
    return crypto.open_sealed(sealed, _aad(kind, obj.pk)).decode()


def _wipe(obj, prefix: str) -> None:
    setattr(obj, f"{prefix}_kid", "")
    for part in ("wrapped_key", "key_nonce", "nonce", "ciphertext"):
        setattr(obj, f"{prefix}_{part}", None)


def licence_number(driver: DriverProfile) -> str:
    return _open(driver, "number", "driver-licence")


def registration(vehicle: Vehicle) -> str:
    return _open(vehicle, "plate", "vehicle-plate")


# ---------------------------------------------------------------------------
# Checking values
# ---------------------------------------------------------------------------
def _licence(value) -> str:
    text = re.sub(r"\s+", "", str(value or "")).upper()
    if not LICENCE_RE.match(text):
        raise ValidationError({"licence_number": "Enter the licence number as two letters and six numbers, for example AB123456."})
    return text


def _plate(value) -> str:
    text = re.sub(r"[\s-]+", "", str(value or "")).upper()
    if not PLATE_RE.match(text):
        raise ValidationError({"registration": "Enter the number plate: up to 6 letters and numbers, for example ABC123."})
    return text


def _text(value, key: str, label: str, limit: int) -> str:
    text = str(value or "").strip()
    if not text:
        raise ValidationError({key: f"Enter the {label}."})
    if len(text) > limit:
        raise ValidationError({key: f"Keep the {label} to {limit} characters."})
    return text


def _int(value, key: str, label: str, low: int, high: int) -> int:
    try:  # True and False are refused too: int("True") fails
        number = int(str(value).strip())
    except (TypeError, ValueError):
        raise ValidationError({key: f"Enter the {label} as a number."}) from None
    if not low <= number <= high:
        raise ValidationError({key: f"The {label} must be between {low} and {high}."})
    return number


def _future_date(value, key: str, label: str) -> date:
    try:
        day = value if isinstance(value, date) else date.fromisoformat(str(value or "")[:10])
    except ValueError:
        raise ValidationError({key: f"Enter the date the {label} expires, like 2027-06-30."}) from None
    if day <= timezone.localdate():
        raise ValidationError({key: f"The {label} has expired. Renew it first."})
    return day


# ---------------------------------------------------------------------------
# Becoming a driver
# ---------------------------------------------------------------------------
def driver_of(profile: StudentProfile) -> DriverProfile | None:
    return DriverProfile.objects.filter(student=profile).first()


def _require_verified(profile: StudentProfile) -> None:
    if profile.status != S.APPROVED:
        raise PermissionError(NOT_VERIFIED)


@transaction.atomic
def apply(profile: StudentProfile, data: dict, *, actor=None) -> tuple[DriverProfile, bool]:
    """Create or update the driver details (the tick and the licence number). Returns (driver, created)."""
    _require_verified(profile)
    profile = StudentProfile.objects.select_for_update().get(pk=profile.pk)
    driver = DriverProfile.objects.select_for_update().filter(student=profile).first()
    if driver is not None and driver.status == DS.SUSPENDED:
        raise ValidationError("Your driver account is suspended. Contact the FarmConnect team.")
    if data.get("full_licence_confirmed") is not True:
        raise ValidationError({"full_licence_confirmed": "Only drivers with a full New Zealand car licence (class 1) can drive other students. Tick the box to confirm."})
    number = _licence(data.get("licence_number"))
    created = driver is None
    if created:
        driver = DriverProfile.objects.create(student=profile, full_licence_confirmed=True)
        changed = True
    else:
        changed = licence_number(driver) != number
    if changed:
        _seal(driver, "number", "driver-licence", number)
        driver.licence_number_hint = number[-3:]
        if not created and driver.status == DS.APPROVED:
            driver.status, driver.reviewer, driver.reviewed_at = DS.UNDER_REVIEW, None, None  # a new number is checked again
        driver.full_licence_confirmed = True
        driver.save()
    audit("farmconnect.driver_apply", target=driver, actor=actor, metadata={"created": created, "number_changed": changed})
    return driver, created


@transaction.atomic
def upload_licence(profile: StudentProfile, upload, *, actor=None) -> DriverProfile:
    from .services import upload_document

    _require_verified(profile)
    driver = DriverProfile.objects.select_for_update().filter(student=profile).first()
    if driver is None:
        raise ValidationError("Fill in your licence details first.")
    if driver.status == DS.SUSPENDED:
        raise ValidationError("Your driver account is suspended. Contact the FarmConnect team.")
    upload_document(profile, upload, kind=K.DRIVER_LICENCE, actor=actor)
    if driver.status == DS.APPROVED and _current_licence(driver) is not None:
        return driver  # a renewal: the driver keeps driving on the current licence while the new photo is checked
    driver.status, driver.reason, driver.reviewer, driver.reviewed_at = DS.UNDER_REVIEW, "", None, None
    driver.save()
    return driver


def licence_withdrawn(profile: StudentProfile) -> None:
    """The driver deleted a licence photo that was still being checked."""
    driver = DriverProfile.objects.select_for_update().filter(student=profile).first()
    if driver is None or driver.status != DS.UNDER_REVIEW:
        return
    if _current_licence(driver) is not None:
        driver.status = DS.UNDER_REVIEW  # an approved photo is still there: the new number still needs a look
    else:
        driver.status = DS.DRAFT
    driver.save(update_fields=["status", "updated_at"])


def _current_licence(driver: DriverProfile) -> StudentDocument | None:
    return (StudentDocument.objects.filter(student=driver.student, kind=K.DRIVER_LICENCE, status=D.APPROVED,
                                           expires_on__gt=timezone.localdate()).order_by("-reviewed_at").first())


# ---------------------------------------------------------------------------
# Staff decisions
# ---------------------------------------------------------------------------
def _not_own(driver: DriverProfile, actor) -> None:
    if driver.student.user_id == getattr(actor, "pk", None):
        raise ValidationError("You cannot check your own driver details.")


def _approve(driver: DriverProfile, document: StudentDocument, actor) -> None:
    driver.status, driver.reason = DS.APPROVED, ""
    driver.licence_expires = document.expires_on
    driver.reviewer = actor if getattr(actor, "is_authenticated", False) else None
    driver.reviewed_at, driver.reminded_at = timezone.now(), None
    driver.save()


def licence_decided(document: StudentDocument, approve: bool, *, reason: str = "", actor=None) -> None:
    """Called by services.decide() for a licence photo: one step for staff also decides a driver who is waiting."""
    driver = DriverProfile.objects.select_for_update().filter(student_id=document.student_id).first()
    if driver is None:
        return
    if approve and driver.status in (DS.UNDER_REVIEW, DS.DRAFT, DS.EXPIRED, DS.APPROVED):
        _approve(driver, document, actor)  # for an approved driver: the renewed licence's new expiry date
        kind = "approved"
    elif not approve and driver.status == DS.APPROVED:
        audit("farmconnect.driver_decision", target=driver, actor=actor, metadata={"decision": "renewal_rejected", "by": "licence_photo"})
        schedule_email(driver, "renewal_rejected")
        return
    elif not approve and driver.status == DS.UNDER_REVIEW:
        driver.status, driver.reason = DS.REJECTED, reason
        driver.reviewer = actor if getattr(actor, "is_authenticated", False) else None
        driver.reviewed_at = timezone.now()
        driver.save()
        kind = "rejected"
    else:
        return
    audit("farmconnect.driver_decision", target=driver, actor=actor, metadata={"decision": kind, "by": "licence_photo"})
    schedule_email(driver, kind)


@transaction.atomic
def decide(driver: DriverProfile, approve: bool, *, reason: str = "", actor=None) -> DriverProfile:
    driver = DriverProfile.objects.select_for_update().select_related("student").get(pk=driver.pk)
    _not_own(driver, actor)
    if driver.status != DS.UNDER_REVIEW:
        raise ValidationError("This driver is not waiting for a check.")
    if approve:
        document = _current_licence(driver)
        if document is None:
            raise ValidationError("Approve a current licence photo first.")
        _approve(driver, document, actor)
    else:
        text = str(reason or "").strip()
        if not 3 <= len(text) <= 300:
            raise ValidationError({"reason": "Say why (3 to 300 characters). The driver sees it."})
        driver.status, driver.reason = DS.REJECTED, text
        driver.reviewer = actor if getattr(actor, "is_authenticated", False) else None
        driver.reviewed_at = timezone.now()
        driver.save()
    kind = "approved" if approve else "rejected"
    audit("farmconnect.driver_decision", target=driver, actor=actor, metadata={"decision": kind})
    schedule_email(driver, kind)
    return driver


@transaction.atomic
def suspend(driver: DriverProfile, reason: str, *, actor=None) -> DriverProfile:
    driver = DriverProfile.objects.select_for_update().select_related("student").get(pk=driver.pk)
    _not_own(driver, actor)
    text = str(reason or "").strip()
    if not 3 <= len(text) <= 300:
        raise ValidationError({"reason": "Say why (3 to 300 characters). The driver sees it."})
    if driver.status == DS.SUSPENDED:
        raise ValidationError("This driver is already suspended.")
    before = driver.status
    driver.status, driver.reason = DS.SUSPENDED, text
    driver.save()
    audit("farmconnect.driver_suspend", target=driver, actor=actor, changes={"status": [before, DS.SUSPENDED]})
    schedule_email(driver, "suspended")
    return driver


@transaction.atomic
def reinstate(driver: DriverProfile, *, actor=None) -> DriverProfile:
    """Back to where the licence photos say: approved (current approved photo), being checked, or photo needed."""
    driver = DriverProfile.objects.select_for_update().select_related("student").get(pk=driver.pk)
    _not_own(driver, actor)
    if driver.status != DS.SUSPENDED:
        raise ValidationError("Only a suspended driver can be reinstated.")
    if driver.student.status == S.CLOSED:
        raise ValidationError("This account is closed.")
    document = _current_licence(driver)
    waiting = StudentDocument.objects.filter(student=driver.student, kind=K.DRIVER_LICENCE, status=D.UNDER_REVIEW).exists()
    driver.reason = ""
    if waiting:
        driver.status = DS.UNDER_REVIEW
    elif document is not None:
        driver.status, driver.licence_expires = DS.APPROVED, document.expires_on
    else:
        driver.status = DS.DRAFT
    driver.save()
    audit("farmconnect.driver_reinstate", target=driver, actor=actor, changes={"status": [DS.SUSPENDED, driver.status]})
    return driver


def suspend_for_account(profile: StudentProfile, *, actor=None) -> None:
    driver = DriverProfile.objects.select_for_update().filter(student=profile).first()
    if driver is None or driver.status == DS.SUSPENDED:
        return
    before = driver.status
    driver.status, driver.reason = DS.SUSPENDED, "Your FarmConnect account is suspended."
    driver.save()
    audit("farmconnect.driver_suspend", target=driver, actor=actor, changes={"status": [before, DS.SUSPENDED]}, metadata={"by": "account"})


def close_for_account(profile: StudentProfile, *, actor=None) -> None:
    """Closing the account deletes the licence number and the plates; the rows stay (without them) for history."""
    driver = DriverProfile.objects.select_for_update().filter(student=profile).first()
    if driver is None:
        return
    _wipe(driver, "number")
    driver.licence_number_hint = ""
    driver.status, driver.reason = DS.SUSPENDED, "The account is closed."
    driver.save()
    for vehicle in driver.vehicles.all():
        _wipe(vehicle, "plate")
        vehicle.registration_hint = ""
        vehicle.status = VS.RETIRED
        vehicle.save()
    audit("farmconnect.driver_closed", target=driver, actor=actor)


# ---------------------------------------------------------------------------
# Cars
# ---------------------------------------------------------------------------
VEHICLE_FIELDS = ("make", "model", "year", "colour", "registration", "passenger_seats", "rego_expires", "wof_expires", "insured")


def _clean_vehicle(data: dict, current: Vehicle | None) -> dict:
    def pick(key):
        if key in data:
            return data[key]
        if current is None:
            return None
        return registration(current) if key == "registration" else getattr(current, key)

    errors: dict[str, str] = {}
    out: dict = {}
    checks = {
        "make": lambda v: _text(v, "make", "make", 40),
        "model": lambda v: _text(v, "model", "model", 40),
        "year": lambda v: _int(v, "year", "year", 1985, timezone.localdate().year + 1),
        "colour": lambda v: _text(v, "colour", "colour", 30),
        "registration": _plate,
        "passenger_seats": lambda v: _int(v, "passenger_seats", "number of passenger seats", 1, 7),
        "rego_expires": lambda v: _future_date(v, "rego_expires", "registration (rego)"),
        "wof_expires": lambda v: _future_date(v, "wof_expires", "WoF"),
    }
    for key, check in checks.items():
        try:
            out[key] = check(pick(key))
        except ValidationError as exc:
            errors.update({k: " ".join(v) for k, v in exc.message_dict.items()})
    if pick("insured") is not True:
        errors["insured"] = "The car must have current insurance. Tick the box to confirm."
    if errors:
        raise ValidationError(errors)
    out["insured"] = True
    return out


def _driver_can_change(driver: DriverProfile) -> None:
    if driver.status in (DS.SUSPENDED, DS.REJECTED):
        raise ValidationError("Your driver account cannot add or change cars now. Contact the FarmConnect team.")


@transaction.atomic
def add_vehicle(profile: StudentProfile, data: dict, *, actor=None) -> Vehicle:
    _require_verified(profile)
    driver = DriverProfile.objects.select_for_update().filter(student=profile).first()
    if driver is None:
        raise ValidationError("Fill in your licence details first.")
    _driver_can_change(driver)
    if driver.vehicles.exclude(status=VS.RETIRED).count() >= MAX_VEHICLES:
        raise ValidationError(f"You can keep up to {MAX_VEHICLES} cars. Mark one as no longer used first.")
    values = _clean_vehicle(data, None)
    plate = values.pop("registration")
    vehicle = Vehicle(driver=driver, **values)
    _seal(vehicle, "plate", "vehicle-plate", plate)
    vehicle.registration_hint = plate[-2:]
    vehicle.save()
    audit("farmconnect.vehicle_add", target=vehicle, actor=actor)
    return vehicle


@transaction.atomic
def change_vehicle(vehicle: Vehicle, data: dict, *, actor=None) -> Vehicle:
    vehicle = Vehicle.objects.select_for_update().select_related("driver__student").get(pk=vehicle.pk)
    _require_verified(vehicle.driver.student)
    _driver_can_change(vehicle.driver)
    if vehicle.status == VS.RETIRED:
        raise ValidationError("This car is no longer used. Add it again instead.")
    values = _clean_vehicle({k: v for k, v in data.items() if k in VEHICLE_FIELDS}, vehicle)
    plate = values.pop("registration")
    changed = [k for k, v in values.items() if getattr(vehicle, k) != v]
    if plate != registration(vehicle):
        changed.append("registration")
        _seal(vehicle, "plate", "vehicle-plate", plate)
        vehicle.registration_hint = plate[-2:]
    if not changed:
        return vehicle
    for key, value in values.items():
        setattr(vehicle, key, value)
    # Any change is checked again (D-201)
    vehicle.status, vehicle.reason, vehicle.reviewer, vehicle.reviewed_at, vehicle.reminded_at = VS.UNDER_REVIEW, "", None, None, None
    vehicle.save()
    audit("farmconnect.vehicle_change", target=vehicle, actor=actor, metadata={"fields": sorted(changed)})
    return vehicle


@transaction.atomic
def retire_vehicle(vehicle: Vehicle, *, actor=None) -> Vehicle:
    vehicle = Vehicle.objects.select_for_update().get(pk=vehicle.pk)
    if vehicle.status == VS.RETIRED:
        raise ValidationError("This car is already marked as no longer used.")
    vehicle.status = VS.RETIRED
    vehicle.save(update_fields=["status", "updated_at"])
    audit("farmconnect.vehicle_retire", target=vehicle, actor=actor)
    return vehicle


@transaction.atomic
def decide_vehicle(vehicle: Vehicle, approve: bool, *, reason: str = "", actor=None) -> Vehicle:
    vehicle = Vehicle.objects.select_for_update(of=("self",)).select_related("driver__student").get(pk=vehicle.pk)
    _not_own(vehicle.driver, actor)
    if vehicle.status != VS.UNDER_REVIEW:
        raise ValidationError("This car is not waiting for a check.")
    if approve:
        today = timezone.localdate()
        if vehicle.rego_expires <= today or vehicle.wof_expires <= today or not vehicle.insured:
            raise ValidationError("The registration, WoF or insurance is no longer current. Reject the car so the driver updates it.")
        vehicle.status, vehicle.reason = VS.APPROVED, ""
    else:
        text = str(reason or "").strip()
        if not 3 <= len(text) <= 300:
            raise ValidationError({"reason": "Say why (3 to 300 characters). The driver sees it."})
        vehicle.status, vehicle.reason = VS.REJECTED, text
    vehicle.reviewer = actor if getattr(actor, "is_authenticated", False) else None
    vehicle.reviewed_at = timezone.now()
    vehicle.save()
    kind = "vehicle_approved" if approve else "vehicle_rejected"
    audit("farmconnect.vehicle_decision", target=vehicle, actor=actor, metadata={"decision": "approved" if approve else "rejected"})
    schedule_email(vehicle.driver, kind, vehicle)
    return vehicle


# ---------------------------------------------------------------------------
# Can this driver offer rides? (used by carpools, task F.5)
# ---------------------------------------------------------------------------
def vehicle_current(vehicle: Vehicle, today: date | None = None) -> bool:
    today = today or timezone.localdate()
    return vehicle.status == VS.APPROVED and vehicle.rego_expires >= today and vehicle.wof_expires >= today and vehicle.insured


# Neutral wording: the driver and staff both read these (task F.5)
DRIVER_WHY = {
    DS.DRAFT: "A photo of the licence is needed.",
    DS.UNDER_REVIEW: "The licence is being checked.",
    DS.REJECTED: "The licence was not accepted. A new photo is needed (see the reason).",
    DS.SUSPENDED: "The driver account is suspended.",
    DS.EXPIRED: "The licence has expired. A photo of the new licence is needed.",
}


def why_not(driver: DriverProfile, today: date | None = None) -> list[str]:
    today = today or timezone.localdate()
    reasons = []
    if driver.student.status != S.APPROVED:
        reasons.append("The student account must be verified.")
    if driver.status != DS.APPROVED:
        reasons.append(DRIVER_WHY[driver.status])
    elif driver.licence_expires is None or driver.licence_expires < today:
        reasons.append(DRIVER_WHY[DS.EXPIRED])
    if not any(vehicle_current(v, today) for v in driver.vehicles.all()):
        reasons.append("A checked car with current registration, WoF and insurance is needed.")
    return reasons


def can_publish_trips(driver: DriverProfile | None, today: date | None = None) -> bool:
    return driver is not None and not why_not(driver, today)


# ---------------------------------------------------------------------------
# Daily job: reminders and expiry
# ---------------------------------------------------------------------------
def check_expiry(today: date | None = None) -> dict:
    today = today or timezone.localdate()
    soon = today + timedelta(days=REMIND_DAYS)
    counts = {"drivers_expired": 0, "drivers_reminded": 0, "vehicles_expired": 0, "vehicles_reminded": 0}
    for driver in DriverProfile.objects.select_related("student").filter(status=DS.APPROVED, licence_expires__lt=today):
        with transaction.atomic():
            driver.status = DS.EXPIRED
            driver.save(update_fields=["status", "updated_at"])
            StudentDocument.objects.filter(student=driver.student, kind=K.DRIVER_LICENCE, status=D.APPROVED).update(status=D.EXPIRED)
            audit("farmconnect.driver_expired", target=driver)
            schedule_email(driver, "expired")
        counts["drivers_expired"] += 1
    for driver in DriverProfile.objects.filter(status=DS.APPROVED, licence_expires__lte=soon, reminded_at__isnull=True):
        driver.reminded_at = timezone.now()
        driver.save(update_fields=["reminded_at"])
        schedule_email(driver, "expiring")
        counts["drivers_reminded"] += 1
    for vehicle in Vehicle.objects.select_related("driver").filter(status=VS.APPROVED):
        if vehicle.rego_expires < today or vehicle.wof_expires < today:
            with transaction.atomic():
                vehicle.status = VS.EXPIRED
                vehicle.save(update_fields=["status", "updated_at"])
                audit("farmconnect.vehicle_expired", target=vehicle)
                schedule_email(vehicle.driver, "vehicle_expired", vehicle)
            counts["vehicles_expired"] += 1
        elif min(vehicle.rego_expires, vehicle.wof_expires) <= soon and vehicle.reminded_at is None:
            vehicle.reminded_at = timezone.now()
            vehicle.save(update_fields=["reminded_at"])
            schedule_email(vehicle.driver, "vehicle_expiring", vehicle)
            counts["vehicles_reminded"] += 1
    return counts


# ---------------------------------------------------------------------------
# Emails to the driver
# ---------------------------------------------------------------------------
SUBJECTS = {
    "approved": "You are now a FarmConnect driver",
    "rejected": "Your driver licence was not accepted",
    "suspended": "Your FarmConnect driver account is suspended",
    "renewal_rejected": "Your new licence photo was not accepted",
    "expiring": "Your driver licence expires soon",
    "expired": "Your driver licence has expired",
    "vehicle_approved": "Your car is checked",
    "vehicle_rejected": "Your car was not accepted",
    "vehicle_expiring": "Your car's registration or WoF expires soon",
    "vehicle_expired": "Your car's registration or WoF has expired",
}


def schedule_email(driver: DriverProfile, kind: str, vehicle: Vehicle | None = None) -> None:
    from .services import _quiet

    if _quiet.get():
        return
    schema, pk, vpk = connection.schema_name, str(driver.pk), str(vehicle.pk) if vehicle else ""

    def start():
        from .tasks import driver_email_task

        driver_email_task.delay(schema, pk, kind, vpk)

    transaction.on_commit(start)


def _last_rejection(driver: DriverProfile) -> str:
    document = (StudentDocument.objects.filter(student=driver.student, kind=K.DRIVER_LICENCE, status=D.REJECTED)
                .order_by("-reviewed_at").first())
    return document.reason if document else ""


def email_body(driver: DriverProfile, kind: str, vehicle: Vehicle | None, link_base: str) -> str:
    hello = f"Kia ora {driver.student.first_name},\n\n"
    page = f"{link_base}/app/student/driving"
    car = f"{vehicle.make} {vehicle.model} ({vehicle.colour})" if vehicle else "your car"
    texts = {
        "approved": "Your licence is checked and you are now a FarmConnect driver.",
        "rejected": f"Your driver licence was not accepted.\nReason: {driver.reason}",
        "suspended": f"Your driver account is suspended.\nReason: {driver.reason}",
        "renewal_rejected": f"Your new licence photo was not accepted.\nReason: {_last_rejection(driver)}\nUpload a new photo before your licence expires.",
        "expiring": f"Your driver licence expires within {REMIND_DAYS} days. Upload a photo of your new licence before then.",
        "expired": "Your driver licence has expired, so you cannot offer new rides. Upload a photo of your new licence.",
        "vehicle_approved": f"{car} is checked.",
        "vehicle_rejected": f"{car} was not accepted.\nReason: {vehicle.reason if vehicle else ''}",
        "vehicle_expiring": f"The registration or WoF of {car} expires within {REMIND_DAYS} days. Renew it and update the dates.",
        "vehicle_expired": f"The registration or WoF of {car} has expired, so it cannot be used for rides. Renew it and update the dates.",
    }
    return (hello + texts[kind] + f"\n\nYour driving page: {page}\n\n"
            "FarmConnect checks documents but does not guarantee any driver or car. Drivers are responsible for their licence, "
            "WoF, registration and insurance.\n")


def send_email(driver: DriverProfile, kind: str, vehicle: Vehicle | None = None) -> bool:
    from django.core.mail import send_mail

    from apps.health.services import current_tenant
    from apps.tenants.domains import main_address, site_url

    profile = driver.student
    if profile.status == S.CLOSED or not profile.user.is_active:
        return False
    tenant = current_tenant()
    base = site_url(main_address(tenant), None, "").rstrip("/") if tenant else ""
    try:
        send_mail(SUBJECTS[kind], email_body(driver, kind, vehicle, base), None, [profile.user.email])
    except Exception:  # noqa: BLE001 - an email problem must not break anything
        log.exception("FarmConnect driver email could not be sent")
        audit("farmconnect.email_failed", target=profile, metadata={"kind": f"driver_{kind}"})
        return False
    audit("farmconnect.email_sent", target=profile, metadata={"kind": f"driver_{kind}"})
    return True
