"""
The public enquiry form (task 3.1, D-172 and D-173): /enquiry/ on a
business's address, and /enquiry/thanks/ after sending.

Like the website (D-164) it sets no cookies and has no session, so there is
no CSRF token: the form only creates a new enquiry, and the spam checks in
spam.py protect it. Nothing about other enquiries or customers is shown.
"""
from __future__ import annotations

import base64
import hashlib
import re
from decimal import Decimal

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import connection
from django.http import Http404, HttpResponse, HttpResponseRedirect
from django.template.loader import render_to_string
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods, require_safe

from apps.accounts.security import client_ip

from . import quotes, services, spam
from .models import Enquiry, Quote

FIELDS = ("contact_name", "contact_phone", "contact_email", "event_type", "event_date", "start_time", "guests", "venue",
          "menu", "dietary_needs", "budget", "message")
CSP = ("default-src 'self'; script-src 'none'; style-src 'self'; img-src 'self' data:; frame-ancestors 'none'; "
       "base-uri 'none'; form-action 'self'")
CSP_TURNSTILE = (f"default-src 'self'; script-src {spam.TURNSTILE_ORIGIN}; frame-src {spam.TURNSTILE_ORIGIN}; "
                 f"connect-src {spam.TURNSTILE_ORIGIN}; style-src 'self'; img-src 'self' data:; frame-ancestors 'none'; "
                 "base-uri 'none'; form-action 'self'")


def _require_form() -> None:
    if not services.form_available():
        raise Http404("No enquiry form here.")


def _page(template: str, context: dict, *, keys=None, status: int = 200) -> HttpResponse:
    from apps.setup.services import business_name

    settings = services.current_settings()
    html = render_to_string(template, {"business": business_name(), "s": settings, "year": timezone.localdate().year,
                                       "turnstile": keys, "turnstile_script": spam.TURNSTILE_SCRIPT, **context})
    response = HttpResponse(html, status=status)
    response["Content-Security-Policy"] = CSP_TURNSTILE if keys else CSP
    response["Referrer-Policy"] = "same-origin"
    return response


def _form(values: dict, errors: dict, keys, *, status: int = 200) -> HttpResponse:
    today = timezone.localdate()
    return _page("events/enquiry_form.html", {
        "v": values, "errors": errors, "types": Enquiry.EventType.choices, "stamp": spam.stamp(),
        "honeypot": spam.HONEYPOT, "today": today.isoformat(),
    }, keys=keys, status=status)


@never_cache
@csrf_exempt
@require_http_methods(["GET", "HEAD", "POST"])
def enquiry_form(request):
    _require_form()
    keys = spam.turnstile()
    if request.method != "POST":
        return _form({}, {}, keys)

    values = {k: str(request.POST.get(k, "")).strip() for k in FIELDS}
    values["marketing"] = request.POST.get("marketing") == "yes"
    if request.POST.get(spam.HONEYPOT):  # a bot: pretend it worked, save nothing
        return HttpResponseRedirect("/enquiry/thanks/")
    errors: dict[str, str] = {}
    if not spam.stamp_ok(request.POST.get("started", "")):
        errors["form"] = "The form was sent too quickly or is too old. Please check your details and send it again."
    elif spam.over_limit(client_ip(request)):
        return _form(values, {"form": "Too many enquiries were sent. Please try again later, or call or message us."}, keys, status=429)
    elif keys is not None:
        passed, _reason = spam.check_turnstile(keys, request.POST.get("cf-turnstile-response", ""),
                                               address=client_ip(request), host=request.get_host().split(":")[0])
        if not passed:
            errors["form"] = "The spam check did not pass. Please try again."

    # What the form needs (the AI and staff may leave these empty)
    if not values["contact_name"]:
        errors["contact_name"] = "Please give your name."
    if not values["contact_phone"] and not values["contact_email"]:
        errors["contact_phone"] = "Please give a phone number or an email address, so we can reply."
    if not values["event_date"]:
        errors["event_date"] = "Please give the date of the event."
    if not values["guests"]:
        errors["guests"] = "Please give the number of guests (a rough number is fine)."
    try:
        services.clean_details(values)
    except ValidationError as exc:
        for key, messages in getattr(exc, "message_dict", {"form": exc.messages}).items():
            errors.setdefault(key, " ".join(messages))
    if errors:
        return _form(values, errors, keys, status=400)
    try:
        services.create(values, source=Enquiry.Source.WEBSITE, marketing_consent=values["marketing"])
    except ValidationError as exc:
        return _form(values, {k: " ".join(v) for k, v in getattr(exc, "message_dict", {"form": exc.messages}).items()}, keys, status=400)
    return HttpResponseRedirect("/enquiry/thanks/")


