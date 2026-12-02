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

from apps.core.business import PROTECT_IN_BUSINESS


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
