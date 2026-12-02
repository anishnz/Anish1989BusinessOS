"""
Nepal Student FarmConnect NZ, task F.1: student accounts and verification
(D-181 to D-188; requirements in docs/reference/08-farmconnect-handover.md).

Students are ordinary users of the FarmConnect business (not staff) with a
StudentProfile. They prove they are students with a student ID, checked by
hand by a Verification Officer. Document files are encrypted on disk with the
vault master key and are never public.
"""
import uuid

from django.conf import settings
from django.db import models

from apps.core.business import PROTECT_IN_BUSINESS, SET_NULL_IN_BUSINESS


class FarmConnectSettings(models.Model):
    """One row per business (pk=1)."""

    sign_up_open = models.BooleanField("Students can sign up", default=True)
    welcome_text = models.TextField(max_length=1500, blank=True, default=(
        "A free community for Nepali students in New Zealand: farm jobs around Tauranga and shared rides from Auckland. "
        "The platform does not promise jobs, hours, income or visa outcomes. Check your own visa conditions."))
    next_code = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "FarmConnect settings"
        verbose_name_plural = "FarmConnect settings"

    def __str__(self):
        return "FarmConnect settings"


class College(models.Model):
    name = models.CharField(max_length=150, unique=True)
    city = models.CharField(max_length=80, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Region(models.Model):
    """Task F.2: work regions (e.g. Tauranga, Te Puke). Kept by staff; F.3 links farms and jobs to them."""

    name = models.CharField(max_length=80, unique=True)
    active = models.BooleanField(default=True)
    # Task F.3: False for places that are only trip starts (e.g. Auckland); students pick work regions only
    work_region = models.BooleanField("Work region", default=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "name"]

    def __str__(self):
        return self.name


class Route(models.Model):
    """Task F.3: a trip route between two regions (used by carpools in F.5); staff-kept so the service can grow beyond Auckland–Tauranga."""

    origin = models.ForeignKey(Region, on_delete=models.PROTECT, related_name="routes_from")
    destination = models.ForeignKey(Region, on_delete=models.PROTECT, related_name="routes_to")
    active = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "origin__name", "destination__name"]
        constraints = [
            models.UniqueConstraint(fields=["origin", "destination"], name="fc_route_unique"),
            models.CheckConstraint(condition=~models.Q(origin=models.F("destination")), name="fc_route_two_places"),
        ]

    def __str__(self):
        return f"{self.origin} to {self.destination}"


