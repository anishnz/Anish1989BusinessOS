"""
AI quote drafts (task 3.4, D-223 to D-226): what the AI is sent (redacted, capped), the strict reply and its checks,
drafts that are never sent, the AI order and its fallback, revision and permission checks, the AI log and audit,
the warning that must be removed before sending, removing personal data, and the staff page notice.

No real AI is called: providers.chat is replaced by a fake that gives prepared replies.
"""
import json
from decimal import Decimal
from pathlib import Path

import pytest
from django.utils import timezone
from django_tenants.utils import schema_context

from apps.ai import providers
from apps.ai.models import AIRun, AISettings
from apps.audit.models import AuditEvent
from apps.customers import services as customer_services
from apps.events import quote_ai, quotes, services
from apps.events.models import Enquiry, EnquiryActivity, Quote, QuoteLine
from apps.inbox.models import Conversation, Message
from apps.vault import services as vault
from tests.test_enquiries import no_email_task  # noqa: F401 - autouse fixture
from tests.test_quotes import boss, draft, gold, one, save, staff, viewer  # noqa: F401 - fixtures

KEY_A = "sk-ant-TEST-KEY-AAAA-0001"
KEY_B = "sk-TEST-KEY-BBBB-0002"
FUTURE = (timezone.localdate() + timezone.timedelta(days=60)).isoformat()


class FakeAI:
    """Gives the prepared replies (or raises the prepared errors) in order, and remembers each call."""

    def __init__(self, monkeypatch, *answers):
        self.answers, self.calls, self.before = list(answers), [], None
        monkeypatch.setattr(providers, "chat", self)

    def __call__(self, provider, api_key, model, system, turns, tools, *, timeout=None):
        self.calls.append({"provider": provider, "key": api_key, "system": system, "prompt": turns[0]["text"], "timeout": timeout})
        if self.before:
            self.before()
        if not self.answers:
            raise AssertionError("The AI was asked more often than expected")
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def answer(lines=None, **extra):
    data = {"lines": lines if lines is not None else [], "guests": 40, "message": "Thank you for your enquiry. Here is your quote.",
            "notes_for_staff": "Check the waiting staff price."}
    data.update(extra)
    return providers.Reply(text=json.dumps(data), input_tokens=900, output_tokens=300)


def package(name="Gold menu", quantity=40, price=1, **more):
    return {"package_name": name, "kind": "package", "quantity": quantity, "unit": "guest", "unit_price": price, "description": "", **more}


def extra(name="Waiting staff", quantity=5, unit="hour", price=38.5, **more):
    return {"kind": "extra", "name": name, "quantity": quantity, "unit": unit, "unit_price": price, "description": "Two staff", **more}


def connect(label, key, model="claude-haiku-5-5", provider="anthropic", schema="tenant_b"):
    with schema_context(schema):
        return vault.create_connection(provider_code=provider, label=label, config={"model": model}, secrets={"api_key": key})


@pytest.fixture
def ai_key(tenant_b):
    return connect("Claude key", KEY_A)


@pytest.fixture
def chat_enquiry(one):
    """The enquiry has a chat with a phone number, an email, an address and 45 messages."""
    from apps.customers.models import Customer

    with schema_context("tenant_b"):
        customer = Customer.objects.get(pk=one.customer_id)
        conversation = Conversation.objects.create(external_id="64215550202", customer=customer)
        for n in range(45):
            text = f"Message {n} " + "x" * 1100 if n == 44 else f"Message {n}"
            Message.objects.create(conversation=conversation, direction="in", kind="text", text=text, status="received")
        Message.objects.create(conversation=conversation, direction="in", kind="text", status="received",
                               text="Ring me on 021 555 0101 or mail ram.t@example.com, we are at 12 Queen Street, card 4111 1111 1111 1111")
        Enquiry.objects.filter(pk=one.pk).update(conversation=conversation, venue="Mt Roskill hall, 45 Dominion Road", menu="Momo")
        return Enquiry.objects.get(pk=one.pk)


