"""
Everything the public page shows (task 2.9): the published texts plus live
facts from the system (products and prices, opening hours, closed days,
delivery areas, contact details). Only public facts: nothing about orders,
customers, stock numbers or staff.
"""
from __future__ import annotations

import json
from datetime import timedelta

from django.utils import timezone

from . import content

UNIT = {"kg": "per kg", "each": "each", "pack": "per pack"}
DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
SCHEMA_DAYS = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]


def paragraphs(text: str) -> list[str]:
    return [p.strip() for p in (text or "").split("\n\n") if p.strip()]


def products() -> list[dict]:
    """Available products by category, in the category order; out-of-stock products are marked, not hidden."""
    from apps.catalog import stock
    from apps.catalog.models import Product

    groups: dict[str, list] = {}
    rows = (Product.objects.filter(is_archived=False, is_available=True).select_related("category")
            .order_by("category__sort_order", "category__name", "name"))
    for p in rows:
        name = p.category.name if p.category and p.category.is_active else "Other"
        groups.setdefault(name, []).append({
            "name": p.name, "description": p.description, "price": f"{p.price:.2f}", "unit": UNIT.get(p.unit, ""),
            "sold_out": stock.state(p) in ("out", "below_zero"),
        })
    return [{"name": name, "products": items} for name, items in groups.items()]


def _time(value) -> str:
    return value.strftime("%-I:%M %p").replace(":00", "").lower() if value else ""


def hours() -> dict:
    """Pickup and delivery hours per day, and the closed days in the next 30 days."""
    from apps.fulfilment import services as fulfilment
    from apps.fulfilment.models import ClosedDay

    s = fulfilment.current_settings()
    kinds = []
    for kind, label, enabled in (("pickup", "Pickup", s.pickup_enabled), ("delivery", "Delivery", s.delivery_enabled)):
        if not enabled:
            continue
        rows = list(s.hours.filter(kind=kind).order_by("weekday", "opens"))
        days = [{"day": DAY_NAMES[d], "times": ", ".join(f"{_time(r.opens)} – {_time(r.closes)}" for r in rows if r.weekday == d) or "Closed"}
                for d in range(7)]
        kinds.append({"label": label, "days": days, "rows": rows})
    today = timezone.localdate()
    closed = [{"date": c.date, "reason": c.reason}
              for c in ClosedDay.objects.filter(date__gte=today, date__lte=today + timedelta(days=30)).order_by("date")]
    return {"kinds": kinds, "closed": closed}


def delivery() -> list[dict]:
    from apps.fulfilment import services as fulfilment
    from apps.fulfilment.models import DeliveryArea

    if not fulfilment.current_settings().delivery_enabled:
        return []
    return [{"name": a.name, "fee": f"{a.fee:.2f}", "minimum": f"{a.minimum_order:.2f}" if a.minimum_order else "",
             "free_over": f"{a.free_over:.2f}" if a.free_over is not None else ""}
            for a in DeliveryArea.objects.filter(is_active=True).order_by("name")]


def contact() -> dict:
    from apps.setup.models import BusinessProfile

    p = BusinessProfile.objects.filter(pk=1).first()
    if p is None:
        return {}
    address = ", ".join(x for x in (p.address, p.suburb, p.city, p.postcode) if x)
    return {"address": address, "phone": p.phone, "email": p.email,
            "map": f"https://www.google.com/maps/search/?api=1&query={address.replace(' ', '+')}" if address else ""}


