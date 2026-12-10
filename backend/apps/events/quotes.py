"""
Packages and quotes (task 3.2, D-171 and D-177 to D-180).

Prices include GST (D-053). Every quote line keeps a copy of its name and
price (D-061). A draft can be changed; a sent version never changes: a change
makes a new draft version, and sending it replaces the old one (D-178). One
discount on the whole quote, as an amount or a percentage, with a reason the
customer sees (D-179). Quotes are valid for 14 days by default (D-180).
"""
from __future__ import annotations

import logging
import re
import secrets
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.utils import timezone

from apps.audit.services import audit
from apps.catalog.models import gst_in

from . import services
from .models import Enquiry, EnquiryActivity, Package, Quote, QuoteLine, QuoteSettings

CENT = Decimal("0.01")
MAX_LINES = 50
MAX_QUANTITY = Decimal("10000")
MAX_PRICE = Decimal("100000")
MAX_TOTAL = Decimal("1000000")
MAX_VALID_DAYS = 365
Q = Quote.Status
log = logging.getLogger(__name__)
# The warning the AI draft puts on top of the message (task 3.4). It must be removed before a quote is sent.
AI_DRAFT_RE = re.compile(r"Drafted by AI on [^\n]*?Check every line before you mark it as sent\.\n*")


def money(value) -> Decimal:
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def current_settings() -> QuoteSettings:
    row, _ = QuoteSettings.objects.get_or_create(pk=1)
    return row


def _number(value, field: str, *, label: str, low: Decimal, high: Decimal, low_ok: bool = True) -> Decimal:
    try:
        number = Decimal(str(value).strip().replace("$", "").replace(",", ""))
    except (InvalidOperation, AttributeError):
        raise ValidationError({field: f"{label}: use a number."}) from None
    if not number.is_finite() or number != number.quantize(CENT):
        raise ValidationError({field: f"{label}: use at most 2 decimal places."})
    if number > high or number < low or (number == low and not low_ok):
        raise ValidationError({field: f"{label}: use a number {'from' if low_ok else 'above'} {low} {'to' if low_ok else 'up to'} {high:,}."})
    return number


def _text(value, field: str, label: str, limit: int, *, required: bool = False) -> str:
    value = str(value or "").strip()
    if required and not value:
        raise ValidationError({field: f"{label}: required."})
    if len(value) > limit:
        raise ValidationError({field: f"{label}: at most {limit} characters."})
    return value


# ---------------------------------------------------------------------------
# Settings and packages
# ---------------------------------------------------------------------------
def save_settings(data: dict, *, actor=None) -> QuoteSettings:
    row = current_settings()
    changed = {}
    if "valid_days" in data:
        days = _number(data["valid_days"], "valid_days", label="Valid for", low=Decimal(1), high=Decimal(MAX_VALID_DAYS))
        if days != days.to_integral_value():
            raise ValidationError({"valid_days": "Valid for: use whole days."})
        changed["valid_days"] = int(days)
    if "terms" in data:
        changed["terms"] = _text(data["terms"], "terms", "Terms", 3000)
    for key, value in changed.items():
        setattr(row, key, value)
    row.save()
    audit("events.quote_settings", actor=actor, metadata={"fields": sorted(changed)})
    return row