def drafts(enquiry_pk):
    with schema_context("tenant_b"):
        return list(Quote.objects.filter(enquiry_id=enquiry_pk).order_by("number", "version"))


def run_draft(enquiry, actor=None, revision=None):
    with schema_context("tenant_b"):
        return quote_ai.ai_draft(Enquiry.objects.get(pk=enquiry.pk), actor=actor, revision=revision)


def ai_runs():
    with schema_context("tenant_b"):
        return list(AIRun.objects.order_by("id"))


# ---------------------------------------------------------------------------
# What the AI is sent
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestPrompt:
    def test_prompt_has_enquiry_packages_and_capped_chat(self, chat_enquiry, gold):
        with schema_context("tenant_b"):
            text = quote_ai.prompt(Enquiry.objects.get(pk=chat_enquiry.pk))
        assert "Type of event: Birthday" in text and "Guests: 40" in text and "Momo" in text
        assert "Gold menu: NZ$45.00 per guest, at least 30 guests" in text and "Momo; Goat curry; Kheer" in text
        chat = text.split("<chat>")[1].split("</chat>")[0].strip().splitlines()
        assert len(chat) == 40  # 45 messages, the last 40 kept
        assert all(len(line) <= 1000 + len("Customer: ") for line in chat)
        assert "Message 0\n" not in text and "Customer: Message 5\n" not in text or print(text)
        assert "Customer: Message 0\n" not in text and "Customer: Message 5\n" not in text
        assert "Customer: Message 6\n" in text

    def test_redaction_removes_phones_emails_addresses_and_card_numbers(self, chat_enquiry):
        text = quote_ai.redact("Call 021 555 0101, mail ram.t@example.com, 12 Queen Street, card 4111 1111 1111 1111, "
                               "bank 02-0123-1234567-00, +64 9 555 0199, 45 Dominion Road Auckland")
        for secret in ("021 555", "ram.t@example.com", "Queen Street", "4111", "1234567", "555 0199", "Dominion Road"):
            assert secret not in text, secret
        assert "[email removed]" in text and "[address removed]" in text and "[number removed]" in text

    def test_redaction_keeps_dates_and_guest_numbers(self):
        assert quote_ai.redact("Date 2026-12-24 for 120 guests at 18:30") == "Date 2026-12-24 for 120 guests at 18:30"

    def test_the_chat_sent_has_no_phone_or_email(self, chat_enquiry):
        with schema_context("tenant_b"):
            text = quote_ai.prompt(Enquiry.objects.get(pk=chat_enquiry.pk))
        assert "021 555" not in text and "ram.t@example.com" not in text and "Queen Street" not in text
        assert "4111" not in text

    def test_no_customer_name_is_sent_from_the_record(self, chat_enquiry):
        with schema_context("tenant_b"):
            text = quote_ai.prompt(Enquiry.objects.get(pk=chat_enquiry.pk))
        assert "Ram Thapa" not in text


