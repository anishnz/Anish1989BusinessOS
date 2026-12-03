"""
Install and remove test data (task 1.18, D-126 to D-128).

install() creates the seven test businesses in apps/demo/data.py, each with:
users for every role (roleas<role>@anish1989.com.np, password DEMO_PASSWORD,
two-step verification switched off as test accounts), business details,
pickup and delivery settings, products, customers, orders in every step,
WhatsApp conversations and tickets, stock for the products that are
counted (task 2.2), and made-up WhatsApp messages about the orders (task
2.3; never sent: test businesses never connect WhatsApp), and AI assistant
settings with two made-up AI chats (task 2.4; no AI key is saved). It also adds test accounts for the
platform roles except Super Admin; those keep two-step verification, because
platform accounts can see every business.

remove() deletes only businesses marked as test businesses (and their
schemas), and the platform test accounts.

Only the platform's Super Admin may do either (see views.py). Nothing here
sends email or WhatsApp messages.
"""
from __future__ import annotations

import secrets
import shutil
from pathlib import Path
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.utils import timezone
from django_tenants.utils import get_public_schema_name, schema_context

from apps.audit.services import audit, platform_actor
from apps.tenants.models import Tenant

from . import data

PROGRESS_KEY = "demo:progress"
LOCK_KEY = "demo:lock"
MFA_REASON = "Test account (made-up data, task 1.18)"
MFA_BY = "Install test data"


def password() -> str:
    """
    The shared test password. It must pass the same password rules as real sign-ups (settings.AUTH_PASSWORD_VALIDATORS:
    at least 12 characters, not a common password, not only numbers), because the FarmConnect test students are made
    through the real student sign-up. Checked before anything is made, so an import never stops half-way.
    """
    from django.contrib.auth.password_validation import validate_password

    value = getattr(settings, "DEMO_PASSWORD", "") or ""
    if not value:
        raise ValidationError("Set DEMO_PASSWORD in the server's .env file first (at least 12 characters, not a common password), then restart.")
    try:
        validate_password(value)
    except ValidationError as exc:
        raise ValidationError("DEMO_PASSWORD in the server's .env file does not meet the password rules: "
                              + " ".join(exc.messages) + " Change it, restart, and try again.") from None
    return value


def test_businesses():
    return Tenant.objects.filter(is_test=True).order_by("schema_name")


def progress() -> dict | None:
    return cache.get(PROGRESS_KEY)


def _progress(state: str, message: str, done: int = 0, total: int = 0) -> None:
    cache.set(PROGRESS_KEY, {"state": state, "message": message, "done": done, "total": total, "at": timezone.now().isoformat()}, 3600)


def accounts(schema: str) -> list[dict]:
    """The test logins of one test business, in role order, for the Super Admin's list."""
    from apps.accounts.models import User
    from apps.rbac.defaults import TENANT_ROLES
    from apps.rbac.models import UserRole

    tenant = test_businesses().filter(schema_name=schema).first()
    if tenant is None:
        return []
    order = {data.role_email(slug): n for n, slug in enumerate(TENANT_ROLES)}
    rows = []
    with schema_context(tenant.schema_name):
        roles = {}
        for ur in UserRole.objects.select_related("role"):
            roles.setdefault(ur.user_id, []).append(ur.role.name)
        for user in User.objects.filter(email__endswith="@" + data.EMAIL_DOMAIN):
            rows.append({"tenant": tenant, "user_id": user.pk, "email": user.email, "name": user.get_full_name(),
                         "roles": ", ".join(sorted(roles.get(user.pk, []))), "staff": user.is_staff})
    return sorted(rows, key=lambda r: (order.get(r["email"], 999), r["email"]))


def platform_accounts() -> list[dict]:
    """The platform test accounts (they log in normally, with two-step verification)."""
    from apps.accounts.models import User
    from apps.rbac.models import UserRole

    with schema_context(get_public_schema_name()):
        users = list(User.objects.filter(email__startswith="roleas", email__endswith="@" + data.EMAIL_DOMAIN).order_by("email"))
        roles = {}
        for ur in UserRole.objects.filter(user__in=users).select_related("role"):
            roles.setdefault(ur.user_id, []).append(ur.role.name)
    return [{"email": u.email, "name": u.get_full_name(), "roles": ", ".join(sorted(roles.get(u.pk, [])))} for u in users]


# ---------------------------------------------------------------------------
# Install
# ---------------------------------------------------------------------------
def install(*, actor_email: str = "", only: list[str] | None = None) -> list[str]:
    """Create the test businesses that do not exist yet. Returns one line per business."""
    pw = password()
    specs = [s for s in data.BUSINESSES if not only or s["slug"] in only]
    if not cache.add(LOCK_KEY, 1, 3600):
        raise ValidationError("Test data is being installed or removed right now. Wait until it has finished.")
    report = []
    try:
        for n, spec in enumerate(specs):
            _progress("running", f"Making {spec['name']} ({n + 1} of {len(specs)})", n, len(specs))
            if Tenant.objects.filter(schema_name=spec["slug"]).exists():
                report.append(f"{spec['name']}: already there (not changed)")
                continue
            tenant = _create_business(spec)
            with schema_context(spec["slug"]), platform_actor(actor_email or MFA_BY):
                _fill_business(spec, data.BUSINESSES.index(spec), pw)
            report.append(f"{spec['name']}: made")
        made = _platform_accounts(pw)
        if made:
            report.append(f"Platform test accounts: {made} made")
        if _platform_ai_key():
            report.append("Platform test AI key: made (not a real key) and offered to two test businesses")
        audit("test_data.installed", actor=None, metadata={"by": actor_email, "result": report})
        _progress("done", "Test data is ready.", len(specs), len(specs))
        return report
    except Exception as exc:
        _progress("failed", f"Stopped: {exc}")
        raise
    finally:
        cache.delete(LOCK_KEY)


def _create_business(spec: dict) -> Tenant:
    from apps.licensing.models import Licence
    from apps.licensing.services import clear_cache, set_entitlements
    from apps.licensing.templates_catalogue import OPTIONAL_MODULES
    from apps.tenants.services import create_tenant

    tenant = create_tenant(spec["name"], spec["slug"], spec["industry"])
    Tenant.objects.filter(pk=tenant.pk).update(is_test=True, status=Tenant.Status.ACTIVE)
    tenant.refresh_from_db()
    Licence.objects.filter(tenant=tenant).update(plan_name="Test (made-up data)", trial_ends_at=None, ends_at=None, max_users=60,
                                                 max_websites=3, notes="Made by Install test data. Remove it with Remove test data.")
    set_entitlements(tenant, set(OPTIONAL_MODULES))  # every module, so every page can be tried
    clear_cache(tenant)
    return tenant


def _platform_accounts(pw: str) -> int:
    from apps.accounts.models import User
    from apps.rbac.models import Role, UserRole

    made = 0
    with schema_context(get_public_schema_name()):
        for n, role in enumerate(Role.objects.filter(full_access=False).order_by("slug")):
            email = data.role_email(role.slug)
            if User.objects.filter(email=email).exists():
                continue
            first, last = data.PEOPLE[(n + 20) % len(data.PEOPLE)]
            user = User.objects.create_user(email=email, password=pw, first_name=first, last_name=last, is_staff=True)
            UserRole.objects.create(user=user, role=role)
            made += 1
    return made