def clean_package(data: dict, *, existing: Package | None = None) -> dict:
    out = {}
    def has(key):
        return existing is None or key in data
    if has("name"):
        out["name"] = _text(data.get("name"), "name", "Name", 100, required=True)
        clash = Package.objects.filter(name__iexact=out["name"])
        if existing is not None:
            clash = clash.exclude(pk=existing.pk)
        if clash.exists():
            raise ValidationError({"name": "There is already a package with this name."})
    if has("description"):
        out["description"] = _text(data.get("description"), "description", "Description", 1000)
    if has("items"):
        out["items"] = "\n".join(line.strip() for line in _text(data.get("items"), "items", "What is included", 3000).splitlines() if line.strip())
    if has("price_per_guest"):
        out["price_per_guest"] = _number(data.get("price_per_guest", ""), "price_per_guest", label="Price per guest", low=Decimal(0), high=MAX_PRICE, low_ok=False)
    if has("min_guests"):
        guests = _number(data.get("min_guests", 1), "min_guests", label="Minimum guests", low=Decimal(1), high=MAX_QUANTITY)
        if guests != guests.to_integral_value():
            raise ValidationError({"min_guests": "Minimum guests: use a whole number."})
        out["min_guests"] = int(guests)
    if "is_active" in data:
        out["is_active"] = bool(data["is_active"])
    if "sort_order" in data:
        try:
            out["sort_order"] = max(0, min(int(data["sort_order"]), 1000))
        except (TypeError, ValueError):
            raise ValidationError({"sort_order": "Order: use a whole number."}) from None
    return out


def create_package(data: dict, *, actor=None) -> Package:
    package = Package.objects.create(**clean_package(data))
    audit("events.package_create", target=package, actor=actor, metadata={"price_per_guest": str(package.price_per_guest)})
    return package


def update_package(package: Package, data: dict, *, actor=None) -> Package:
    values = clean_package(data, existing=package)
    changes = {k: [str(getattr(package, k)), str(v)] for k, v in values.items() if getattr(package, k) != v}
    for key, value in values.items():
        setattr(package, key, value)
    package.save()
    if changes:
        audit("events.package_update", target=package, actor=actor,
              changes={k: v for k, v in changes.items() if k in ("price_per_guest", "min_guests", "is_active", "name")},
              metadata={"fields": sorted(changes)})
    return package


def delete_package(package: Package, *, actor=None) -> None:
    """Only a package no quote has used: quotes keep a link to it for reports (switch it off instead)."""
    if QuoteLine.objects.filter(package=package).exists():
        raise ValidationError("A quote uses this package. Switch it off (Offered) instead.")
    audit("events.package_delete", target=package, actor=actor)
    package.delete()


# ---------------------------------------------------------------------------
# Working out a quote
# ---------------------------------------------------------------------------
def totals(lines: list[dict], kind: str, value: Decimal) -> dict:
    """Subtotal, discount, total and the GST included, from cleaned lines."""
    subtotal = money(sum((line["line_total"] for line in lines), Decimal(0)))
    if kind == Quote.Discount.PERCENT:
        discount = money(subtotal * value / 100)
    elif kind == Quote.Discount.AMOUNT:
        discount = money(value)
    else:
        discount = Decimal("0.00")
    # save_draft() refuses an amount over the subtotal and a percentage over 100, so the discount never exceeds it
    total = subtotal - discount
    return {"subtotal": subtotal, "discount_amount": discount, "total": total, "gst": gst_in(total)}


def clean_lines(rows, *, quote: Quote) -> list[dict]:
    if not isinstance(rows, list):
        raise ValidationError({"lines": "Send the lines as a list."})
    if len(rows) > MAX_LINES:
        raise ValidationError({"lines": f"At most {MAX_LINES} lines."})
    known = {line.package_id for line in quote.lines.all() if line.package_id}
    out = []
    for n, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            raise ValidationError({"lines": f"Line {n}: not understood."})
        where = f"Line {n}"
        kind = row.get("kind")
        if kind not in QuoteLine.Kind.values:
            raise ValidationError({"lines": f"{where}: choose a package or an extra."})
        package = None
        if kind == QuoteLine.Kind.PACKAGE:
            package = Package.objects.filter(pk=row.get("package") or 0).first()
            if package is None or (not package.is_active and package.pk not in known):
                raise ValidationError({"lines": f"{where}: this package is not offered."})
            unit = QuoteLine.Unit.GUEST
        else:
            unit = row.get("unit") or QuoteLine.Unit.EACH
            if unit not in QuoteLine.Unit.values:
                raise ValidationError({"lines": f"{where}: unknown unit."})
        try:
            name = _text(row.get("name") or (package.name if package else ""), "lines", f"{where}, name", 100, required=True)
            description = _text(row.get("description") if "description" in row else (package.items if package else ""), "lines", f"{where}, description", 3000)
            quantity = _number(row.get("quantity", ""), "lines", label=f"{where}, quantity", low=Decimal(0), high=MAX_QUANTITY, low_ok=False)
            price = row.get("unit_price")
            if price in (None, "") and package is not None:
                price = package.price_per_guest  # a new package line takes the package's price
            unit_price = _number("" if price is None else price, "lines", label=f"{where}, price", low=Decimal(0), high=MAX_PRICE)
        except ValidationError as exc:
            raise ValidationError({"lines": " ".join(exc.message_dict["lines"])}) from None
        if unit == QuoteLine.Unit.GUEST and quantity != quantity.to_integral_value():
            raise ValidationError({"lines": f"{where}: use a whole number of guests."})
        out.append({"kind": kind, "package": package, "name": name, "description": description, "quantity": quantity,
                    "unit": unit, "unit_price": unit_price, "line_total": money(quantity * unit_price), "sort_order": n})
    return out