# ---------------------------------------------------------------------------
# The reply and the draft
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestDraft:
    def test_valid_reply_makes_a_draft_with_database_prices(self, monkeypatch, ai_key, one, gold, chat_enquiry):
        ai = FakeAI(monkeypatch, answer([package(price=1), extra()]))
        quote, notes = run_draft(one, actor=None)
        assert ai.calls[0]["timeout"] == 30 and ai.calls[0]["provider"] == "anthropic"
        with schema_context("tenant_b"):
            q = Quote.objects.get(pk=quote.pk)
            assert q.status == Quote.Status.DRAFT and q.number == 1 and q.guests == 40
            pkg, extra_line = list(q.lines.all())
            assert pkg.package_id == gold.pk and pkg.name == "Gold menu" and pkg.unit_price == Decimal("45.00")
            assert pkg.line_total == Decimal("1800.00") and pkg.quantity == Decimal("40")
            assert extra_line.kind == "extra" and extra_line.unit_price == Decimal("38.50") and extra_line.line_total == Decimal("192.50")
        assert notes == ["Check the waiting staff price."]

    def test_the_draft_carries_the_warning_and_the_message(self, monkeypatch, ai_key, one, gold):
        FakeAI(monkeypatch, answer([package()]))
        quote, _ = run_draft(one)
        with schema_context("tenant_b"):
            notes = Quote.objects.get(pk=quote.pk).notes
        today = timezone.localdate()
        assert notes.startswith(f"Drafted by AI on {today:%d %B %Y}. Check every line before you mark it as sent.")
        assert "Thank you for your enquiry. Here is your quote." in notes

    def test_invalid_json_creates_nothing(self, monkeypatch, ai_key, one, gold):
        FakeAI(monkeypatch, providers.Reply(text="Here is your quote: {bad", input_tokens=5, output_tokens=5))
        with pytest.raises(Exception, match="not in the expected format"):
            run_draft(one)
        assert drafts(one.pk) == []
        assert ai_runs()[-1].result == AIRun.Result.FAILED and "reply refused" in ai_runs()[-1].note

    def test_fenced_or_wrapped_json_is_refused(self, monkeypatch, ai_key, one, gold):
        FakeAI(monkeypatch, providers.Reply(text='```json\n{"lines": []}\n```', input_tokens=5, output_tokens=5))
        with pytest.raises(Exception):
            run_draft(one)
        assert drafts(one.pk) == []

    def test_unknown_packages_are_dropped_with_a_note(self, monkeypatch, ai_key, one, gold):
        FakeAI(monkeypatch, answer([package("Platinum invented"), package()]))
        quote, notes = run_draft(one)
        assert any("Platinum invented" in n and "not on the package list" in n for n in notes)
        with schema_context("tenant_b"):
            assert [l.name for l in quote.lines.all()] == ["Gold menu"]

    def test_only_unknown_packages_creates_nothing(self, monkeypatch, ai_key, one, gold):
        FakeAI(monkeypatch, answer([package("Platinum invented")]))
        with pytest.raises(Exception, match="did not give any lines"):
            run_draft(one)
        assert drafts(one.pk) == []

    @pytest.mark.parametrize("line, words", [
        (extra(price=100001), "outside the allowed range"),
        (extra(price=-1), "outside the allowed range"),
        (extra(quantity=10001), "outside the allowed range"),
        (extra(unit="week"), "unknown unit"),
        (extra(price="free"), "did not give a number"),
        (extra(price=True), "did not give a number"),
        ({"kind": "tip", "name": "x"}, "choose a package or an extra"),
        (package(unit="hour"), "priced per guest"),
    ])
    def test_absurd_or_malformed_lines_are_refused(self, monkeypatch, ai_key, one, gold, line, words):
        FakeAI(monkeypatch, answer([package(), line]))
        with pytest.raises(Exception, match=words):
            run_draft(one)
        with schema_context("tenant_b"):
            assert not Quote.objects.exists() and not QuoteLine.objects.exists()

    def test_too_many_lines_is_refused(self, monkeypatch, ai_key, one, gold):
        FakeAI(monkeypatch, answer([extra(name=f"Item {n}") for n in range(31)]))
        with pytest.raises(Exception, match="limit is 30"):
            run_draft(one)
        assert drafts(one.pk) == []

    def test_a_package_uses_the_guests_on_the_enquiry(self, monkeypatch, ai_key, one, gold):
        FakeAI(monkeypatch, answer([package(quantity=12)], guests=12))
        quote, _ = run_draft(one)
        with schema_context("tenant_b"):
            assert quote.lines.get().quantity == Decimal("40")  # the enquiry says 40; the AI's 12 is not used

    def test_too_long_message_is_refused(self, monkeypatch, ai_key, one, gold):
        FakeAI(monkeypatch, answer([package()], message="x" * 3001))
        with pytest.raises(Exception, match="message to the customer is not valid"):
            run_draft(one)
        assert drafts(one.pk) == []

    def test_no_ai_key_gives_the_clear_error_and_creates_nothing(self, monkeypatch, one, gold):
        ai = FakeAI(monkeypatch)
        with pytest.raises(Exception, match="Connect an AI key in Integrations first"):
            run_draft(one)
        assert ai.calls == [] and drafts(one.pk) == [] and ai_runs() == []

    def test_fallback_from_first_key_to_second_records_both(self, monkeypatch, one, gold):
        first = connect("Claude key", KEY_A)
        second = connect("OpenAI key", KEY_B, model="gpt-5.4-mini", provider="openai")
        with schema_context("tenant_b"):
            AISettings.objects.update_or_create(pk=1, defaults={"order": [f"own:{first.uid}", f"own:{second.uid}"]})
        ai = FakeAI(monkeypatch, providers.AIError("Anthropic Claude refused the API key."), answer([package()]))
        quote, _ = run_draft(one)
        assert [c["provider"] for c in ai.calls] == ["anthropic", "openai"]
        runs = ai_runs()
        assert [r.result for r in runs] == [AIRun.Result.FAILED, AIRun.Result.ANSWERED]
        assert runs[0].provider == "anthropic" and "refused the API key" in runs[0].note
        assert runs[1].provider == "openai" and runs[1].tools == "quote_draft" and runs[1].paid_by == AIRun.PaidBy.BUSINESS
        with schema_context("tenant_b"):
            assert quote.lines.count() == 1

    def test_a_sent_version_is_never_changed(self, monkeypatch, ai_key, one, gold):
        sent = save(draft_for(one), lines=[{"kind": "package", "package": gold.pk, "quantity": 40}])
        with schema_context("tenant_b"):
            quotes.mark_sent(sent)
            before = list(Quote.objects.get(pk=sent.pk).lines.values_list("name", "unit_price", "quantity"))
        FakeAI(monkeypatch, answer([extra()]))
        new, _ = run_draft(one)
        with schema_context("tenant_b"):
            assert Quote.objects.get(pk=sent.pk).status == Quote.Status.SENT
            assert list(Quote.objects.get(pk=sent.pk).lines.values_list("name", "unit_price", "quantity")) == before
            assert new.version == 2 and new.status == Quote.Status.DRAFT and new.number == sent.number

    def test_an_existing_draft_gets_new_lines_only(self, monkeypatch, ai_key, one, gold):
        existing = save(draft_for(one), lines=[{"kind": "package", "package": gold.pk, "quantity": 40}], notes="Our own words")
        FakeAI(monkeypatch, answer([extra()]))
        with schema_context("tenant_b"):
            revision = Quote.objects.get(pk=existing.pk).revision
        quote, _ = run_draft(one, revision=revision)
        with schema_context("tenant_b"):
            assert quote.pk == existing.pk and [l.name for l in quote.lines.all()] == ["Waiting staff"]
            assert quote.notes.endswith("Our own words") and quote.notes.startswith("Drafted by AI on")

    def test_a_revision_conflict_is_refused(self, monkeypatch, ai_key, one, gold):
        existing = save(draft_for(one), lines=[{"kind": "package", "package": gold.pk, "quantity": 40}])
        ai = FakeAI(monkeypatch)
        with pytest.raises(Exception, match="Someone else changed"):
            run_draft(one, revision=999)
        assert ai.calls == []  # refused before the AI is asked
        with schema_context("tenant_b"):
            assert list(Quote.objects.get(pk=existing.pk).lines.values_list("name", flat=True)) == ["Gold menu"]

    def test_a_change_made_while_the_ai_thinks_is_not_overwritten(self, monkeypatch, ai_key, one, gold):
        existing = save(draft_for(one), lines=[{"kind": "package", "package": gold.pk, "quantity": 40}])
        with schema_context("tenant_b"):
            revision = Quote.objects.get(pk=existing.pk).revision

        def colleague_saves():
            with schema_context("tenant_b"):
                Quote.objects.filter(pk=existing.pk).update(revision=revision + 1)

        ai = FakeAI(monkeypatch, answer([extra()]))
        ai.before = colleague_saves
        with pytest.raises(Exception, match="Someone else changed"):
            run_draft(one, revision=revision)
        with schema_context("tenant_b"):
            assert list(Quote.objects.get(pk=existing.pk).lines.values_list("name", flat=True)) == ["Gold menu"]

    def test_a_lost_enquiry_is_refused(self, monkeypatch, ai_key, one, gold):
        with schema_context("tenant_b"):
            services.set_status(Enquiry.objects.get(pk=one.pk), Enquiry.Status.LOST, reason="Too expensive")
        ai = FakeAI(monkeypatch)
        with pytest.raises(Exception, match="lost"):
            run_draft(one)
        assert ai.calls == []