class StudentProfile(models.Model):
    class Status(models.TextChoices):
        PENDING_EMAIL = "pending_email", "Waiting for email check"
        PENDING_DOCUMENTS = "pending_documents", "Waiting for a student ID"
        UNDER_REVIEW = "under_review", "Being checked"
        APPROVED = "approved", "Verified"
        REJECTED = "rejected", "Not eligible"
        SUSPENDED = "suspended", "Suspended"
        EXPIRED = "expired", "Student ID expired"
        CLOSED = "closed", "Closed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    # PROTECT: close the account instead (it keeps the record and removes the personal details)
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=PROTECT_IN_BUSINESS, related_name="student_profile")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING_EMAIL, db_index=True)
    status_reason = models.CharField(max_length=300, blank=True, help_text="Shown to the student for Not eligible and Suspended.")
    # Made when the email is checked; only these two are ever public (D-188)
    public_username = models.CharField(max_length=30, unique=True, null=True, blank=True)
    student_code = models.CharField(max_length=20, unique=True, null=True, blank=True)

    first_name = models.CharField(max_length=60)
    middle_name = models.CharField(max_length=60, blank=True)
    last_name = models.CharField(max_length=60)
    nz_mobile = models.CharField("NZ mobile", max_length=20)
    whatsapp = models.CharField("WhatsApp number", max_length=20, blank=True)
    telegram = models.CharField("Telegram username", max_length=40, blank=True)
    college = models.ForeignKey(College, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    course = models.CharField(max_length=150, blank=True)
    study_ends = models.DateField(null=True, blank=True)

    # Task F.2: work preferences (desired hours are a wish, never a promise or a visa ruling, D-191)
    preferred_region = models.ForeignKey(Region, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    desired_weekly_hours = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    available_from = models.DateField(null=True, blank=True)

    declared_nepali_student = models.BooleanField(default=False)
    terms_accepted_at = models.DateTimeField()
    email_verified_at = models.DateTimeField(null=True, blank=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    verified_by_email = models.CharField(max_length=254, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "created_at"])]

    def __str__(self):
        return self.public_username or f"Student {self.pk}"

    @property
    def audit_label(self) -> str:
        return f"Student {self.public_username or self.pk}"

    @property
    def full_name(self) -> str:
        return " ".join(p for p in (self.first_name, self.middle_name, self.last_name) if p)


class StudentDocument(models.Model):
    """One uploaded file. The file is encrypted on disk; these are the keys to open it (wrapped by the vault master key)."""

    class Kind(models.TextChoices):
        STUDENT_ID = "student_id", "Student ID card"
        DRIVER_LICENCE = "driver_licence", "NZ driver licence"  # task F.4: never counts towards the student's own status

    class Status(models.TextChoices):
        UNDER_REVIEW = "under_review", "Being checked"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        EXPIRED = "expired", "Expired"
        REPLACED = "replaced", "Replaced"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    student = models.ForeignKey(StudentProfile, on_delete=models.CASCADE, related_name="documents")
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.STUDENT_ID)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.UNDER_REVIEW, db_index=True)
    original_name = models.CharField(max_length=150)
    content_type = models.CharField(max_length=40)
    size = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64)
    # Encryption (apps.vault.crypto): the file itself is at files.path_for(document)
    key_id = models.CharField(max_length=20)
    wrapped_key = models.BinaryField()
    key_nonce = models.BinaryField()
    nonce = models.BinaryField()
    file_deleted_at = models.DateTimeField(null=True, blank=True)

    expires_on = models.DateField(null=True, blank=True, help_text="Set by the Verification Officer when approving.")
    reviewed_by_email = models.CharField(max_length=254, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reason = models.CharField(max_length=300, blank=True, help_text="Why it was rejected (shown to the student).")
    reminded_at = models.DateTimeField(null=True, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-uploaded_at"]
        indexes = [models.Index(fields=["status", "expires_on"])]

    def __str__(self):
        return f"{self.get_kind_display()} ({self.get_status_display()})"

    @property
    def audit_label(self) -> str:
        return f"Document {self.pk}"


# ---------------------------------------------------------------------------
# Task F.2: availability and hours
# ---------------------------------------------------------------------------
class Availability(models.Model):
    """One weekly time slot the student can work (several per day are allowed, but they must not overlap)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    student = models.ForeignKey(StudentProfile, on_delete=models.CASCADE, related_name="availability")
    weekday = models.PositiveSmallIntegerField(help_text="0 = Monday, 6 = Sunday")
    start_time = models.TimeField()
    end_time = models.TimeField()
    effective_from = models.DateField(null=True, blank=True)
    effective_until = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["weekday", "start_time"]
        verbose_name_plural = "availability"
        constraints = [
            models.CheckConstraint(condition=models.Q(weekday__lte=6), name="fc_availability_weekday"),
            models.CheckConstraint(condition=models.Q(end_time__gt=models.F("start_time")), name="fc_availability_times"),
        ]

    def __str__(self):
        return f"{self.weekday} {self.start_time}-{self.end_time}"


class AvailabilityException(models.Model):
    """A date or date range that differs from the weekly pattern (exams, holidays, timetable changes)."""

    class Kind(models.TextChoices):
        UNAVAILABLE = "unavailable", "Not available"
        AVAILABLE = "available", "Extra time available"

    class Reason(models.TextChoices):
        EXAM = "exam", "Exams"
        HOLIDAY = "holiday", "Holiday"
        TIMETABLE = "timetable", "Timetable change"
        PERSONAL = "personal", "Personal"
        OTHER = "other", "Other"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    student = models.ForeignKey(StudentProfile, on_delete=models.CASCADE, related_name="exceptions")
    start_date = models.DateField()
    end_date = models.DateField()
    kind = models.CharField(max_length=20, choices=Kind.choices)
    start_time = models.TimeField(null=True, blank=True)
    end_time = models.TimeField(null=True, blank=True)
    reason = models.CharField(max_length=20, choices=Reason.choices)
    note = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["start_date", "start_time"]
        constraints = [
            models.CheckConstraint(condition=models.Q(end_date__gte=models.F("start_date")), name="fc_exception_dates"),
        ]


class WorkHoursRecord(models.Model):
    """Scheduled and actual hours for one day, entered by staff (D-190). Desired hours live on the profile."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    student = models.ForeignKey(StudentProfile, on_delete=models.CASCADE, related_name="hours")
    date = models.DateField()
    scheduled_hours = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    actual_hours = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    note = models.CharField(max_length=300, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=SET_NULL_IN_BUSINESS, related_name="+")
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=SET_NULL_IN_BUSINESS, related_name="+")
    # Task F.3: optionally the job the hours were for (accepting an application never adds hours by itself)
    job = models.ForeignKey("Job", null=True, blank=True, on_delete=models.SET_NULL, related_name="hours")
    flagged = models.BooleanField(default=False)
    flag_note = models.CharField(max_length=300, blank=True)
    flagged_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date", "-created_at"]
        indexes = [models.Index(fields=["student", "date"])]
        constraints = [
            models.CheckConstraint(condition=models.Q(scheduled_hours__isnull=False) | models.Q(actual_hours__isnull=False),
                                   name="fc_hours_some_value"),
        ]

    @property
    def audit_label(self) -> str:
        return f"Hours {self.date} for {self.student}"


# ---------------------------------------------------------------------------
# Task F.3: farms, job listings and applications (admin-managed; no employer logins in Phase 1)
# ---------------------------------------------------------------------------
class Farm(models.Model):
    class Category(models.TextChoices):
        KIWIFRUIT = "kiwifruit", "Kiwifruit"
        AVOCADO = "avocado", "Avocado"
        ORCHARD = "orchard", "Orchard"
        BERRIES = "berries", "Berries"
        VEGETABLES = "vegetables", "Vegetables"
        DAIRY = "dairy", "Dairy"
        PACKHOUSE = "packhouse", "Packhouse"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"
        ARCHIVED = "archived", "Archived"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=120)
    business_name = models.CharField(max_length=120, blank=True)
    nzbn = models.CharField("NZBN", max_length=13, blank=True)
    category = models.CharField(max_length=20, choices=Category.choices)
    region = models.ForeignKey(Region, on_delete=models.PROTECT, related_name="farms")
    address = models.CharField(max_length=200, blank=True)
    website = models.URLField(max_length=200, blank=True)
    # Staff only: never sent to students (students apply through FarmConnect)
    contact_person = models.CharField(max_length=120, blank=True)
    contact_phone = models.CharField(max_length=30, blank=True)
    contact_email = models.EmailField(max_length=254, blank=True)
    transport_notes = models.CharField(max_length=500, blank=True)
    accommodation_notes = models.CharField(max_length=500, blank=True)
    about = models.TextField(max_length=1000, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT, db_index=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=SET_NULL_IN_BUSINESS, related_name="+")
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=SET_NULL_IN_BUSINESS, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    @property
    def audit_label(self) -> str:
        return f"Farm {self.name}"