def warnings(quote: Quote) -> list[str]:
    """Things to check before sending; they do not stop staff."""
    out = []
    for line in quote.lines.all():
        if line.kind == QuoteLine.Kind.PACKAGE and line.package and line.quantity < line.package.min_guests:
            out.append(f"{line.name}: the package is for at least {line.package.min_guests} guests; the quote has {line.quantity:.0f}.")
    if quote.guests and any(l.kind == QuoteLine.Kind.PACKAGE and l.quantity != quote.guests for l in quote.lines.all()):
        out.append(f"The quote is for {quote.guests} guests, but a package line has a different number.")
    if quote.valid_until < timezone.localdate():
        out.append("The valid-until date has passed.")
    if quote.enquiry.event_date and quote.valid_until > quote.enquiry.event_date:
        out.append("The quote is valid until after the event date.")
    return out


# ---------------------------------------------------------------------------
# Drafts, sending and new versions
# ---------------------------------------------------------------------------
def _log(enquiry: Enquiry, text: str, actor) -> None:
    email = getattr(actor, "email", "") if actor is not None and getattr(actor, "is_authenticated", False) else ""
    EnquiryActivity.objects.create(enquiry=enquiry, kind=EnquiryActivity.Kind.QUOTE, text=text, by_email=email)


@transaction.atomic
def create(enquiry: Enquiry, *, actor=None) -> Quote:
    enquiry = Enquiry.objects.select_for_update(of=("self",)).get(pk=enquiry.pk)
    if enquiry.status == Enquiry.Status.LOST:
        raise ValidationError("This enquiry is lost. Move it back first.")
    current_settings()  # make sure the row exists, then lock it so two quotes never get the same number
    settings = QuoteSettings.objects.select_for_update().get(pk=1)
    number = settings.next_number
    settings.next_number = number + 1
    settings.save(update_fields=["next_number", "updated_at"])
    quote = Quote.objects.create(
        enquiry=enquiry, number=number, guests=enquiry.guests, terms=settings.terms,
        valid_until=timezone.localdate() + timedelta(days=settings.valid_days),
        created_by=actor if getattr(actor, "is_authenticated", False) else None)
    _log(enquiry, f"Quote {quote.label} started", actor)
    audit("events.quote_create", target=quote, actor=actor, metadata={"enquiry": enquiry.pk})
    return quote