def draft_for(enquiry):
    with schema_context("tenant_b"):
        return quotes.create(Enquiry.objects.get(pk=enquiry.pk))


# ---------------------------------------------------------------------------
# Log, audit, warning, removing personal data
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestRecordsAndSafety:
    def test_ai_run_and_audit_with_no_prompt_or_reply_text(self, monkeypatch, ai_key, one, gold, chat_enquiry):
        FakeAI(monkeypatch, answer([package(), extra(name="Cleaning crew")]))
        run_draft(one, actor=None)
        runs = ai_runs()
        assert len(runs) == 1 and runs[0].result == AIRun.Result.ANSWERED and runs[0].tools == "quote_draft"
        assert runs[0].input_tokens == 900 and runs[0].output_tokens == 300 and runs[0].paid_by == AIRun.PaidBy.BUSINESS
        with schema_context("tenant_b"):
            event = AuditEvent.objects.get(action="events.quote_ai_draft")
        assert event.metadata["enquiry"] == one.pk and event.metadata["lines"] == 2
        assert event.metadata["provider"] == "Anthropic Claude" and event.metadata["paid_by"] == "business"
        blob = json.dumps(event.metadata) + json.dumps(event.changes) + (event.target_repr or "")
        for forbidden in ("Thank you for your enquiry", "Momo", "Cleaning crew", "021 555", "Message 5", KEY_A):
            assert forbidden not in blob, forbidden

    def test_the_draft_is_recorded_in_the_enquiry_history(self, monkeypatch, ai_key, one, gold):
        FakeAI(monkeypatch, answer([package()]))
        run_draft(one)
        with schema_context("tenant_b"):
            texts = [a.text for a in EnquiryActivity.objects.filter(enquiry_id=one.pk)]
        assert any("drafted with AI (1 lines). Check every line." in t for t in texts)
        assert any(t.startswith("AI draft for Q-0001: Check the waiting staff price.") for t in texts)

    def test_sending_is_refused_while_the_warning_is_still_there(self, monkeypatch, ai_key, one, gold):
        FakeAI(monkeypatch, answer([package()]))
        quote, _ = run_draft(one)
        with schema_context("tenant_b"):
            with pytest.raises(Exception, match="Drafted by AI"):
                quotes.mark_sent(Quote.objects.get(pk=quote.pk))
            q = Quote.objects.get(pk=quote.pk)
            q.notes = q.notes.split("\n\n", 1)[1]
            q.save(update_fields=["notes"])
            sent = quotes.mark_sent(Quote.objects.get(pk=quote.pk))
        assert sent.status == Quote.Status.SENT and "Drafted by AI" not in sent.notes

    def test_nothing_is_sent_to_the_customer(self, monkeypatch, ai_key, one, gold):
        FakeAI(monkeypatch, answer([package()]))
        quote, _ = run_draft(one)
        with schema_context("tenant_b"):
            assert Quote.objects.get(pk=quote.pk).status == Quote.Status.DRAFT and Quote.objects.get(pk=quote.pk).public_token is None

    def test_forgetting_the_customer_clears_the_ai_draft(self, monkeypatch, ai_key, one, gold):
        FakeAI(monkeypatch, answer([package(), extra(description="For Ram's birthday party")]))
        quote, _ = run_draft(one)
        with schema_context("tenant_b"):
            customer = Enquiry.objects.get(pk=one.pk).customer
            customer_services.anonymise(customer)
            q = Quote.objects.get(pk=quote.pk)
            assert q.notes == ""
            assert QuoteLine.objects.get(quote=q, kind=QuoteLine.Kind.EXTRA).description == ""
            assert not EnquiryActivity.objects.filter(enquiry_id=one.pk, kind=EnquiryActivity.Kind.NOTE).exclude(text="").exists()