def _local(day, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(day, time(hour, minute)).replace(tzinfo=timezone.get_current_timezone())


@transaction.atomic
def _fill_business(spec: dict, index: int, pw: str) -> None:
    users = _users(index, pw)
    owner = users.get("business_owner")
    _profile(spec, owner)
    if spec.get("farmconnect_only"):
        _farmconnect(users, pw)
        _tickets(users)
        return
    _fulfilment()
    products = _products(spec, owner)
    _stock_received(spec, products, owner)
    customers = _customers(index)
    _orders(spec, products, customers, users)
    _stock_counted(spec, products, owner)
    _conversations(customers, users)
    _order_messages()
    _ai_chats(spec, customers)
    _board_today()
    _feedback_and_summary()
    _own_domain(spec)
    _website(spec)
    _enquiries(spec, customers, users)
    _quotes(users)
    _tickets(users)


def _users(index: int, pw: str) -> dict:
    from apps.accounts.models import User
    from apps.rbac.models import Role, UserRole
    from apps.rbac.defaults import TENANT_ROLES

    people = data.PEOPLE[index * 5:] + data.PEOPLE[:index * 5]
    now = timezone.now()
    users = {}
    for n, slug in enumerate(TENANT_ROLES):
        role = Role.objects.filter(slug=slug).first()
        if role is None:
            continue
        first, last = people[n % len(people)]
        back_office = role.full_access or role.permissions.exists()
        user = User.objects.create_user(
            email=data.role_email(slug), password=pw, first_name=first, last_name=last, phone=f"+64220{index}{n:05d}",
            is_staff=back_office, mfa_exempt=True, mfa_exempt_reason=MFA_REASON, mfa_exempt_by=MFA_BY, mfa_exempt_at=now,
        )
        UserRole.objects.create(user=user, role=role)
        users[slug] = user
    return users


def _profile(spec: dict, owner) -> None:
    from apps.setup.models import BusinessProfile, SetupProgress

    label = spec["slug"].replace("_", "-")
    BusinessProfile.objects.update_or_create(pk=1, defaults={
        "trading_name": spec["name"], "phone": "+64 9 000 1010", "email": f"hello@{label}.example.com",
        "address": data.ADDRESS["address"], "suburb": data.ADDRESS["suburb"], "city": data.ADDRESS["city"],
        "postcode": data.ADDRESS["postcode"], "gst_number": "123-456-789", "website": f"https://{label}.example.com",
        "updated_by_email": owner.email if owner else "",
    })
    now = timezone.now()
    SetupProgress.objects.update_or_create(pk=1, defaults={
        "started_at": now, "business_done_at": now, "backups_skipped_at": now, "keys_seen_at": now, "completed_at": now,
        "completed_by_email": owner.email if owner else "",
    })


def _fulfilment() -> None:
    from apps.fulfilment import services as fulfilment
    from apps.fulfilment.models import ClosedDay, DeliveryArea, OpeningHours

    s = fulfilment.current_settings()
    s.pickup_capacity, s.delivery_enabled, s.delivery_capacity, s.lead_minutes, s.days_ahead = 4, True, 3, 60, 7
    s.save()
    for weekday in range(6):
        OpeningHours.objects.create(settings=s, kind="pickup", weekday=weekday, opens=time(9), closes=time(12))
        OpeningHours.objects.create(settings=s, kind="pickup", weekday=weekday, opens=time(13), closes=time(17, 30))
        OpeningHours.objects.create(settings=s, kind="delivery", weekday=weekday, opens=time(16), closes=time(19))
    OpeningHours.objects.create(settings=s, kind="pickup", weekday=6, opens=time(10), closes=time(14))
    DeliveryArea.objects.create(name="Auckland City", postcodes="1010, 1011, 1021, 1023, 1024",
                                suburbs="Auckland City, Auckland CBD, Grafton, Newton, Mount Eden, Kingsland",
                                fee=Decimal("6.00"), minimum_order=Decimal("30"), free_over=Decimal("120"), sort_order=1)
    DeliveryArea.objects.create(name="Mount Roskill and Three Kings", postcodes="1041, 1042", suburbs="Mount Roskill, Three Kings, Hillsborough",
                                fee=Decimal("9.00"), minimum_order=Decimal("40"), sort_order=2)
    DeliveryArea.objects.create(name="North Shore (paused)", postcodes="0620, 0622", suburbs="Takapuna, Milford",
                                fee=Decimal("14.00"), minimum_order=Decimal("60"), is_active=False, sort_order=3)
    year = timezone.localdate().year
    for day, reason in ((datetime(year, 12, 25).date(), "Christmas Day"), (datetime(year, 12, 26).date(), "Boxing Day"),
                        (datetime(year + 1, 1, 1).date(), "New Year's Day")):
        ClosedDay.objects.get_or_create(date=day, defaults={"reason": reason})


def _products(spec: dict, owner) -> list:
    from apps.catalog.models import Category, Product

    categories = [Category.objects.create(name=name, sort_order=n * 10) for n, name in enumerate(spec["categories"])]
    products = []
    for n, (name, cat, unit, price, cost, minimum, step, terms, description) in enumerate(spec["products"]):
        products.append(Product.objects.create(
            sku=f"{spec['slug'][5:8].upper()}-{n + 1:03d}", name=name, category=categories[cat], unit=unit, price=price, cost_price=cost,
            min_quantity=minimum, quantity_step=step, search_terms=terms, description=description or f"{name}. Made-up test product.",
            gst_applies=True, is_available=n != len(spec["products"]) - 1 or len(spec["products"]) < 5, created_by=owner,
        ))
    return products


def _stock_received(spec: dict, products: list, owner) -> None:
    """Count stock for the products in spec["stock"] and record a delivery, before the orders take some (task 2.2)."""
    from apps.catalog import stock
    from apps.catalog.models import Product

    for n, (received, warn_at) in spec.get("stock", {}).items():
        product = products[n]
        Product.objects.filter(pk=product.pk).update(track_stock=True, low_stock_level=warn_at)
        stock.adjust(product, reason="received", quantity=received, note="Delivery from the supplier (made-up)", actor=owner)


def _stock_counted(spec: dict, products: list, owner) -> None:
    """After the orders: a stock count, some waste, one product low and one out of stock."""
    from apps.catalog import stock

    counted = list(spec.get("stock", {}))
    if not counted:
        return
    first = products[counted[0]]
    stock.adjust(first, reason="waste", quantity=first.min_quantity, note="Out of date (made-up)", actor=owner)
    if "stock_low" in spec:
        stock.adjust(products[spec["stock_low"]], reason="counted", quantity=spec["stock"][spec["stock_low"]][1],
                     note="Weekly stock count", actor=owner)
    if "stock_out" in spec:
        stock.adjust(products[spec["stock_out"]], reason="counted", quantity=0, note="Sold out", actor=owner)


def _customers(index: int) -> list:
    from apps.customers.models import ConsentRecord, Customer

    found = []
    now = timezone.now()
    for n, (first, last) in enumerate(data.CUSTOMERS):
        consent = n % 3 != 2
        customer = Customer.objects.create(
            name=f"{first} {last}", phone=f"+64210{index}{n:05d}", email=f"{first.split()[0].lower()}.{last.split()[-1].lower()}@example.com",
            address=f"Unit {n + 1}, {data.FULL_ADDRESS}", notes=data.CUSTOMER_NOTES[n % len(data.CUSTOMER_NOTES)],
            tags=data.CUSTOMER_TAGS[n % len(data.CUSTOMER_TAGS)], preferred_language="Nepali" if n % 2 == 0 else "English",
            source=[Customer.Source.WHATSAPP, Customer.Source.WALK_IN, Customer.Source.MANUAL, Customer.Source.WEBSITE][n % 4],
            marketing_consent=consent, marketing_consent_at=now if consent else None,
        )
        ConsentRecord.objects.create(customer=customer, channel="all", given=consent,
                                     source=ConsentRecord.Source.WHATSAPP if consent else ConsentRecord.Source.STAFF,
                                     note="Said yes on WhatsApp" if consent else "Did not want offers")
        found.append(customer)
    return found


def _orders(spec: dict, products: list, customers: list, users: dict) -> None:
    """Orders in every step: completed in the last days (for the dashboard), open today and tomorrow, cancelled."""
    from apps.orders import services as orders
    from apps.orders.models import Order, OrderEvent

    S = Order.Status
    staff = users.get("shop_staff") or users.get("business_owner")
    today = timezone.localdate()
    tomorrow = today + timedelta(days=1)
    by_kg = [p for p in products if p.unit == "kg" and p.is_available]
    others = [p for p in products if p.unit != "kg" and p.is_available]

    def lines(n: int):
        chosen = (by_kg[n % len(by_kg):] + by_kg)[:1] if by_kg else []
        chosen += (others[n % len(others):] + others)[:2 if by_kg else 3] if others else []
        return [orders.LineInput(p.pk, p.min_quantity * (1 + (n % 3)) if p.unit == "kg" else p.min_quantity + (n % 2) * p.quantity_step,
                                 "Cut small please" if p.unit == "kg" and n % 2 else "") for p in chosen]

    def delivery_details(n: int) -> dict:
        return {"fulfilment": "delivery", "delivery_address": f"Unit {n + 1}, 2 White Street", "delivery_suburb": "Auckland City",
                "delivery_postcode": "1010"}

    def weigh_and_ready(order):
        if by_kg:
            weights = {line.pk: line.quantity + Decimal("0.040") for line in order.lines.all() if line.unit == "kg"}
            if weights:
                order = orders.set_weights(order, weights, actor=staff)
        if order.total != order.estimated_total:
            order = orders.change_status(order, S.FINAL_SENT, actor=staff, note="Real weight 40 g more")
            order = orders.change_status(order, S.FINAL_ACCEPTED, actor=staff, note="Customer pressed Yes on WhatsApp (made-up)")
        return orders.change_status(order, S.READY, actor=staff)

    # Completed orders over the last 6 days (sales chart and top products on the dashboard)
    for n in range(12):
        delivery = n % 3 == 0
        day = today - timedelta(days=n % 6)
        details = delivery_details(n) if delivery else {"fulfilment": "pickup"}
        order = orders.create_order(lines=lines(n), customer=customers[n % len(customers)], channel=["whatsapp", "counter", "phone"][n % 3],
                                    notes="Made-up test order", actor=staff, due_at=_local(tomorrow, 16 if delivery else 10), **details)
        order = orders.change_status(order, S.CONFIRMED, actor=staff)
        order = orders.change_status(order, S.PREPARING, actor=staff)
        order = weigh_and_ready(order)
        if delivery:
            order = orders.change_status(order, S.OUT_FOR_DELIVERY, actor=staff)
        order = orders.set_paid(order, True, method=["cash", "card", "bank_transfer"][n % 3], actor=staff)
        order = orders.change_status(order, S.COMPLETED, actor=staff)
        when = _local(day, 10 + n % 7, 15)
        Order.objects.filter(pk=order.pk).update(created_at=when - timedelta(hours=3), confirmed_at=when - timedelta(hours=2),
                                                 completed_at=when, paid_at=when, due_at=when, due_until=None)
        OrderEvent.objects.filter(order=order).update(at=when - timedelta(hours=1))

    # Open orders for today and tomorrow, one in each step
    plan = [
        ("draft", {"fulfilment": "pickup", "due_at": _local(tomorrow, 11)}),
        ("awaiting_confirmation", {"fulfilment": "pickup", "due_at": _local(tomorrow, 9, 30)}),
        ("confirmed", delivery_details(20) | {"due_at": _local(tomorrow, 17)}),
        ("confirmed", {"fulfilment": "pickup", "due_at": _local(tomorrow, 10)}),
        ("preparing", {"fulfilment": "pickup", "due_at": _local(tomorrow, 13)}),
        ("ready", {"fulfilment": "pickup", "due_at": _local(tomorrow, 14)}),
        ("out_for_delivery", delivery_details(21) | {"due_at": _local(tomorrow, 16)}),
        ("cancelled_by_customer", {"fulfilment": "pickup", "due_at": _local(tomorrow, 15)}),
        ("expired", {"fulfilment": "pickup", "due_at": _local(tomorrow, 15, 30)}),
    ]
    for n, (target, details) in enumerate(plan):
        order = orders.create_order(lines=lines(n + 3), customer=customers[(n + 5) % len(customers)], channel=["whatsapp", "phone"][n % 2],
                                    notes=["", "Please add extra achar", "Call when ready"][n % 3], actor=staff, **details)
        if target == "draft":
            continue
        if target in ("awaiting_confirmation", "expired"):
            order = orders.change_status(order, S.AWAITING, actor=staff)
            if target == "expired":
                order = orders.change_status(order, S.EXPIRED, actor=None, note="Not confirmed within 60 minutes")
            continue
        if target == "cancelled_by_customer":
            orders.change_status(order, S.CONFIRMED, actor=staff)
            orders.change_status(order, S.CANCELLED_CUSTOMER, actor=staff, note="Customer is travelling to Nepal")
            continue
        order = orders.change_status(order, S.CONFIRMED, actor=staff)
        if target == "confirmed":
            continue
        order = orders.change_status(order, S.PREPARING, actor=staff)
        if target == "preparing":
            continue
        order = weigh_and_ready(order)
        if target == "out_for_delivery":
            orders.change_status(order, S.OUT_FOR_DELIVERY, actor=staff)


def _board_today() -> None:
    """Task 2.6: move some open orders to today, so the order board has work on it. One order is late (not picked up)."""
    from apps.orders.models import Order

    S = Order.Status
    now = timezone.now().replace(second=0, microsecond=0)
    now -= timedelta(minutes=now.minute % 5)
    moves = [
        (Order.objects.filter(status=S.READY).first(), -45),            # late: due 45 minutes ago, not picked up yet
        (Order.objects.filter(status=S.OUT_FOR_DELIVERY).first(), -15),
        (Order.objects.filter(status=S.PREPARING).first(), 40),
        (Order.objects.filter(status=S.CONFIRMED, fulfilment="pickup").first(), 90),
    ]  # the confirmed delivery order stays tomorrow ("Show tomorrow" on the board)
    for order, minutes in moves:
        if order is not None:
            Order.objects.filter(pk=order.pk).update(due_at=now + timedelta(minutes=minutes), due_until=None)


def _feedback_and_summary() -> None:
    """
    Task 2.7: made-up star feedback for some completed orders (one low, with a
    comment) and a made-up daily summary for yesterday. Test businesses never
    connect WhatsApp, and the summary email is switched off, because the test
    accounts' addresses and the made-up numbers could reach real people.
    """
    from apps.orders.models import Order, OrderFeedback
    from apps.reports import summary
    from apps.reports.models import DailySummary

    F = OrderFeedback.Status
    plan = [(5, ""), (4, ""), (5, ""), (2, "The meat was cut too big (made-up test comment)"), (5, ""), (None, "")]
    done = list(Order.objects.filter(status=Order.Status.COMPLETED).select_related("customer").order_by("completed_at")[:len(plan)])
    for order, (stars, comment) in zip(done, plan):
        when = order.completed_at + timedelta(hours=1)
        if stars is None:
            OrderFeedback.objects.create(order=order, customer=order.customer, status=F.SKIPPED, note="WhatsApp is not connected.")
            continue
        OrderFeedback.objects.create(order=order, customer=order.customer, status=F.ANSWERED, stars=stars, comment=comment,
                                     via="message", asked_at=when, answered_at=when + timedelta(minutes=7))
    s = summary.current_settings()
    s.by_email, s.whatsapp_numbers = False, ""
    s.save()
    yesterday = timezone.localdate() - timedelta(days=1)
    f = summary.figures(yesterday)
    from apps.setup.services import business_name

    DailySummary.objects.create(day=yesterday, status=DailySummary.Status.SENT, text=summary.text(f, business_name()),
                                whatsapp_result="Made-up test summary, never sent.", email_result="Switched off.")


def _own_domain(spec: dict) -> None:
    """
    Task 2.8: a made-up own domain that waits for DNS. It ends in .example, a
    name that can never exist on the internet, so it never goes live.
    """
    import secrets

    from django.db import connection
    from django_tenants.utils import get_public_schema_name, schema_context

    from apps.tenants.models import CustomDomain, Tenant

    schema = connection.schema_name
    with schema_context(get_public_schema_name()):
        tenant = Tenant.objects.get(schema_name=schema)
        CustomDomain.objects.get_or_create(
            name=f"{schema.replace('_', '-')}.example", defaults={
                "tenant": tenant, "token": secrets.token_hex(16), "added_by": "made-up test data",
                "last_result": "Made-up test domain (.example names never exist), so it always waits for DNS."})


def _website(spec: dict) -> None:
    """Task 2.9: a published website (made-up texts), and a draft with one change that is not published yet."""
    from apps.website import content

    kind = spec["type"].lower()
    texts = {
        **content.draft_content(),
        "hero_heading": f"{spec['name']}: Nepali {kind} in Auckland",
        "hero_text": "Send us your order on WhatsApp in English or Nepali. We confirm it, prepare it, and tell you when it is ready.",
        "about_text": (f"{spec['name']} is a made-up test business for trying the system.\n\n"
                       "This text is test data: change it on the Website page in the staff app."),
    }
    content.save_draft(texts)
    content.publish(note="Made-up test website")
    content.save_draft({**texts, "tagline": "Draft change, not published yet (made-up test data)"})


def _enquiries(spec: dict, customers: list, users: dict) -> None:
    """
    Task 3.1: event enquiries in every status, from the website form, WhatsApp
    and staff. No email goes to staff (notify=False): the people are made up.
    """
    from apps.events import services as events
    from apps.events.models import Enquiry
    from apps.inbox.models import Conversation

    staff = users.get("operations_manager") or users.get("business_owner")
    today = timezone.localdate()
    kind = "catering" if spec["industry"] == "catering" else "the event"
    rows = [
        # (customer, source, status, details, lost reason)
        (0, "website", "new", {"event_type": "wedding", "event_date": today + timedelta(days=75), "start_time": "17:00", "guests": 180,
                               "venue": "Mt Roskill War Memorial Hall", "menu": "Dal bhat buffet, sekuwa, kheer",
                               "dietary_needs": "40 vegetarian, no beef", "budget": "9000",
                               "message": f"Made-up test enquiry: we would like a quote for {kind}."}, ""),
        (1, "whatsapp", "new", {"event_type": "religious", "event_date": today + timedelta(days=20), "guests": 60,
                                "message": "Made-up test enquiry from WhatsApp: a puja at home, still choosing the food."}, ""),
        (2, "staff", "contacted", {"event_type": "birthday", "event_date": today + timedelta(days=30), "start_time": "12:00", "guests": 45,
                                   "venue": "At home in Papatoetoe", "menu": "Momo platters and jeri", "budget": "1500"}, ""),
        (3, "website", "quoted", {"event_type": "cultural", "event_date": today + timedelta(days=40), "start_time": "18:00", "guests": 250,
                                  "venue": "Dashain party, community hall", "menu": "Newari khaja set", "dietary_needs": "Halal goat only"}, ""),
        (4, "staff", "won", {"event_type": "corporate", "event_date": today + timedelta(days=14), "start_time": "12:30", "guests": 35,
                             "venue": "Office in Penrose", "menu": "Lunch buffet"}, ""),
        (5, "website", "lost", {"event_type": "party", "event_date": today + timedelta(days=10), "guests": 25, "budget": "400"},
         "Made-up reason: the budget was too small for 25 guests"),
    ]
    for n, source, status, details, reason in rows:
        customer = customers[n % len(customers)]
        conversation = Conversation.objects.filter(customer=customer).first() if source == "whatsapp" else None
        enquiry = events.create({k: str(v) for k, v in details.items()}, source=source, customer=customer, conversation=conversation,
                                actor=staff if source == "staff" else None, notify=False)
        if status != "new":
            events.set_status(enquiry, "contacted", actor=staff)
            events.add_note(enquiry, "Made-up note: rang the customer and talked about the menu.", actor=staff)
        if status in ("quoted", "won", "lost"):
            events.set_status(enquiry, status, reason=reason, actor=staff)
        received = timezone.now() - timedelta(days=6 - n, hours=n)
        Enquiry.objects.filter(pk=enquiry.pk).update(created_at=received)
        enquiry.activities.filter(kind="created").update(created_at=received)


def _quotes(users: dict) -> None:
    """
    Task 3.2: three made-up packages; the Quoted enquiry has a sent quote and a
    draft version 2, the Won enquiry a sent quote with a discount.
    """
    from apps.events import quotes
    from apps.events.models import Enquiry

    staff = users.get("operations_manager") or users.get("business_owner")
    silver = quotes.create_package({"name": "Silver menu (test)", "price_per_guest": "32", "min_guests": 20,
                                    "description": "Made-up test package.", "items": "Veg pulao\nDal\nChicken curry\nSalad"}, actor=staff)
    gold = quotes.create_package({"name": "Gold menu (test)", "price_per_guest": "45", "min_guests": 30,
                                  "description": "Made-up test package.", "items": "Momo\nGoat curry\nPaneer\nRice and dal\nKheer"}, actor=staff)
    quotes.create_package({"name": "Platinum menu (test)", "price_per_guest": "60", "min_guests": 50,
                           "description": "Made-up test package.", "items": "Welcome drinks\nSekuwa\nGoat curry\nFish\nDesserts"}, actor=staff)
    extras = [{"kind": "extra", "name": "Waiting staff", "unit": "hour", "quantity": "12", "unit_price": "38.50"},
              {"kind": "extra", "name": "Delivery and set-up", "unit": "each", "quantity": "1", "unit_price": "120"}]
    for status, package, discount in (("quoted", gold, None), ("won", silver, ("percent", "5", "Made-up repeat customer discount"))):
        enquiry = Enquiry.objects.filter(status=status).order_by("id").first()
        if enquiry is None:
            continue
        quote = quotes.create(enquiry, actor=staff)
        data = {"revision": quote.revision, "guests": enquiry.guests, "valid_until": quote.valid_until.isoformat(),
                "notes": "Made-up test quote.", "terms": quote.terms,
                "lines": [{"kind": "package", "package": package.pk, "quantity": max(enquiry.guests or 0, package.min_guests)}, *extras]}
        if discount:
            data.update(discount_kind=discount[0], discount_value=discount[1], discount_reason=discount[2])
        quote = quotes.save_draft(quote, data, actor=staff)
        quotes.mark_sent(quote, actor=staff)
        if status == "quoted":
            quotes.new_version(quote, actor=staff)


def _test_png() -> bytes:
    """A plain grey 120x80 picture, made here: never a real ID card."""
    import struct
    import zlib

    width, height = 120, 80
    raw = b"".join(b"\x00" + b"\xc8\xc8\xc8" * width for _ in range(height))

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def _student(n: int):
    """A FarmConnect test student by number n (email student{n+1}@...): stable whatever order they verified in."""
    from apps.farmconnect.models import StudentProfile

    return StudentProfile.objects.select_related("user").get(user__email=data.student_email(n))


def _farmconnect(users: dict, pw: str) -> None:
    """
    Task F.1: made-up colleges and nine made-up students, one in each step of
    the verification queue. Their "student IDs" are plain grey pictures. No
    email is sent (the emails are only queued after the test data is made and
    the addresses are example.com).
    """
    from apps.farmconnect import services as fc
    from apps.farmconnect.models import College, Region, Route

    for name, city in data.COLLEGES:
        College.objects.create(name=name, city=city)
    for n, name in enumerate(data.REGIONS, start=1):
        Region.objects.create(name=name, sort_order=n)
    for n, name in enumerate(data.TRIP_REGIONS, start=len(data.REGIONS) + 1):
        Region.objects.create(name=name, sort_order=n, work_region=False)
    for n, (origin, destination) in enumerate(data.ROUTES, start=1):
        Route.objects.create(origin=Region.objects.get(name=origin), destination=Region.objects.get(name=destination), sort_order=n)
    college = College.objects.order_by("id").first()
    checker = users.get("verification_officer") or users.get("business_owner")
    today = timezone.localdate()
    picture = _test_png()
    with fc.no_emails():
        _students(college, checker, today, picture, pw)
        _farms_and_jobs(users, today)
        _drivers(checker, today, picture)
        _trips(today)
        _history(today)


def _farms_and_jobs(users: dict, today) -> None:
    """Task F.3: made-up farms and jobs, and applications in several steps (no emails: inside no_emails())."""
    from apps.farmconnect import jobs as jb
    from apps.farmconnect.models import Region, WorkHoursRecord

    staff = users.get("business_owner")
    farms = []
    for name, category, region, status, about in data.FARMS:
        farms.append(jb.create_farm({"name": name, "category": category, "region": Region.objects.get(name=region).pk, "status": status,
                                     "about": about, "contact_person": "Made-up contact",
                                     "contact_email": "farm@farmconnect-test.example.com",
                                     "transport_notes": "Made-up: about 3 hours by car from Auckland."}, actor=staff))
    jobs = []
    for farm, title, work_type, start, days, verified_only, status, pay in data.JOBS:
        job = jb.create_job({"farm": str(farms[farm].pk), "title": title, "description": "Made-up job for testing FarmConnect.",
                             "work_type": work_type, "workers_required": 4, "pay_text": pay, "verified_only": verified_only,
                             "start_date": (today + timedelta(days=start)).isoformat(),
                             "end_date": (today + timedelta(days=start + days)).isoformat(),
                             "working_days": "Monday to Friday", "working_hours": "7:30 am to 4 pm"}, actor=staff)
        if status in ("published", "closed"):
            from apps.farmconnect.models import Job

            if job.end_date < today:  # an old job: publish it as if on its first day, then close it
                Job.objects.filter(pk=job.pk).update(status=Job.Status.PUBLISHED, published_at=timezone.now() - timedelta(days=-start))
            else:
                job = jb.publish_job(job, actor=staff)
        if status == "closed":
            job = jb.close_job(job, actor=staff)
        jobs.append(job)
    for student, job, moves in data.APPLICATIONS:
        profile = _student(student)
        application = jb.apply(profile, jobs[job], "Made-up note: I am free on weekdays.", actor=profile.user)
        for move in moves:
            if move == "withdrawn":
                application = jb.withdraw(application, actor=profile.user)
            else:
                application, _ = jb.set_status(application, move, actor=staff)
    # one hours entry of the first student is for the job they were accepted for
    record = WorkHoursRecord.objects.filter(student=_student(0), flagged=False).order_by("-date").first()
    if record is not None:
        WorkHoursRecord.objects.filter(pk=record.pk).update(job=jobs[0])


def _drivers(checker, today, picture: bytes) -> None:
    """Task F.4: an approved driver with a checked car, and a driver whose licence and car wait for a check (no emails)."""
    from django.core.files.uploadedfile import SimpleUploadedFile

    from apps.farmconnect import drivers as dv
    from apps.farmconnect import services as fc
    from apps.farmconnect.models import StudentDocument

    for student, number, approved, (make, model, year, colour, plate, seats, wof_days) in data.DRIVERS:
        profile = _student(student)
        dv.apply(profile, {"full_licence_confirmed": True, "licence_number": number}, actor=profile.user)
        dv.upload_licence(profile, SimpleUploadedFile("test-licence.png", picture, content_type="image/png"), actor=profile.user)
        vehicle = dv.add_vehicle(profile, {"make": make, "model": model, "year": year, "colour": colour, "registration": plate,
                                           "passenger_seats": seats, "rego_expires": today + timedelta(days=300),
                                           "wof_expires": today + timedelta(days=wof_days), "insured": True}, actor=profile.user)
        if approved:
            document = StudentDocument.objects.get(student=profile, kind=StudentDocument.Kind.DRIVER_LICENCE)
            fc.decide(document, True, expires_on=today + timedelta(days=730), actor=checker)
            dv.decide_vehicle(vehicle, True, actor=checker)


def _trips(today) -> None:
    """
    Task F.5: a full picture of rides (no emails): a full ride, a free ride with waiting requests, a late cancel,
    a ride the driver cancelled, and a completed ride with a paid, an unpaid and a did-not-come passenger.
    """
    from datetime import datetime, time

    from apps.farmconnect import trips as tp
    from apps.farmconnect.models import Booking, Job, Region, Trip, Vehicle

    jobs = list(Job.objects.order_by("created_at", "pk"))
    now = timezone.now()
    for driver_n, origin, destination, days, hour, seats, share, job, bookings, end in data.TRIPS:
        driver = _student(driver_n)
        vehicle = Vehicle.objects.filter(driver__student=driver, status=Vehicle.Status.APPROVED).first()
        if days == "soon":  # leaves in 8 hours, so a cancel now is "late"
            leaves = (now + timedelta(hours=8)).replace(minute=0, second=0, microsecond=0)
        else:  # a past ride is offered for tomorrow first (rides cannot be offered in the past), then moved back
            leaves = timezone.make_aware(datetime.combine(today + timedelta(days=1 if days < 0 else days), time(hour)))
        trip = tp.publish_trip(driver, {
            "origin": Region.objects.get(name=origin).pk, "destination": Region.objects.get(name=destination).pk,
            "pickup": "Made-up pickup: outside the library", "dropoff": "Made-up drop-off: the farm gate", "departs_at": leaves.isoformat(),
            "vehicle": str(vehicle.pk), "seats_offered": seats, "share_per_seat": share,
            "job": str(jobs[job].pk) if job is not None else None, "notes": "Made-up ride for testing FarmConnect."}, actor=driver.user)
        made = []
        for passenger_n, count, what in bookings:
            passenger = _student(passenger_n)
            booking = tp.request_seats(passenger, trip, {"seats": count, "note": "Made-up note: I will bring lunch."}, actor=passenger.user)
            if what != "pending":
                booking = tp.decide_booking(booking, True, actor=driver.user)
            if what == "late_cancel":
                booking = tp.cancel_booking(booking, "Made-up reason: I am sick today.", by=Booking.By.PASSENGER, actor=passenger.user)
            if what == "paid_bank":
                booking = tp.mark_payment(booking, Booking.Payment.PAID, Booking.Method.BANK_TRANSFER, actor=passenger.user)
            made.append((booking, what))
        if end == "cancelled":
            tp.cancel_trip(trip, data.TRIP_CANCEL_REASON, by=Booking.By.DRIVER, actor=driver.user)
        if end == "completed":
            Trip.objects.filter(pk=trip.pk).update(departs_at=timezone.make_aware(datetime.combine(today + timedelta(days=days), time(hour))))
            tp.complete_trip(Trip.objects.get(pk=trip.pk), actor=driver.user)
            for booking, what in made:
                if what == "no_show":
                    tp.set_attendance(booking, Booking.Status.NO_SHOW, actor=driver.user)


def _history(today) -> None:
    """
    Task F.8a: spread the made-up history over past weeks so the dashboards have something to show: students joined
    over the last 10 weeks (verified 2 days later), applications over the last 8 weeks, older hours for the first two
    students, and completed rides on past Saturdays. Rows are written directly (they are in the past, which the
    normal rules do not allow) and nothing is emailed.
    """
    from datetime import datetime, time
    from decimal import Decimal

    from apps.farmconnect.availability import week_start
    from apps.farmconnect.models import Booking, JobApplication, Region, StudentProfile, Trip, Vehicle, WorkHoursRecord

    now = timezone.now()
    last = len(data.STUDENTS) + len(data.MORE_STUDENTS) - 1
    for n in range(last + 1):
        profile = _student(n)
        joined = now - timedelta(weeks=10 - round(n * 10 / last), days=3)
        changes = {"created_at": joined}
        if profile.email_verified_at:
            changes["email_verified_at"] = joined + timedelta(hours=1)
        if profile.verified_at:
            changes["verified_at"] = joined + timedelta(days=2)
        StudentProfile.objects.filter(pk=profile.pk).update(**changes)
    applications = list(JobApplication.objects.order_by("applied_at", "pk"))
    for i, application in enumerate(applications):
        JobApplication.objects.filter(pk=application.pk).update(applied_at=now - timedelta(weeks=len(applications) - 1 - i, hours=2))
    monday = week_start(today)
    for n in (0, 1):
        profile = _student(n)
        for weeks_ago in (4, 5, 6):
            for weekday, scheduled, actual in data.HISTORY_HOURS:
                WorkHoursRecord.objects.create(student=profile, date=monday - timedelta(weeks=weeks_ago) + timedelta(days=weekday),
                                               scheduled_hours=Decimal(scheduled), actual_hours=Decimal(actual),
                                               note="Made-up hours for the dashboard.")
    for driver_n, origin, destination, weeks_ago, seats, share, bookings in data.HISTORY_TRIPS:
        driver = _student(driver_n).driver
        vehicle = Vehicle.objects.filter(driver=driver, status=Vehicle.Status.APPROVED).first()
        leaves = timezone.make_aware(datetime.combine(monday - timedelta(weeks=weeks_ago) + timedelta(days=5), time(6)))
        price = Decimal(share) if share else None
        trip = Trip.objects.create(
            driver=driver, vehicle=vehicle, origin=Region.objects.get(name=origin), destination=Region.objects.get(name=destination),
            pickup="Made-up pickup: outside the library", dropoff="Made-up drop-off: the farm gate", departs_at=leaves,
            seats_offered=seats, share_per_seat=price, notes="Made-up past ride for the dashboard.", status=Trip.Status.COMPLETED,
            published_at=leaves - timedelta(days=4), completed_at=leaves + timedelta(hours=10))
        for i, (passenger_n, count, status, paid) in enumerate(bookings):
            payment = Booking.Payment.NOT_NEEDED if price is None else Booking.Payment(paid)
            Booking.objects.create(
                trip=trip, passenger=_student(passenger_n), seats=count, status=status, share_per_seat=price,
                total=price * count if price is not None else None, payment_status=payment,
                payment_method=(Booking.Method.CASH if i % 2 else Booking.Method.BANK_TRANSFER) if payment == Booking.Payment.PAID else "",
                payment_marked_at=leaves + timedelta(hours=10) if payment == Booking.Payment.PAID else None,
                decided_at=leaves - timedelta(days=2), completed_at=leaves + timedelta(hours=10))


def _students(college, checker, today, picture: bytes, pw: str) -> None:
    from django.core.files.uploadedfile import SimpleUploadedFile

    from apps.farmconnect import services as fc
    from apps.farmconnect.models import StudentDocument, StudentProfile

    for n, (first, last, status) in enumerate(data.STUDENTS):
        profile = fc.register({
            "email": data.student_email(n), "password": pw, "first_name": first, "last_name": last + " (test)",
            "nz_mobile": f"+6422055{n:04d}", "college": college.pk, "course": "Made-up course",
            "declared_nepali_student": True, "accept_terms": True,
        })
        if status == "pending_email":
            continue
        profile = fc.verify_email(fc.verify_token(profile))
        if status == "pending_documents":
            continue
        document = fc.upload_document(profile, SimpleUploadedFile("test-student-id.png", picture, content_type="image/png"))
        if status in ("approved", "expired", "suspended"):
            fc.decide(document, True, expires_on=today + timedelta(days=200 + n), actor=checker)
        if status == "rejected_doc":
            fc.decide(document, False, reason="Made-up reason: the photo is blurry", actor=checker)
        if status == "expired":
            StudentDocument.objects.filter(pk=document.pk).update(expires_on=today - timedelta(days=1))
            fc.check_expiry()
        if status == "suspended":
            fc.set_account(StudentProfile.objects.get(pk=profile.pk), "suspend", reason="Made-up reason: test of a suspended account", actor=checker)
        if n in data.STUDENT_WEEKS:
            _student_week(StudentProfile.objects.get(pk=profile.pk), n, checker, today)
    _more_students(checker, today, picture, pw)


def _more_students(checker, today, picture: bytes, pw: str) -> None:
    """Task F.5: six more verified students (student10..student15) at the three colleges, with weekly availability only."""
    from django.core.files.uploadedfile import SimpleUploadedFile

    from apps.farmconnect import availability as av
    from apps.farmconnect import services as fc
    from apps.farmconnect.models import College, Region, StudentProfile

    colleges = list(College.objects.order_by("id"))
    regions = list(Region.objects.filter(work_region=True).order_by("sort_order"))
    for n, (first, last, college, slots, desired, region) in enumerate(data.MORE_STUDENTS, start=len(data.STUDENTS)):
        profile = fc.register({
            "email": data.student_email(n), "password": pw, "first_name": first, "last_name": last + " (test)",
            "nz_mobile": f"+6422055{n:04d}", "college": colleges[college].pk, "course": "Made-up course",
            "declared_nepali_student": True, "accept_terms": True,
        })
        profile = fc.verify_email(fc.verify_token(profile))
        document = fc.upload_document(profile, SimpleUploadedFile("test-student-id.png", picture, content_type="image/png"))
        fc.decide(document, True, expires_on=today + timedelta(days=200 + n), actor=checker)
        profile = StudentProfile.objects.get(pk=profile.pk)
        av.update_preferences(profile, {"preferred_region": regions[region].pk, "desired_weekly_hours": desired,
                                        "available_from": today.isoformat()})
        for weekday, start, end in slots:
            av.add_slot(profile, {"weekday": weekday, "start_time": start, "end_time": end})


def _student_week(profile, n: int, checker, today) -> None:
    """Task F.2: weekly slots, one exam week, and three weeks of hours (one entry flagged by the student)."""
    from datetime import time

    from apps.farmconnect import availability as av
    from apps.farmconnect.models import Region

    slots, desired = data.STUDENT_WEEKS[n]
    av.update_preferences(profile, {"preferred_region": Region.objects.order_by("sort_order")[n % 2].pk, "desired_weekly_hours": desired,
                                    "available_from": today.isoformat()})
    for weekday, start, end in slots:
        av.add_slot(profile, {"weekday": weekday, "start_time": start, "end_time": end})
    exam = today + timedelta(days=21 + 7 * n)
    av.add_exception(profile, {"start_date": exam.isoformat(), "end_date": (exam + timedelta(days=4)).isoformat(), "kind": "unavailable",
                               "reason": "exam", "note": "Made-up exam week"})
    monday = av.week_start(today)
    records = []
    for week in (3, 2, 1):
        for weekday, start, end in slots:
            day = monday - timedelta(weeks=week) + timedelta(days=weekday)
            planned = av.slot_hours(time.fromisoformat(start), time.fromisoformat(end))
            actual = planned - (1 if (week + weekday) % 3 == 0 else 0)
            records.append(av.add_hours(profile, {"date": day.isoformat(), "scheduled_hours": str(planned), "actual_hours": str(actual)},
                                        actor=checker))
    av.flag_hours(records[-1], "Made-up flag: I worked one hour more that day", actor=profile.user)


def _conversations(customers: list, users: dict) -> None:
    from apps.inbox.models import Conversation, Message

    agent = users.get("shop_staff")
    now = timezone.now()
    for n, script in enumerate(data.CONVERSATIONS):
        customer = customers[n]
        conv = Conversation.objects.create(external_id=customer.phone.lstrip("+"), customer=customer, assigned_to=agent if n == 0 else None,
                                           status=Conversation.Status.CLOSED if n == 2 else Conversation.Status.OPEN)
        times = []
        for m, (direction, text) in enumerate(script):
            at = now - timedelta(hours=3 * (3 - n), minutes=10 * (len(script) - m))
            msg = Message.objects.create(conversation=conv, direction=direction, text=text, sent_by=agent if direction == "out" else None,
                                         status=Message.Status.RECEIVED if direction == "in" else Message.Status.READ, provider_timestamp=at)
            Message.objects.filter(pk=msg.pk).update(created_at=at)
            times.append((direction, text, at))
        Conversation.objects.filter(pk=conv.pk).update(
            last_message_at=times[-1][2], last_message_preview=times[-1][1][:120],
            last_inbound_at=max(at for direction, _, at in times if direction == "in"),
            unread_count=1 if times[-1][0] == "in" else 0)


def _order_messages() -> None:
    """
    Made-up WhatsApp messages about the orders (task 2.3), as if they were sent:
    nothing is sent, because test businesses never connect WhatsApp (their
    customers' phone numbers could belong to real people).
    """
    from apps.inbox import services as inbox
    from apps.inbox.models import Conversation, Message
    from apps.orders import notify
    from apps.orders.models import Order, OrderMessage

    K, S = OrderMessage.Kind, Order.Status
    kinds = {S.AWAITING: K.CONFIRM_REQUEST, S.CONFIRMED: K.CONFIRMED, S.FINAL_SENT: K.FINAL_PRICE, S.READY: K.READY,
             S.OUT_FOR_DELIVERY: K.OUT_FOR_DELIVERY, S.CANCELLED_SHOP: K.CANCELLED}
    answers = {K.CONFIRM_REQUEST: (S.CONFIRMED, "Yes, confirm"), K.FINAL_PRICE: (S.FINAL_ACCEPTED, "Yes, accept")}
    OrderMessage.objects.filter(status=OrderMessage.Status.SKIPPED).delete()  # "WhatsApp is not connected" from making the orders
    for order in Order.objects.filter(customer__isnull=False).select_related("customer").order_by("number"):
        conversation = inbox.conversation_for_customer(order.customer)
        events = list(order.events.order_by("at", "id"))
        last_at = None
        for i, event in enumerate(events):
            kind = kinds.get(event.to_status)
            if kind is None or (kind == K.READY and event.from_status == S.OUT_FOR_DELIVERY):
                continue
            message = OrderMessage(order=order, kind=kind, extra=event.note if kind == K.CANCELLED else "",
                                   token=secrets.token_hex(8) if kind in notify.QUESTIONS else "")
            content = notify.build(message)
            after = events[i + 1] if i + 1 < len(events) else None
            answered = kind in answers and after is not None and after.to_status == answers[kind][0]
            is_open = kind in notify.QUESTIONS and after is None
            sent = Message.objects.create(
                conversation=conversation, direction=Message.Direction.OUT, kind="buttons" if kind in notify.BUTTONS else "text",
                text=content.text + "\n(made-up test message, never sent)",
                status=Message.Status.READ if (answered or not is_open) else Message.Status.DELIVERED)
            Message.objects.filter(pk=sent.pk).update(created_at=event.at)
            message.inbox_message, message.status, message.via = sent, OrderMessage.Status.SENT, OrderMessage.Via.MESSAGE
            message.is_open, message.asked_total = is_open, order.total if kind in notify.QUESTIONS else None
            if answered:
                message.answer, message.answered_at = OrderMessage.Answer.YES, after.at
                reply = Message.objects.create(conversation=conversation, direction=Message.Direction.IN, kind="interactive",
                                               text=answers[kind][1], status=Message.Status.RECEIVED, provider_timestamp=after.at)
                Message.objects.filter(pk=reply.pk).update(created_at=after.at)
            message.save()
            OrderMessage.objects.filter(pk=message.pk).update(created_at=event.at, sent_at=event.at)
            last_at = event.at
        if last_at is not None:
            Conversation.objects.filter(pk=conversation.pk, last_message_at__isnull=True).update(
                last_message_at=last_at, last_message_preview=f"Order #{order.number} (made-up test messages)")


def _ai_chats(spec: dict, customers: list) -> None:
    """
    AI assistant settings and two made-up AI chats (task 2.4): one order the AI
    made and sent to the customer to confirm, and one chat it handed to staff.
    No AI key is saved, so the AI never really answers in a test business.
    """
    from apps.ai.models import AIChat, AIRun, AISettings
    from apps.inbox import services as inbox
    from apps.inbox.models import Conversation, Message
    from apps.orders.models import Order

    AISettings.objects.update_or_create(pk=1, defaults={"enabled": True, "monthly_limit": Decimal("20.00"), "instructions": spec.get("ai_note", "")})
    now = timezone.now()
    made_up = " (made-up test message, never sent)"

    def chat_message(conversation, direction, text, minutes_ago):
        at = now - timedelta(minutes=minutes_ago)
        msg = Message.objects.create(conversation=conversation, direction=direction, text=text, bot=direction == "out",
                                     status=Message.Status.RECEIVED if direction == "in" else Message.Status.READ, provider_timestamp=at)
        Message.objects.filter(pk=msg.pk).update(created_at=at)
        return msg

    order = Order.objects.filter(status=Order.Status.AWAITING, customer__isnull=False).select_related("customer").first()
    if order is not None and order.lines.exists():
        conversation = inbox.conversation_for_customer(order.customer)
        line = order.lines.first()
        amount = f"{line.quantity.normalize():f}{' kg' if line.unit == 'kg' else ' x'}"
        when = timezone.localtime(order.due_at).strftime("%A %H:%M") if order.due_at else "tomorrow"
        ask = chat_message(conversation, "in", f"Namaste! Can I get {amount} {line.product_name} for pickup {when}?", 40)
        answer = chat_message(conversation, "out", f"Namaste! I have made order #{order.number}: {amount} {line.product_name}, pickup {when}, "
                                                   f"about ${order.estimated_total:.2f}. I sent you the summary: please press Yes to confirm.{made_up}", 39)
        AIChat.objects.update_or_create(conversation=conversation, defaults={"order": order})
        steps = [{"tool": "search_products", "args": {"query": line.product_name.split()[0].lower()}, "result": {"products": [{"name": line.product_name}]}},
                 {"tool": "set_order", "args": {"lines": [{"product_id": line.product_id, "quantity": str(line.quantity)}], "fulfilment": "pickup"},
                  "result": {"order": {"order_number": order.number}, "problems": "none"}},
                 {"tool": "send_for_confirmation", "args": {}, "result": {"sent": True}}]
        AIRun.objects.create(conversation=conversation, message=ask, reply=answer, order=order, provider="anthropic", model="claude-haiku-5-5",
                             result=AIRun.Result.ANSWERED, input_tokens=4600, output_tokens=290, cost=Decimal("0.00107"),
                             tools="search_products, set_order, send_for_confirmation", steps=steps, note="Made-up test entry", duration_ms=2400)
        Conversation.objects.filter(pk=conversation.pk).update(last_message_at=answer.created_at, last_inbound_at=ask.created_at,
                                                               last_message_preview=answer.text[:120])
    # "Same as last time" (task 2.5): the AI copied a customer's last order into a new draft at today's prices.
    from apps.orders import services as orders

    busy = AIChat.objects.values("conversation__customer")
    source = (Order.objects.filter(status=Order.Status.COMPLETED, customer__isnull=False).exclude(customer__in=busy)
              .exclude(customer=customers[10] if len(customers) > 10 else None).select_related("customer").order_by("-completed_at").first())
    if source is not None:
        conversation = inbox.conversation_for_customer(source.customer)
        copy, left_out = orders.reorder(source, channel=Order.Channel.WHATSAPP)
        ask = chat_message(conversation, "in", "Pahile jastai order garna milcha? Same as last time please.", 15)
        answer = chat_message(conversation, "out", f"Of course! I copied your order #{source.number} into a new order #{copy.number} "
                                                   f"at today's prices (about ${copy.estimated_total:.2f}). What time would you like it?{made_up}", 14)
        AIChat.objects.update_or_create(conversation=conversation, defaults={"order": copy})
        AIRun.objects.create(conversation=conversation, message=ask, reply=answer, order=copy, provider="anthropic", model="claude-haiku-5-5",
                             result=AIRun.Result.ANSWERED, input_tokens=3900, output_tokens=210, cost=Decimal("0.00088"), tools="past_orders, reorder",
                             steps=[{"tool": "past_orders", "args": {}, "result": {"orders": [{"order_number": source.number}]}},
                                    {"tool": "reorder", "args": {"order_number": source.number}, "result": {"order": {"order_number": copy.number}}}],
                             note="Made-up test entry", duration_ms=1900)
        Conversation.objects.filter(pk=conversation.pk).update(last_message_at=answer.created_at, last_inbound_at=ask.created_at,
                                                               last_message_preview=answer.text[:120])
    customer = customers[10] if len(customers) > 10 else None
    if customer is not None:
        conversation = inbox.conversation_for_customer(customer)
        ask = chat_message(conversation, "in", "My order yesterday came late and the food was cold. I want to talk to someone.", 25)
        answer = chat_message(conversation, "out", f"I am very sorry. A staff member will call you soon.{made_up}", 24)
        AIChat.objects.update_or_create(conversation=conversation, defaults={
            "handed_over_at": now - timedelta(minutes=24), "handover_reason": "Customer complaint about a late order", "told_customer_at": now - timedelta(minutes=24)})
        AIRun.objects.create(conversation=conversation, message=ask, reply=answer, provider="anthropic", model="claude-haiku-5-5",
                             result=AIRun.Result.HANDED_OVER, input_tokens=1500, output_tokens=60, cost=Decimal("0.00032"), tools="hand_over",
                             steps=[{"tool": "hand_over", "args": {"reason": "Customer complaint about a late order"}, "result": {"done": True}}],
                             note="Customer complaint about a late order", duration_ms=1300)
        Conversation.objects.filter(pk=conversation.pk).update(last_message_at=answer.created_at, last_inbound_at=ask.created_at,
                                                               last_message_preview=answer.text[:120], unread_count=1, status=Conversation.Status.OPEN)


def _tickets(users: dict) -> None:
    from apps.tickets.models import Ticket, TicketComment

    reporter = users.get("shop_staff")
    handler = users.get("it_admin")
    now = timezone.now()
    for n, (title, description, category, priority, status) in enumerate(data.TICKETS):
        created = now - timedelta(days=n + 1, hours=2)
        ticket = Ticket.objects.create(
            title=title, description=description, category=category, priority=priority, status=status,
            reporter=reporter, reporter_name=reporter.get_full_name() if reporter else "", reporter_email=reporter.email if reporter else "",
            assigned_to=handler if status != "new" else None, page="/admin/orders/order/", browser="Chrome on Windows (test data)",
            created_at=created, first_response_at=created + timedelta(minutes=40) if status != "new" else None,
            resolved_at=created + timedelta(hours=5) if status == "resolved" else None,
        )
        if status != "new":
            TicketComment.objects.create(ticket=ticket, author=handler, author_name=handler.get_full_name() if handler else "",
                                         author_email=handler.email if handler else "", body=data.TICKET_ANSWER,
                                         created_at=created + timedelta(minutes=40))


# ---------------------------------------------------------------------------
# Remove
# ---------------------------------------------------------------------------
PLATFORM_AI_LABEL = "DeepSeek for test businesses (not a real key)"


def _platform_ai_key() -> bool:
    """A made-up platform DeepSeek key, offered to the test restaurant (accepted) and the test butchery (offered)."""
    from apps.tenants.models import PlatformAIGrant
    from apps.vault import services as vault
    from apps.vault.models import Connection

    with schema_context(get_public_schema_name()):
        if Connection.objects.filter(label=PLATFORM_AI_LABEL).exists():
            return False
        conn = vault.create_connection(provider_code="deepseek", label=PLATFORM_AI_LABEL, config={"model": "deepseek-flash"},
                                       secrets={"api_key": "sk-test-not-real"})
        for slug, status in (("test_restaurant", PlatformAIGrant.Status.ACCEPTED), ("test_butchery", PlatformAIGrant.Status.OFFERED)):
            tenant = Tenant.objects.filter(schema_name=slug).first()
            if tenant is None:
                continue
            accepted = status == PlatformAIGrant.Status.ACCEPTED
            PlatformAIGrant.objects.create(
                connection_uid=conn.uid, tenant=tenant, status=status, monthly_limit_nzd=Decimal("20.00"),
                decided_by_email=data.role_email("business_owner") if accepted else "", decided_at=timezone.now() if accepted else None)
    return True


def remove(*, actor_email: str = "") -> list[str]:
    """Delete every test business (and its schema) and the platform test accounts. Real businesses are never touched."""
    from apps.accounts.models import User
    from apps.tickets.models import Ticket

    if not cache.add(LOCK_KEY, 1, 3600):
        raise ValidationError("Test data is being installed or removed right now. Wait until it has finished.")
    report = []
    try:
        tenants = list(test_businesses())
        for n, tenant in enumerate(tenants):
            _progress("running", f"Removing {tenant.name} ({n + 1} of {len(tenants)})", n, len(tenants))
            assert tenant.is_test and tenant.schema_name != get_public_schema_name()
            schema, name = tenant.schema_name, tenant.name
            with connection.cursor() as cursor:
                # Check waiting foreign-key checks now; PostgreSQL cannot drop tables that still have some.
                cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
            tenant.delete(force_drop=True)
            Ticket.objects.filter(from_schema=schema).delete()  # copies sent to platform support
            shutil.rmtree(Path(settings.MEDIA_ROOT) / schema, ignore_errors=True)  # its uploaded files, e.g. test student IDs
            report.append(f"{name}: removed")
        from apps.vault.models import Connection

        with schema_context(get_public_schema_name()):
            # Raw delete: its offers went with the test businesses, and AI settings that point to keys live only in business schemas.
            if Connection.objects.filter(label=PLATFORM_AI_LABEL)._raw_delete("default"):
                report.append("Platform test AI key: removed")
        gone, _ = User.objects.filter(email__startswith="roleas", email__endswith="@" + data.EMAIL_DOMAIN, is_superuser=False).delete()
        if gone:
            report.append("Platform test accounts: removed")
        audit("test_data.removed", actor=None, metadata={"by": actor_email, "result": report})
        _progress("done", "Test data removed.", len(tenants), len(tenants))
        return report
    except Exception as exc:
        _progress("failed", f"Stopped: {exc}")
        raise
    finally:
        cache.delete(LOCK_KEY)