@transaction.atomic
def save_draft(quote: Quote, data: dict, *, actor=None) -> Quote:
    """Replace the draft with what staff sent. `revision` must match, so nobody overwrites someone else's change."""
    quote = Quote.objects.select_for_update().get(pk=quote.pk)
    if quote.status != Q.DRAFT:
        raise ValidationError("Only a draft can be changed. Make a new version instead.")
    if str(data.get("revision", "")) != str(quote.revision):
        raise ValidationError({"revision": "Someone else changed this quote. Reload it to see their change."})
    lines = clean_lines(data.get("lines", []), quote=quote)
    kind = data.get("discount_kind") or ""
    if kind not in Quote.Discount.values:
        raise ValidationError({"discount_kind": "Choose no discount, an amount or a percentage."})
    value = Decimal("0")
    reason = ""
    if kind:
        high = Decimal(100) if kind == Quote.Discount.PERCENT else MAX_TOTAL
        value = _number(data.get("discount_value", ""), "discount_value", label="Discount", low=Decimal(0), high=high, low_ok=False)
        reason = _text(data.get("discount_reason"), "discount_reason", "Reason for the discount", 120, required=True)
    sums = totals(lines, kind, value)
    if kind == Quote.Discount.AMOUNT and value > sums["subtotal"]:
        raise ValidationError({"discount_value": "The discount is more than the quote."})
    if sums["subtotal"] > MAX_TOTAL:
        raise ValidationError({"lines": f"The quote is over NZ${MAX_TOTAL:,.0f}."})
    guests = data.get("guests")
    if guests in (None, ""):
        guests = None
    else:
        number = _number(guests, "guests", label="Guests", low=Decimal(1), high=MAX_QUANTITY)
        if number != number.to_integral_value():
            raise ValidationError({"guests": "Guests: use a whole number."})
        guests = int(number)
    try:
        valid_until = date.fromisoformat(str(data.get("valid_until", ""))[:10])
    except ValueError:
        raise ValidationError({"valid_until": "Use a date like 2026-12-24."}) from None
    if valid_until > timezone.localdate() + timedelta(days=MAX_VALID_DAYS):
        raise ValidationError({"valid_until": "At most a year ahead."})

    quote.lines.all().delete()
    QuoteLine.objects.bulk_create([QuoteLine(quote=quote, **line) for line in lines])
    quote.guests = guests
    quote.valid_until = valid_until
    quote.notes = _text(data.get("notes"), "notes", "Message to the customer", 3000)
    quote.terms = _text(data.get("terms"), "terms", "Terms", 3000)
    quote.discount_kind, quote.discount_value, quote.discount_reason = kind, value, reason
    for key, amount in sums.items():
        setattr(quote, key, amount)
    quote.revision += 1
    quote.save()
    audit("events.quote_save", target=quote, actor=actor, metadata={"lines": len(lines), "total": str(quote.total)})
    return quote


@transaction.atomic
def mark_sent(quote: Quote, *, actor=None) -> Quote:
    """
    Staff sent the quote themselves (task 3.3 adds the customer's link).
    Locks this version, replaces the older sent version, and moves the
    enquiry to Quoted.
    """
    quote = Quote.objects.select_for_update().select_related("enquiry").get(pk=quote.pk)
    if quote.status != Q.DRAFT:
        raise ValidationError("Only a draft can be sent.")
    if not quote.lines.exists():
        raise ValidationError("Add at least one line first.")
    if quote.valid_until < timezone.localdate():
        raise ValidationError({"valid_until": "The valid-until date has passed. Change it first."})
    if quote.enquiry.status == Enquiry.Status.LOST:
        raise ValidationError("This enquiry is lost. Move it back first.")
    if AI_DRAFT_RE.search(quote.notes or ""):
        raise ValidationError({"notes": "Remove the line that starts “Drafted by AI on” from the message, after you have checked every line."})
    if Quote.objects.filter(number=quote.number, status=Q.ACCEPTED).exists():
        raise ValidationError("The customer accepted this quote. Delete this draft and start a new quote instead.")
    older = list(Quote.objects.select_for_update().filter(number=quote.number, status=Q.SENT).exclude(pk=quote.pk))
    Quote.objects.filter(pk__in=[q.pk for q in older]).update(status=Q.REPLACED)
    quote.status = Q.SENT
    quote.sent_at = timezone.now()
    quote.sent_by_email = getattr(actor, "email", "") if getattr(actor, "is_authenticated", False) else ""
    quote.public_token = secrets.token_urlsafe(32)  # the customer's private link (task 3.3); the log has the label only
    quote.save(update_fields=["status", "sent_at", "sent_by_email", "public_token", "updated_at"])
    _log(quote.enquiry, f"Quote {quote.label} sent (NZ${quote.total:,.2f})", actor)
    audit("events.quote_sent", target=quote, actor=actor, metadata={"total": str(quote.total), "replaced": [q.pk for q in older]})
    if quote.enquiry.status in (Enquiry.Status.NEW, Enquiry.Status.CONTACTED):
        from . import services

        services.set_status(quote.enquiry, Enquiry.Status.QUOTED, actor=actor)
    return quote