def build(texts: dict, *, url: str = "") -> dict:
    """The template context for one version of the texts (the live one, or the draft for the preview)."""
    from apps.setup.services import business_name

    c = contact()
    h = hours() if texts.get("show_hours") else {"kinds": [], "closed": []}
    whatsapp = "".join(ch for ch in texts.get("whatsapp_number", "") if ch.isdigit())
    data = {
        "t": texts,
        "hero": paragraphs(texts.get("hero_text", "")),
        "about": paragraphs(texts.get("about_text", "")),
        "products_intro": paragraphs(texts.get("products_text", "")),
        "contact_intro": paragraphs(texts.get("contact_text", "")),
        "groups": products() if texts.get("show_products") else [],
        "hours": h,
        "areas": delivery() if texts.get("show_delivery") else [],
        "contact": c,
        "whatsapp": f"https://wa.me/{whatsapp}" if texts.get("show_whatsapp") and whatsapp else "",
        "url": url,
        "year": timezone.localdate().year,
        "business": business_name(),
        "enquiry": enquiry_form_on(),
    }
    data["json_ld"] = json_ld(data, texts, url)
    return data


def json_ld(data: dict, texts: dict, url: str) -> str:
    """schema.org LocalBusiness facts for search engines (name, address, phone, opening hours)."""
    c = data["contact"]
    info = {"@context": "https://schema.org", "@type": "LocalBusiness", "name": data["business"],
            "description": texts.get("seo_description", "")}
    if url:
        info["url"] = url
    if c.get("phone"):
        info["telephone"] = c["phone"]
    if c.get("address"):
        info["address"] = {"@type": "PostalAddress", "streetAddress": c["address"], "addressCountry": "NZ"}
    pickup = next((k for k in data["hours"]["kinds"] if k["label"] == "Pickup"), None)
    if pickup:
        info["openingHours"] = [f"{SCHEMA_DAYS[r.weekday]} {r.opens:%H:%M}-{r.closes:%H:%M}" for r in pickup["rows"]]
    # Safe inside <script>: "<" is escaped, so no text can close the tag.
    return json.dumps(info, ensure_ascii=False).replace("<", "\\u003c")


def enquiry_form_on() -> bool:
    """The "Ask for a quote" button links to the enquiry form (task 3.1) when it is open."""
    from apps.events.services import form_available

    return form_available()


def live_page(url: str = "") -> dict:
    return build(content.live_content(), url=url)


# ---------------------------------------------------------------------------
# FarmConnect landing page: businesses with the FarmConnect module get a landing page with a slider,
# live numbers, the walkthrough video and the developer note instead of the shop page.
# ---------------------------------------------------------------------------
# Change this when the CV arrives (one place on purpose).
DEVELOPER = {
    "name": "Anish Shrestha",
    "initials": "AS",
    "title": "Founder, ARICA Solution Ltd, Auckland",
    "summary": "Built Anish1989 Business OS: one system for many small businesses.",
}
STATS_SECONDS = 600  # live numbers are cached for 10 minutes

SLIDES = (
    {"art": "orchard", "heading": "", "text": "", "tone": "green"},  # the first slide uses the owner's main heading and welcome text
    {"art": "car", "heading": "Share the ride to work", "tone": "blue",
     "text": "Students with a checked licence and car offer seats from Auckland and Tauranga. Ask for 1 to 3 seats; the driver accepts."},
    {"art": "students", "heading": "Verified students only", "tone": "sun",
     "text": "Every student checks their email and uploads a student ID. A FarmConnect team member checks it before jobs and rides open up."},
    {"art": "phone", "heading": "Free for students", "tone": "green",
     "text": "No fees for joining, applying or asking for a seat. FarmConnect never handles money; drivers and passengers agree any share."},
)
STEPS = (
    ("Join and check your email", "Sign up with your email and NZ mobile, then click the link we email you."),
    ("Upload your student ID", "Upload a photo of your student ID. The team checks it, usually within a few days."),
    ("Find jobs and set your times", "Set the times you are free each week, search farm jobs around Tauranga and apply in one tap."),
    ("Share rides with checked drivers", "Find a ride with a checked student driver, or become a driver and offer your spare seats."),
)
FEATURES = (
    ("jobs", "Farm jobs", "Picking, packing, pruning and more around Tauranga, Te Puke and Katikati, with dates, places and pay as the farm told us."),
    ("calendar", "Your times and hours", "Weekly availability, exam weeks and holidays, and the hours you worked, kept in one place."),
    ("shield", "Checked drivers", "A full NZ licence, a licence photo and car details checked by the team, with reminders before rego or WoF runs out."),
    ("car", "Shared rides", "Rides with seats left and the share per seat. A ride can never take more people than it has seats."),
    ("chart", "Your dashboard", "See your hours, applications and rides; drivers also see trips, seats filled and shares marked paid."),
    ("lock", "Privacy first", "Student IDs and licence numbers are encrypted. Phone numbers are shared only after a seat is accepted."),
)


