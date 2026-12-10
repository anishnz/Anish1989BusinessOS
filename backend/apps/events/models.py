"""
Enquiries for catering and events (task 3.1, D-168 and D-172 to D-176).

An enquiry comes from the website form, a WhatsApp chat (the AI or a staff
member) or staff. It holds the event details the business needs for a quote.
The contact details are kept as the person gave them; the enquiry is also
linked to a customer record. All of it is personal data: it is removed when
the customer's personal data is removed, and never copied into the audit log.
"""
from django.conf import settings
from django.db import models

from apps.core.business import SET_NULL_IN_BUSINESS


class EnquirySettings(models.Model):
    """One row per business (pk=1)."""

    form_enabled = models.BooleanField("Website enquiry form", default=True,
                                       help_text="Shows the form at /enquiry/ and an “Ask for a quote” button on the website.")
    form_heading = models.CharField("Form heading", max_length=80, default="Ask for a quote")
    form_intro = models.TextField("Text above the form", max_length=600, blank=True,
                                  default="Tell us about your event. We will reply with a quote, usually within one working day.")
    thanks_text = models.TextField("Thank-you text", max_length=600, blank=True,
                                   default="Thank you. We have your enquiry and will be in touch soon.")
    email_staff = models.BooleanField("Email staff about new enquiries", default=True,
                                      help_text="Goes to every active staff member with Catering and events – Edit.")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "enquiry settings"
        verbose_name_plural = "enquiry settings"

    def __str__(self):
        return "Enquiry settings"


class Enquiry(models.Model):
    class Source(models.TextChoices):
        WEBSITE = "website", "Website form"
        WHATSAPP = "whatsapp", "WhatsApp"
        STAFF = "staff", "Added by staff"

    class Status(models.TextChoices):
        NEW = "new", "New"
        CONTACTED = "contacted", "Contacted"
        QUOTED = "quoted", "Quoted"
        WON = "won", "Won"
        LOST = "lost", "Lost"

    class EventType(models.TextChoices):
        WEDDING = "wedding", "Wedding"
        BIRTHDAY = "birthday", "Birthday"
        CORPORATE = "corporate", "Work or corporate"
        CULTURAL = "cultural", "Cultural or festival"
        RELIGIOUS = "religious", "Religious (puja, bratabandha)"
        MEMORIAL = "memorial", "Funeral or memorial"
        PARTY = "party", "Party or gathering"
        OTHER = "other", "Other"

    source = models.CharField(max_length=20, choices=Source.choices)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.NEW)
    lost_reason = models.CharField(max_length=200, blank=True)
    customer = models.ForeignKey("customers.Customer", null=True, blank=True, on_delete=models.SET_NULL, related_name="enquiries")
    conversation = models.ForeignKey("inbox.Conversation", null=True, blank=True, on_delete=models.SET_NULL, related_name="enquiries")
    assigned_to = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=SET_NULL_IN_BUSINESS, related_name="+")

    # The contact details as given (the customer record may say something else)
    contact_name = models.CharField(max_length=150, blank=True)
    contact_phone = models.CharField(max_length=20, blank=True)
    contact_email = models.EmailField(blank=True)

    # The event
    event_type = models.CharField(max_length=20, choices=EventType.choices, blank=True)
    event_date = models.DateField(null=True, blank=True)
    start_time = models.TimeField(null=True, blank=True)
    end_time = models.TimeField(null=True, blank=True)
    venue = models.CharField(max_length=300, blank=True, help_text="Name and address, or “not booked yet”.")
    guests = models.PositiveIntegerField(null=True, blank=True)
    menu = models.TextField(blank=True, max_length=2000, help_text="Food and drinks they would like.")
    dietary_needs = models.TextField(blank=True, max_length=1000, help_text="For example vegetarian, halal, no beef, nut allergy (how many guests).")
    budget = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, help_text="NZ$ including GST, as given.")
    message = models.TextField(blank=True, max_length=3000, help_text="Anything else, in the customer's own words.")

    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=SET_NULL_IN_BUSINESS, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    status_changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name_plural = "enquiries"
        indexes = [models.Index(fields=["status", "created_at"]), models.Index(fields=["event_date"])]

    def __str__(self):
        return f"Enquiry #{self.pk}"

    @property
    def audit_label(self) -> str:
        return f"Enquiry #{self.pk}"

    @property
    def name(self) -> str:
        if self.contact_name:
            return self.contact_name
        if self.customer and not self.customer.is_anonymised:
            return self.customer.name
        return ""


class EnquiryActivity(models.Model):
    """What happened to an enquiry: created, status changes, details changed, staff notes."""

    class Kind(models.TextChoices):
        CREATED = "created", "Created"
        STATUS = "status", "Status changed"
        CHANGED = "changed", "Details changed"
        NOTE = "note", "Note"
        QUOTE = "quote", "Quote"

    enquiry = models.ForeignKey(Enquiry, on_delete=models.CASCADE, related_name="activities")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    text = models.TextField(blank=True, max_length=2000)
    by_email = models.CharField(max_length=254, blank=True, help_text="Empty: the system, the AI or the customer.")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]
        verbose_name_plural = "enquiry activities"