@require_safe
def enquiry_thanks(request):
    _require_form()
    response = _page("events/enquiry_thanks.html", {})
    response["Cache-Control"] = "public, max-age=300"
    return response


# ---------------------------------------------------------------------------
# The customer's quote page (task 3.3): /quote/<token>/ on a business's address
# ---------------------------------------------------------------------------
# A private link. It shows the sent version only, read-only, plus one form to accept it.
# It has a CSRF token (the form changes data), and the one script (the print button)
# is allowed by its hash only, so nothing else can run.
PRINT_SCRIPT = 'document.getElementById("print-quote").addEventListener("click",function(){window.print();});'
PRINT_SCRIPT_HASH = "sha256-" + base64.b64encode(hashlib.sha256(PRINT_SCRIPT.encode()).digest()).decode()
QUOTE_CSP = (f"default-src 'self'; script-src '{PRINT_SCRIPT_HASH}'; style-src 'self'; img-src 'self' data:; "
             "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
TOKEN_FORMAT = re.compile(r"^[A-Za-z0-9_-]{20,64}$")
ACCEPT_LIMIT_PER_HOUR = 10


def _money(value) -> str:
    return f"{Decimal(value):,.2f}"


def _accept_over_limit(token: str) -> bool:
    """Counts every accept try for this link; more than 10 in an hour is refused."""
    key = f"events:quote-accept:{connection.schema_name}:{hashlib.sha256(token.encode()).hexdigest()}"
    cache.add(key, 0, 3600)
    try:
        count = cache.incr(key)
    except ValueError:  # the key ran out between add and incr
        cache.add(key, 1, 3600)
        count = 1
    return count > ACCEPT_LIMIT_PER_HOUR


def _quote_for(token: str) -> Quote:
    """The quote with this link in this business. Anything else is a plain 404 (nothing is listed)."""
    if not services.module_on() or not TOKEN_FORMAT.match(token or ""):
        raise Http404("No quote here.")
    quote = Quote.objects.select_related("enquiry").prefetch_related("lines").filter(public_token=token).first()
    if quote is None:
        raise Http404("No quote here.")
    return quote


def _quote_response(request, token: str, quote: Quote, *, notice: str = "", errors: dict | None = None,
                    name: str = "", status: int = 200) -> HttpResponse:
    from apps.setup.services import business_name

    state = quotes.public_state(quote)
    shown = state in ("open", "accepted")
    lines = [{"name": l.name, "description": l.description, "quantity": l.quantity, "unit": l.get_unit_display(),
              "unit_price": _money(l.unit_price), "line_total": _money(l.line_total)} for l in quote.lines.all()]
    discount = None
    if quote.discount_amount:
        label = "Discount"
        if quote.discount_kind == Quote.Discount.PERCENT:
            label += f" ({quote.discount_value:g}%)"
        discount = {"label": label, "reason": quote.discount_reason, "amount": _money(quote.discount_amount)}
    html = render_to_string("events/quote_page.html", {
        "business": business_name(), "state": state, "quote": quote, "shown": shown,
        "lines": lines, "discount": discount, "subtotal": _money(quote.subtotal), "gst": _money(quote.gst),
        "total": _money(quote.total), "notice": notice, "errors": errors or {}, "name": name,
        "action_url": f"/quote/{token}/", "print_script": PRINT_SCRIPT,
    }, request=request)
    response = HttpResponse(html, status=status)
    response["Content-Security-Policy"] = QUOTE_CSP
    # The link is in the address. Other sites get no referrer; our own form still sends one, which HTTPS CSRF checks need.
    response["Referrer-Policy"] = "same-origin"
    response["X-Robots-Tag"] = "noindex, nofollow"
    response["Cache-Control"] = "no-store, private"
    return response


@require_http_methods(["GET", "HEAD", "POST"])
def quote_page(request, token):
    quote = _quote_for(token)
    if request.method != "POST":
        return _quote_response(request, token, quote)

    if _accept_over_limit(token):
        return _quote_response(request, token, quote, errors={"form": "Too many tries. Please wait an hour, or ask us."},
                               name="", status=429)
    name = str(request.POST.get("customer_name", ""))
    try:
        quotes.accept(quote, name, ip=client_ip(request))
    except quotes.AlreadyAccepted as exc:
        quote = _quote_for(token)
        return _quote_response(request, token, quote, notice=exc.messages[0])
    except ValidationError as exc:
        quote = _quote_for(token)
        errors = getattr(exc, "message_dict", {"form": exc.messages})
        errors = {k: " ".join(v) for k, v in errors.items()}
        return _quote_response(request, token, quote, errors=errors, name=name,
                               status=400 if quotes.public_state(quote) == "open" else 200)
    return HttpResponseRedirect(f"/quote/{token}/")