class Job(models.Model):
    class WorkType(models.TextChoices):
        PICKING = "picking", "Picking"
        PACKING = "packing", "Packing"
        PRUNING = "pruning", "Pruning"
        THINNING = "thinning", "Thinning"
        PLANTING = "planting", "Planting"
        HARVESTING = "harvesting", "Harvesting"
        GENERAL = "general", "General farm work"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"
        CLOSED = "closed", "Closed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    farm = models.ForeignKey(Farm, on_delete=models.PROTECT, related_name="jobs")
    title = models.CharField(max_length=120)
    description = models.TextField(max_length=3000)
    work_type = models.CharField(max_length=20, choices=WorkType.choices)
    location = models.CharField(max_length=120, blank=True)
    workers_required = models.PositiveIntegerField(default=1)
    pay_text = models.CharField(max_length=120, blank=True, help_text="As the farm told us, for example \"NZ$23.50 an hour\". Not a promise.")
    start_date = models.DateField()
    end_date = models.DateField()
    working_days = models.CharField(max_length=120, blank=True)
    working_hours = models.CharField(max_length=120, blank=True)
    requirements = models.TextField(max_length=1000, blank=True)
    transport_text = models.CharField(max_length=500, blank=True)
    accommodation_text = models.CharField(max_length=500, blank=True)
    application_deadline = models.DateField(null=True, blank=True)
    verified_only = models.BooleanField("Verified students only", default=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    version = models.PositiveIntegerField(default=1)
    published_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=SET_NULL_IN_BUSINESS, related_name="+")
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=SET_NULL_IN_BUSINESS, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["start_date", "title"]
        indexes = [models.Index(fields=["status", "start_date"])]
        constraints = [
            models.CheckConstraint(condition=models.Q(end_date__gte=models.F("start_date")), name="fc_job_dates"),
            models.CheckConstraint(condition=models.Q(workers_required__gte=1, workers_required__lte=500), name="fc_job_workers"),
        ]

    def __str__(self):
        return self.title

    @property
    def audit_label(self) -> str:
        return f"Job {self.title}"