@transaction.atomic
def new_version(quote: Quote, *, actor=None) -> Quote:
    """A draft copy of a sent quote with the next version number. If a draft already exists, that draft."""
    quote = Quote.objects.select_for_update().get(pk=quote.pk)
    if quote.status == Q.ACCEPTED:
        raise ValidationError("The customer accepted this quote, so it cannot be changed. Start a new quote instead.")
    draft = Quote.objects.filter(number=quote.number, status=Q.DRAFT).first()
    if draft is not None:
        return draft
    if quote.status != Q.SENT:
        raise ValidationError("Only the sent version can be changed.")
    if quote.enquiry.status == Enquiry.Status.LOST:
        raise ValidationError("This enquiry is lost. Move it back first.")
    latest = Quote.objects.filter(number=quote.number).order_by("-version").values_list("version", flat=True).first()
    copy = Quote.objects.create(
        enquiry=quote.enquiry, number=quote.number, version=latest + 1, guests=quote.guests,
        valid_until=max(quote.valid_until, timezone.localdate() + timedelta(days=current_settings().valid_days)),
        notes=quote.notes, terms=quote.terms, discount_kind=quote.discount_kind, discount_value=quote.discount_value,
        discount_reason=quote.discount_reason, subtotal=quote.subtotal, discount_amount=quote.discount_amount,
        total=quote.total, gst=quote.gst, created_by=actor if getattr(actor, "is_authenticated", False) else None)
    QuoteLine.objects.bulk_create([
        QuoteLine(quote=copy, kind=l.kind, package=l.package, name=l.name, description=l.description, quantity=l.quantity,
                  unit=l.unit, unit_price=l.unit_price, line_total=l.line_total, sort_order=l.sort_order)
        for l in quote.lines.all()])
    _log(quote.enquiry, f"Quote {copy.label} started from {quote.label}", actor)
    audit("events.quote_new_version", target=copy, actor=actor, metadata={"from": quote.pk})
    return copy


def cancel(quote: Quote, reason: str, *, actor=None) -> Quote:
    reason = _text(reason, "reason", "Reason", 200, required=True)
    with transaction.atomic():
        quote = Quote.objects.select_for_update().get(pk=quote.pk)
        if quote.status == Q.ACCEPTED:
            raise ValidationError("The customer accepted this quote, so it cannot be cancelled.")
        if quote.status != Q.SENT:
            raise ValidationError("Only a sent quote can be cancelled. Delete a draft instead.")
        quote.status = Q.CANCELLED
        quote.cancel_reason = reason
        quote.save(update_fields=["status", "cancel_reason", "updated_at"])
        _log(quote.enquiry, f"Quote {quote.label} cancelled: {reason}", actor)
        audit("events.quote_cancel", target=quote, actor=actor)
    return quote


def delete_draft(quote: Quote, *, actor=None) -> None:
    if quote.status != Q.DRAFT:
        raise ValidationError("Only a draft can be deleted. Cancel a sent quote instead.")
    label = quote.label
    _log(quote.enquiry, f"Draft quote {label} deleted", actor)
    audit("events.quote_delete", target=quote, actor=actor)
    quote.delete()


# ---------------------------------------------------------------------------
# The customer's link (task 3.3, D-221 and D-222)
# ---------------------------------------------------------------------------
class AlreadyAccepted(ValidationError):
    """Raised by accept() when the customer has already accepted; the page says when."""