VIDEO_STEPS = (
    ("Join", "Sign up with your email and NZ mobile. Your phone and email are never public."),
    ("Get verified", "Upload your student ID. A team member checks it, and you get the Verified badge."),
    ("Set your times", "Add the hours you can work each week, plus exam weeks and holidays."),
    ("Find farm jobs", "Search jobs around Tauranga by region, type of work and dates."),
    ("Apply", "Read the details and apply with a short note. Pay is shown as the farm told us, never as a promise."),
    ("Become a driver", "Full NZ licence, a licence photo and car details. The team checks the driver and every car."),
    ("Find a ride", "Rides to farm work from Auckland and Tauranga, with seats left and the share per seat."),
    ("Ask for seats", "Ask for 1 to 3 seats for you and your friends, with a short note to the driver."),
    ("The driver decides", "The driver accepts or declines each request. A ride can never be overbooked."),
    ("Travel and record", "Once accepted, you both see each other's phone. Mark the share as paid; FarmConnect never handles money."),
    ("The team sees everything", "The team sees all rides, cancels one when needed, and checks students, drivers and cars."),
)


def farmconnect_on() -> bool:
    from apps.rbac.policy import module_enabled

    return module_enabled("farmconnect")


def farmconnect_stats() -> list[dict]:
    """Counts only (no names), cached; a number that is 0 is left out."""
    from datetime import datetime

    from django.core.cache import cache
    from django.db import connection
    from django.db.models import Sum

    key = f"website:fc-stats:{connection.schema_name}"
    rows = cache.get(key)
    if rows is None:
        from apps.farmconnect import jobs
        from apps.farmconnect.models import StudentProfile, Trip

        now = timezone.now()
        today = timezone.localdate()
        start = timezone.make_aware(datetime(today.year, today.month, 1))
        end = timezone.make_aware(datetime(today.year + (today.month == 12), today.month % 12 + 1, 1))
        seats = (Trip.objects.filter(status__in=(Trip.Status.PUBLISHED, Trip.Status.COMPLETED), departs_at__gte=start, departs_at__lt=end)
                 .aggregate(total=Sum("seats_offered"))["total"] or 0)
        rows = [
            {"value": StudentProfile.objects.filter(status=StudentProfile.Status.APPROVED).count(), "label": "verified students"},
            {"value": jobs.open_jobs().count(), "label": "farm jobs open now"},
            {"value": Trip.objects.filter(status=Trip.Status.PUBLISHED, departs_at__gt=now).count(), "label": "upcoming rides"},
            {"value": int(seats), "label": "seats offered this month"},
        ]
        cache.set(key, rows, STATS_SECONDS)
    return [r for r in rows if r["value"]]


def farmconnect_page(data: dict) -> dict:
    """Extra context for the FarmConnect landing page."""
    from apps.health.services import current_tenant

    t = data["t"]
    slides = [dict(s) for s in SLIDES]
    slides[0]["heading"] = t.get("hero_heading") or "Find farm work. Share the ride."
    slides[0]["text"] = " ".join(data["hero"]) or "Farm jobs and shared rides for Nepali students in New Zealand."
    tenant = current_tenant()
    # The owner's own about text is shown under the fixed platform paragraph; the default text is not repeated.
    own_about = [] if t.get("about_text", "") == content.defaults().get("about_text") else data["about"]
    return {**data, "own_about": own_about, "video_steps": VIDEO_STEPS, "slides": slides, "stats": farmconnect_stats(), "steps": STEPS, "features": FEATURES,
            "developer": DEVELOPER, "is_test": bool(getattr(tenant, "is_test", False))}