class JobApplication(models.Model):
    class Status(models.TextChoices):
        APPLIED = "applied", "Applied"
        UNDER_REVIEW = "under_review", "Being looked at"
        SHORTLISTED = "shortlisted", "Shortlisted"
        ACCEPTED = "accepted", "Accepted"
        REJECTED = "rejected", "Not successful"
        WITHDRAWN = "withdrawn", "Withdrawn"
        COMPLETED = "completed", "Completed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    job = models.ForeignKey(Job, on_delete=models.PROTECT, related_name="applications")
    student = models.ForeignKey(StudentProfile, on_delete=models.PROTECT, related_name="applications")
    cover_note = models.TextField(max_length=1000, blank=True)
    job_version = models.PositiveIntegerField()
    job_title = models.CharField(max_length=120)
    student_was_verified = models.BooleanField(default=False)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.APPLIED)
    reason = models.CharField(max_length=300, blank=True, help_text="Shown to the student (required when not successful).")
    applied_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=SET_NULL_IN_BUSINESS, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    withdrawn_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-applied_at"]
        indexes = [models.Index(fields=["job", "status"]), models.Index(fields=["student", "applied_at"])]
        constraints = [
            # one active application per student and job
            models.UniqueConstraint(fields=["job", "student"], condition=~models.Q(status__in=["rejected", "withdrawn"]),
                                    name="fc_one_active_application"),
        ]

    def __str__(self):
        return f"{self.job_title} ({self.get_status_display()})"

    @property
    def audit_label(self) -> str:
        return f"Application {self.pk}"


class ApplicationEvent(models.Model):
    application = models.ForeignKey(JobApplication, on_delete=models.CASCADE, related_name="events")
    from_status = models.CharField(max_length=20, blank=True)
    to_status = models.CharField(max_length=20)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=SET_NULL_IN_BUSINESS, related_name="+")
    note = models.CharField(max_length=300, blank=True)
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["at", "id"]