def public_state(quote: Quote, today: date | None = None) -> str:
    """What the customer's link shows: open, expired, accepted, replaced, cancelled or unavailable."""
    today = today or timezone.localdate()
    if quote.status == Q.ACCEPTED:
        return "accepted"
    if quote.status == Q.REPLACED:
        return "replaced"
    if quote.status == Q.CANCELLED:
        return "cancelled"
    if quote.status != Q.SENT or quote.enquiry.status == Enquiry.Status.LOST:
        return "unavailable"  # drafts never reach a customer; a lost enquiry closes its quotes
    if quote.valid_until < today:  # valid until the end of the valid-until day, business time
        return "expired"
    return "open"


def public_url(quote: Quote) -> str | None:
    """The full customer link on the business's own address, for sent and accepted versions."""
    from apps.health.services import current_tenant
    from apps.tenants.domains import main_address, site_url

    if not quote.public_token or quote.status not in (Q.SENT, Q.ACCEPTED):
        return None
    tenant = current_tenant()
    host = main_address(tenant) if tenant else ""
    return site_url(host, None, f"/quote/{quote.public_token}/") if host else None


def clean_customer_name(value) -> str:
    name = " ".join(str(value or "").split())
    if len(name) < 2:
        raise ValidationError({"customer_name": "Please give your full name (at least 2 letters)."})
    if len(name) > 120:
        raise ValidationError({"customer_name": "Your name: at most 120 characters."})
    return name


@transaction.atomic
def accept(quote: Quote, name, *, ip: str | None = None) -> Quote:
    """The customer accepts a sent, open version. Takes no money (task 3.5)."""
    name = clean_customer_name(name)
    quote = Quote.objects.select_for_update().select_related("enquiry").get(pk=quote.pk)
    state = public_state(quote)
    if state == "accepted":
        raise AlreadyAccepted(f"This quote was already accepted on {timezone.localtime(quote.accepted_at):%d %B %Y}.")
    if state != "open":
        raise ValidationError("This quote can no longer be accepted. Ask us for a new one.")
    quote.status = Q.ACCEPTED
    quote.accepted_at = timezone.now()
    quote.accepted_name = name
    quote.accepted_ip = ip
    quote.save(update_fields=["status", "accepted_at", "accepted_name", "accepted_ip", "updated_at"])
    enquiry = quote.enquiry
    EnquiryActivity.objects.create(enquiry=enquiry, kind=EnquiryActivity.Kind.QUOTE,
                                   text=f"Quote {quote.label} accepted by the customer online", by_email="")
    if enquiry.status != Enquiry.Status.WON:
        services.set_status(enquiry, Enquiry.Status.WON, actor=None)
    audit("events.quote_accepted", target=quote, metadata={"enquiry": enquiry.pk})
    schedule_accepted_email(quote)
    return quote


def schedule_accepted_email(quote: Quote) -> None:
    if not services.current_settings().email_staff:
        return
    schema, pk = connection.schema_name, quote.pk

    def start():
        from .tasks import quote_accepted_email_task

        quote_accepted_email_task.delay(schema, pk)

    transaction.on_commit(start)


def send_accepted_email(quote: Quote) -> bool:
    """One short email to the staff who handle enquiries. No name, no amounts, no message."""
    from django.core.mail import send_mail

    from apps.health.services import current_tenant
    from apps.setup.services import business_name
    from apps.tenants.domains import main_address, site_url

    recipients = services.staff_recipients()
    if not recipients:
        return False
    tenant = current_tenant()
    link = site_url(main_address(tenant), None, f"/app/enquiries/{quote.enquiry_id}") if tenant else ""
    when = f"{timezone.localtime(quote.accepted_at):%A %d %B %Y}" if quote.accepted_at else ""
    body = f"Quote {quote.label} was accepted online on {when}.\n\nOpen the enquiry: {link}\n"
    try:
        send_mail(f"Quote {quote.label} accepted ({business_name()})", body, None, recipients)
    except Exception:  # noqa: BLE001 - the email must not undo the acceptance
        log.exception("Accepted-quote email could not be sent")
        return False
    audit("events.quote_accepted_email", target=quote, metadata={"recipients": len(recipients)})
    return True