# ---------------------------------------------------------------------------
# Packages and quotes (task 3.2, D-171 and D-177 to D-180)
# ---------------------------------------------------------------------------
class QuoteSettings(models.Model):
    """One row per business (pk=1)."""

    valid_days = models.PositiveSmallIntegerField("Quotes are valid for (days)", default=14,
                                                  help_text="Staff can change the date on each quote.")
    terms = models.TextField("Terms on every quote", max_length=3000, blank=True,
                             default="Prices are in NZ$ and include GST. The final number of guests is needed 7 days before the event.")
    next_number = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "quote settings"
        verbose_name_plural = "quote settings"

    def __str__(self):
        return "Quote settings"


class Package(models.Model):
    """A per-guest package, for example "Gold menu, NZ$45 per guest, at least 30 guests"."""

    name = models.CharField(max_length=100)
    description = models.TextField(max_length=1000, blank=True, help_text="One or two sentences for the customer.")
    items = models.TextField(max_length=3000, blank=True, help_text="What is included, one item per line.")
    price_per_guest = models.DecimalField(max_digits=9, decimal_places=2, help_text="NZ$ including GST.")
    min_guests = models.PositiveIntegerField(default=1)
    is_active = models.BooleanField("Offered", default=True)
    sort_order = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sort_order", "name", "id"]
        constraints = [models.UniqueConstraint(models.functions.Lower("name"), name="events_package_name_unique")]

    def __str__(self):
        return self.name

    @property
    def audit_label(self) -> str:
        return f"Package {self.name}"


class Quote(models.Model):
    """
    One version of a quote. Q-12 version 1 is sent; a change makes Q-12
    version 2 (a draft); when version 2 is sent, version 1 becomes Replaced.
    A sent version never changes (D-178).
    """

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SENT = "sent", "Sent"
        REPLACED = "replaced", "Replaced by a newer version"
        CANCELLED = "cancelled", "Cancelled"
        ACCEPTED = "accepted", "Accepted by the customer"

    class Discount(models.TextChoices):
        NONE = "", "No discount"
        AMOUNT = "amount", "Amount (NZ$)"
        PERCENT = "percent", "Percentage"

    enquiry = models.ForeignKey(Enquiry, on_delete=models.PROTECT, related_name="quotes")
    number = models.PositiveIntegerField()
    version = models.PositiveSmallIntegerField(default=1)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    revision = models.PositiveIntegerField(default=1, help_text="Goes up on every save, so two people cannot overwrite each other.")

    guests = models.PositiveIntegerField(null=True, blank=True)
    valid_until = models.DateField()
    notes = models.TextField("Message to the customer", max_length=3000, blank=True)
    terms = models.TextField(max_length=3000, blank=True)

    discount_kind = models.CharField(max_length=10, choices=Discount.choices, blank=True, default="")
    discount_value = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    discount_reason = models.CharField(max_length=120, blank=True)

    # Worked out on every save (prices include GST)
    subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    discount_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    gst = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=SET_NULL_IN_BUSINESS, related_name="+")
    sent_by_email = models.CharField(max_length=254, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    cancel_reason = models.CharField(max_length=200, blank=True)

    # The customer's private link (task 3.3): made when the version is sent, empty (NULL) before that
    public_token = models.CharField(max_length=64, unique=True, null=True, blank=True, default=None)
    # Accepted on the customer's page (task 3.3). The name and address are personal data.
    accepted_at = models.DateTimeField(null=True, blank=True)
    accepted_name = models.CharField(max_length=120, blank=True)
    accepted_ip = models.GenericIPAddressField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-number", "-version"]
        constraints = [
            models.UniqueConstraint(fields=["number", "version"], name="events_quote_number_version_unique"),
            models.UniqueConstraint(fields=["number"], condition=models.Q(status="draft"), name="events_quote_one_draft_per_number"),
        ]

    def __str__(self):
        return self.label

    @property
    def label(self) -> str:
        return f"Q-{self.number:04d}" + (f" v{self.version}" if self.version > 1 else "")

    @property
    def audit_label(self) -> str:
        return f"Quote {self.label}"


class QuoteLine(models.Model):
    class Kind(models.TextChoices):
        PACKAGE = "package", "Package"
        EXTRA = "extra", "Extra"

    class Unit(models.TextChoices):
        GUEST = "guest", "per guest"
        HOUR = "hour", "per hour"
        EACH = "each", "each"

    quote = models.ForeignKey(Quote, on_delete=models.CASCADE, related_name="lines")
    kind = models.CharField(max_length=10, choices=Kind.choices)
    package = models.ForeignKey(Package, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    # A copy of the name and price at the time (D-061): changing a package never changes a quote
    name = models.CharField(max_length=100)
    description = models.TextField(max_length=3000, blank=True)
    quantity = models.DecimalField(max_digits=9, decimal_places=2)
    unit = models.CharField(max_length=10, choices=Unit.choices)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    line_total = models.DecimalField(max_digits=12, decimal_places=2)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "id"]