# ---------------------------------------------------------------------------
# The staff API, permissions, module, and the page notice
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestAPI:
    def test_the_staff_api_returns_the_draft(self, monkeypatch, ai_key, boss, one, gold):
        FakeAI(monkeypatch, answer([package(), extra()]))
        made = boss.post(f"/api/events/enquiries/{one.pk}/quotes/ai-draft/", {"revision": None}, content_type="application/json")
        assert made.status_code == 200
        data = made.json()
        assert data["status"] == "draft" and data["label"] == "Q-0001" and len(data["lines"]) == 2
        assert data["lines"][0]["unit_price"] == "45.00" and data["notes_for_staff"] == ["Check the waiting staff price."]
        assert "Drafted by AI" in data["notes"]
        enquiry = boss.get(f"/api/events/enquiries/{one.pk}/").json()
        assert enquiry["quotes"][0]["status"] == "draft"

    def test_no_key_is_a_400_with_the_message(self, monkeypatch, boss, one, gold):
        FakeAI(monkeypatch)
        response = boss.post(f"/api/events/enquiries/{one.pk}/quotes/ai-draft/", {}, content_type="application/json")
        assert response.status_code == 400 and response.json()["detail"] == "Connect an AI key in Integrations first."

    def test_a_revision_conflict_is_a_409(self, monkeypatch, ai_key, boss, one, gold):
        draft_for(one)
        FakeAI(monkeypatch)
        response = boss.post(f"/api/events/enquiries/{one.pk}/quotes/ai-draft/", {"revision": 77}, content_type="application/json")
        assert response.status_code == 409

    def test_a_viewer_cannot_draft(self, monkeypatch, ai_key, viewer, one, gold):
        ai = FakeAI(monkeypatch, answer([package()]))
        assert viewer.post(f"/api/events/enquiries/{one.pk}/quotes/ai-draft/", {}, content_type="application/json").status_code == 403
        assert ai.calls == [] and drafts(one.pk) == []

    def test_the_module_off_is_refused(self, monkeypatch, client_for, tenant_a, draft):
        from tests.conftest import make_user
        from tests.test_rbac import api_client

        make_user("tenant_a", "boss@a.test", staff=True, superuser=True)
        ai = FakeAI(monkeypatch, answer([package()]))
        client_a = api_client(client_for, tenant_a, "boss@a.test")
        assert client_a.post(f"/api/events/enquiries/{draft.enquiry_id}/quotes/ai-draft/", {}, content_type="application/json").status_code == 403
        assert ai.calls == []

    def test_the_module_off_is_refused_by_the_service_too(self, monkeypatch, tenant_a):
        """The service checks the events module itself, not only the API permission."""
        ai = FakeAI(monkeypatch, answer([package()]))
        with schema_context("tenant_a"):
            with pytest.raises(Exception, match="switched off"):
                quote_ai.ai_draft(Enquiry(pk=1), actor=None)
        assert ai.calls == []

    def test_the_staff_page_shows_the_notice_and_the_button(self):
        root = Path(__file__).resolve().parents[2] / "frontend" / "src"
        page = (root / "pages" / "EnquiryDetail.tsx").read_text(encoding="utf-8")
        assert "Draft quote with AI" in page and "AI_DRAFT_NOTICE" in page and "/quotes/ai-draft/" in page
        shared = (root / "quotes.ts").read_text(encoding="utf-8")
        assert quote_ai.NOTICE in shared  # the same words as the server's notice
        assert quote_ai.NOTICE.startswith("This sends the enquiry details, package list and the chat messages (with phone numbers and email addresses removed)")