# ---------------------------------------------------------------------------
# Task F.4: drivers and their cars (licence number and plate are encrypted)
# ---------------------------------------------------------------------------
class DriverProfile(models.Model):
    """A verified student who offers rides. Staff check a photo of the full NZ licence (a StudentDocument of kind driver_licence)."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Licence photo needed"
        UNDER_REVIEW = "under_review", "Being checked"
        APPROVED = "approved", "Approved driver"
        REJECTED = "rejected", "Not accepted"
        SUSPENDED = "suspended", "Suspended"
        EXPIRED = "expired", "Licence expired"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    student = models.OneToOneField(StudentProfile, on_delete=models.PROTECT, related_name="driver")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT, db_index=True)
    full_licence_confirmed = models.BooleanField(default=False)
    # Licence number: encrypted with the vault master key (drivers.seal_text); only the hint is kept in plain text
    number_kid = models.CharField(max_length=20, blank=True)
    number_wrapped_key = models.BinaryField(null=True, blank=True)
    number_key_nonce = models.BinaryField(null=True, blank=True)
    number_nonce = models.BinaryField(null=True, blank=True)
    number_ciphertext = models.BinaryField(null=True, blank=True)
    licence_number_hint = models.CharField(max_length=3, blank=True)
    licence_expires = models.DateField(null=True, blank=True, help_text="From the approved licence photo.")
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=SET_NULL_IN_BUSINESS, related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reason = models.CharField(max_length=300, blank=True, help_text="Shown to the driver.")
    reminded_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return f"Driver {self.student}"

    @property
    def audit_label(self) -> str:
        return f"Driver {self.student.public_username or self.pk}"


class Vehicle(models.Model):
    class Status(models.TextChoices):
        UNDER_REVIEW = "under_review", "Being checked"
        APPROVED = "approved", "Checked"
        REJECTED = "rejected", "Not accepted"
        EXPIRED = "expired", "Registration or WoF expired"
        RETIRED = "retired", "No longer used"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    driver = models.ForeignKey(DriverProfile, on_delete=models.CASCADE, related_name="vehicles")
    make = models.CharField(max_length=40)
    model = models.CharField(max_length=40)
    year = models.PositiveSmallIntegerField()
    colour = models.CharField(max_length=30)
    # Registration plate: encrypted like the licence number
    plate_kid = models.CharField(max_length=20, blank=True)
    plate_wrapped_key = models.BinaryField(null=True, blank=True)
    plate_key_nonce = models.BinaryField(null=True, blank=True)
    plate_nonce = models.BinaryField(null=True, blank=True)
    plate_ciphertext = models.BinaryField(null=True, blank=True)
    registration_hint = models.CharField(max_length=2, blank=True)
    passenger_seats = models.PositiveSmallIntegerField(help_text="Not counting the driver.")
    rego_expires = models.DateField()
    wof_expires = models.DateField("WoF or CoF expires")
    insured = models.BooleanField(default=False)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.UNDER_REVIEW, db_index=True)
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=SET_NULL_IN_BUSINESS, related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reason = models.CharField(max_length=300, blank=True)
    reminded_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.CheckConstraint(condition=models.Q(passenger_seats__gte=1, passenger_seats__lte=7), name="fc_vehicle_seats"),
        ]

    def __str__(self):
        return f"{self.make} {self.model} ({self.colour})"

    @property
    def audit_label(self) -> str:
        return f"Vehicle {self.pk}"


# ---------------------------------------------------------------------------
# Task F.5: shared rides (carpools) and seat bookings. FarmConnect never handles money.
# ---------------------------------------------------------------------------
class Trip(models.Model):
    """A ride offered by an approved driver. Seats left are counted from accepted bookings, never stored."""

    class Status(models.TextChoices):
        PUBLISHED = "published", "Open"
        CANCELLED = "cancelled", "Cancelled"
        COMPLETED = "completed", "Completed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    driver = models.ForeignKey(DriverProfile, on_delete=models.PROTECT, related_name="trips")
    vehicle = models.ForeignKey(Vehicle, on_delete=models.PROTECT, related_name="trips")
    origin = models.ForeignKey(Region, on_delete=models.PROTECT, related_name="+")
    destination = models.ForeignKey(Region, on_delete=models.PROTECT, related_name="+")
    pickup = models.CharField(max_length=200)
    dropoff = models.CharField(max_length=200)
    departs_at = models.DateTimeField(help_text="Stored in UTC, shown in New Zealand time.")
    returns_at = models.DateTimeField(null=True, blank=True)
    seats_offered = models.PositiveSmallIntegerField()
    share_per_seat = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True, help_text="Empty = a free ride.")
    job = models.ForeignKey("Job", null=True, blank=True, on_delete=models.SET_NULL, related_name="trips")
    notes = models.TextField(max_length=500, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PUBLISHED)
    cancel_reason = models.CharField(max_length=300, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["departs_at", "pk"]
        indexes = [models.Index(fields=["status", "departs_at"]), models.Index(fields=["origin", "destination", "departs_at"])]
        constraints = [
            models.CheckConstraint(condition=models.Q(seats_offered__gte=1, seats_offered__lte=7), name="fc_trip_seats"),
            models.CheckConstraint(condition=models.Q(share_per_seat__isnull=True) | models.Q(share_per_seat__gt=0), name="fc_trip_share"),
            models.CheckConstraint(condition=~models.Q(origin=models.F("destination")), name="fc_trip_two_places"),
        ]

    def __str__(self):
        return f"Trip {self.pk}"

    @property
    def audit_label(self) -> str:
        return f"Trip {self.pk}"


class Booking(models.Model):
    """A passenger's request for 1-3 seats on a trip. Booking status and payment status are separate."""

    class Status(models.TextChoices):
        PENDING = "pending", "Waiting for the driver"
        ACCEPTED = "accepted", "Accepted"
        REJECTED = "rejected", "Not accepted"
        CANCELLED = "cancelled", "Cancelled"
        COMPLETED = "completed", "Completed"
        NO_SHOW = "no_show", "Did not come"

    class Payment(models.TextChoices):
        NOT_NEEDED = "not_needed", "Free ride"
        NOT_PAID = "not_paid", "Not paid yet"
        PAID = "paid", "Paid"

    class Method(models.TextChoices):
        NONE = "", "-"
        CASH = "cash", "Cash"
        BANK_TRANSFER = "bank_transfer", "Bank transfer"
        OTHER = "other", "Other"

    class By(models.TextChoices):
        NONE = "", "-"
        PASSENGER = "passenger", "Passenger"
        DRIVER = "driver", "Driver"
        STAFF = "staff", "Staff"
        SYSTEM = "system", "System"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    trip = models.ForeignKey(Trip, on_delete=models.PROTECT, related_name="bookings")
    passenger = models.ForeignKey(StudentProfile, on_delete=models.PROTECT, related_name="bookings")
    seats = models.PositiveSmallIntegerField(default=1)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    note = models.CharField(max_length=300, blank=True, help_text="From the passenger to the driver.")
    share_per_seat = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    total = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    payment_status = models.CharField(max_length=20, choices=Payment.choices, default=Payment.NOT_NEEDED)
    payment_method = models.CharField(max_length=20, choices=Method.choices, default="", blank=True)
    payment_marked_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=SET_NULL_IN_BUSINESS, related_name="+")
    payment_marked_at = models.DateTimeField(null=True, blank=True)
    requested_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.CharField(max_length=20, choices=By.choices, default="", blank=True)
    cancel_reason = models.CharField(max_length=300, blank=True)
    late_cancel = models.BooleanField(default=False)
    completed_at = models.DateTimeField(null=True, blank=True)
    reject_reason = models.CharField(max_length=300, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["requested_at", "pk"]
        indexes = [models.Index(fields=["trip", "status"]), models.Index(fields=["passenger", "status"])]
        constraints = [
            models.UniqueConstraint(fields=["trip", "passenger"], condition=models.Q(status__in=["pending", "accepted"]),
                                    name="fc_one_active_booking"),
            models.CheckConstraint(condition=models.Q(seats__gte=1, seats__lte=3), name="fc_booking_seats"),
        ]

    def __str__(self):
        return f"Booking {self.pk}"

    @property
    def audit_label(self) -> str:
        return f"Booking {self.pk}"
