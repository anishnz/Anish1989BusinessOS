"""
AI keys (task AI-2, part A): DeepSeek and OpenRouter, model pick lists, the AI order with fallback,
who pays (own keys or keys the platform shares), and the AI order panel on the Integrations page.
No real AI is called: providers are faked.
"""
import uuid
from decimal import Decimal as D

import pytest
from django.core.cache import cache
from django_tenants.utils import schema_context

from apps.ai import agent, providers
from apps.ai.models import AIRun, AISettings
from apps.audit.models import AuditEvent
from apps.vault import providers as catalogue
from apps.vault import sharing
from apps.vault.models import Connection
from tests.test_ai import (  # noqa: F401 (fixtures)
    KEY, SPECS, TURNS, FakeHTTP, Script, calls, chat, client, connect_ai, goods, runs, settings, shop_ai, text,
)
from tests.test_fulfilment import shop  # noqa: F401 (fixture)
from tests.test_inbox import graph  # noqa: F401 (fixture)
from tests.test_rbac import verified_staff_client

Call, Reply = providers.Call, providers.Reply


def fake_platform(monkeypatch, *, provider="deepseek", model="deepseek-flash", allowance=None, key="sk-platform"):
    """Pretend the platform shares one key with tenant_a (part B is faked here)."""
    grant = uuid.uuid4()
    item = {"key": f"platform:{grant}", "label": "Platform DeepSeek", "provider": provider, "model": model,
            "paid_by": "platform", "grant_id": grant, "read_key": lambda: key}
    monkeypatch.setattr(sharing, "platform_sources", lambda: [item], raising=False)
    monkeypatch.setattr(sharing, "platform_allowance", lambda grant_id: allowance, raising=False)
    return item


def keys():
    with schema_context("tenant_a"):
        return [src.key for src in agent.ai_sources()]


# ---------------------------------------------------------------------------
# New providers
# ---------------------------------------------------------------------------
class TestNewProviders:
    def test_deepseek_uses_the_openai_format_at_its_own_address(self, monkeypatch):
        fake = FakeHTTP(body={"choices": [{"message": {"role": "assistant", "content": None, "reasoning_content": "Look up goat.",
                                                       "tool_calls": [{"id": "c1", "type": "function",
                                                                       "function": {"name": "search_products", "arguments": "{\"query\": \"goat\"}"}}]}}],
                              "usage": {"prompt_tokens": 90, "completion_tokens": 9}})
        monkeypatch.setattr(providers.requests, "post", fake)
        reply = providers.chat("deepseek", "sk-ds", "deepseek-flash", "Be nice", TURNS, SPECS)
        sent = fake.sent[0]
        assert sent["url"] == "https://api.deepseek.com/chat/completions"
        assert sent["headers"]["Authorization"] == "Bearer sk-ds"
        assert sent["json"]["max_tokens"] == providers.MAX_OUTPUT_TOKENS and "max_completion_tokens" not in sent["json"]
        assert sent["json"]["tools"][0]["function"]["name"] == "search_products" and sent["json"]["model"] == "deepseek-flash"
        assert reply.calls[0].args == {"query": "goat"} and (reply.input_tokens, reply.output_tokens) == (90, 9)
        assert reply.raw["reasoning_content"] == "Look up goat." and reply.cost_usd is None
        follow = TURNS + [{"role": "assistant", "text": "", "calls": reply.calls, "raw": reply.raw},
                          {"role": "tool", "results": [(reply.calls[0], {"products": []})]}]
        providers.chat("deepseek", "sk-ds", "deepseek-flash", "Be nice", follow, SPECS)
        assert fake.sent[1]["json"]["messages"][2]["reasoning_content"] == "Look up goat."  # sent back within the same run

    def test_openai_keeps_its_own_limit_field_and_drops_extra_fields(self, monkeypatch):
        fake = FakeHTTP(body={"choices": [{"message": {"role": "assistant", "content": "Hi", "reasoning_content": "x"}}], "usage": {}})
        monkeypatch.setattr(providers.requests, "post", fake)
        reply = providers.chat("openai", "sk-1", "gpt-5.4-mini", "s", TURNS, SPECS)
        assert "max_completion_tokens" in fake.sent[0]["json"] and "max_tokens" not in fake.sent[0]["json"]
        assert "reasoning_content" not in reply.raw

    def test_openrouter_headers_and_reported_cost(self, monkeypatch, settings):  # noqa: F811 (django settings fixture)
        settings.PLATFORM_DOMAIN = "anish1989.com.np"
        fake = FakeHTTP(body={"choices": [{"message": {"role": "assistant", "content": "Namaste"}}],
                              "usage": {"prompt_tokens": 10, "completion_tokens": 3, "cost": 0.00042}})
        monkeypatch.setattr(providers.requests, "post", fake)
        reply = providers.chat("openrouter", "sk-or", "openrouter/auto", "s", TURNS, SPECS)
        sent = fake.sent[0]
        assert sent["url"] == "https://openrouter.ai/api/v1/chat/completions"
        assert sent["headers"]["Authorization"] == "Bearer sk-or" and sent["headers"]["X-OpenRouter-Title"] == "Anish1989 Business OS"
        assert sent["headers"]["HTTP-Referer"] == "https://anish1989.com.np"
        assert sent["json"]["max_tokens"] == providers.MAX_OUTPUT_TOKENS and "max_completion_tokens" not in sent["json"]
        assert reply.text == "Namaste" and reply.cost_usd == D("0.00042")

    def test_openrouter_on_a_laptop_sends_no_referer(self, monkeypatch, settings):  # noqa: F811
        settings.PLATFORM_DOMAIN = "localhost"
        fake = FakeHTTP(body={"choices": [{"message": {"content": "Hi"}}], "usage": {}})
        monkeypatch.setattr(providers.requests, "post", fake)
        providers.chat("openrouter", "sk-or", "openrouter/auto", "s", TURNS, [])
        assert "HTTP-Referer" not in fake.sent[0]["headers"] and "tools" not in fake.sent[0]["json"]

    @pytest.mark.parametrize("value,expected", [(0.5, D("0.5")), ("0.25", D("0.25")), (0, D("0")), (None, None), (True, None),
                                                ("nan", None), (-1, None), ("lots", None)])
    def test_reported_cost_is_only_used_when_it_is_a_real_number(self, value, expected):
        assert providers._reported_cost(value) == expected

    def test_errors_name_the_provider(self, monkeypatch):
        monkeypatch.setattr(providers.requests, "post", FakeHTTP(status=401))
        with pytest.raises(providers.AIError, match="DeepSeek refused the API key"):
            providers.chat("deepseek", "bad", "deepseek-flash", "s", TURNS, SPECS)
        monkeypatch.setattr(providers.requests, "post", FakeHTTP(body={"choices": []}))
        with pytest.raises(providers.AIError, match="OpenRouter sent an answer that could not be read"):
            providers.chat("openrouter", "k", "openrouter/auto", "s", TURNS, SPECS)

    def test_supported_and_default_models(self):
        assert {"deepseek", "openrouter"} <= set(providers.SUPPORTED)
        assert providers.DEFAULT_MODELS["deepseek"] == "deepseek-flash" and providers.DEFAULT_MODELS["openrouter"] == "openrouter/auto"
        with pytest.raises(providers.AIError, match="OpenAI, Claude, Gemini, DeepSeek or OpenRouter"):
            providers.chat("ollama", "k", "m", "s", TURNS, SPECS)

    def test_costs(self):
        s = AISettings(usd_to_nzd=D("2.000"))
        assert agent.cost_of("deepseek-flash", 1_000_000, 1_000_000, s) == D("3.00000")  # (0.30 + 1.20) x 2
        assert agent.cost_of("deepseek-v4-pro", 1_000_000, 0, s) == D("2.64000")
        assert agent.cost_of("deepseek-flash", 1_000_000, 1_000_000, s, reported_usd=D("0.10")) == D("0.20000")  # reported wins
        assert agent.cost_of("anything", 5, 5, s, reported_usd=D("0")) == D("0.00000")


class TestCatalogue:
    def test_providers_and_notices(self):
        deepseek, openrouter = catalogue.get("deepseek"), catalogue.get("openrouter")
        assert deepseek.category == openrouter.category == "ai"
        assert "servers in China" in deepseek.help and deepseek.extra["notice"]
        assert "model's own company" in openrouter.help and openrouter.extra["load_models"]
        assert openrouter.config_fields[0].default == "openrouter/auto"
        for code in ("openai", "anthropic", "gemini", "deepseek", "openrouter"):
            model = catalogue.get(code).config_fields[0]
            assert model.name == "model" and model.default in model.suggestions, code

    def test_key_tests_call_the_right_address(self, monkeypatch):
        seen = []

        class R:
            status_code = 200

        monkeypatch.setattr(catalogue, "_http", lambda method, url, **kw: seen.append((method, url, kw["headers"]["Authorization"])) or R())
        assert catalogue.get("deepseek").test({"api_key": "sk-d"}, {}).message == "Connected to DeepSeek."
        assert catalogue.get("openrouter").test({"api_key": "sk-o"}, {}).message == "Connected to OpenRouter."
        assert seen == [("GET", "https://api.deepseek.com/models", "Bearer sk-d"), ("GET", "https://openrouter.ai/api/v1/key", "Bearer sk-o")]

    def test_openrouter_refused_key(self, monkeypatch):
        class R:
            status_code = 401

        monkeypatch.setattr(catalogue, "_http", lambda *a, **kw: R())
        result = catalogue.get("openrouter").test({"api_key": "bad"}, {})
        assert not result.ok and "refused the key" in result.message

    def test_model_list_keeps_only_models_with_tools(self, monkeypatch):
        cache.delete("vault:models:openrouter")

        class R:
            status_code = 200

            def json(self):
                return {"data": [{"id": "b/no-tools", "supported_parameters": ["temperature"]}, {"id": "c/none"},
                                 {"id": "a/tools", "supported_parameters": ["tools"]}]}

        monkeypatch.setattr(catalogue, "_http", lambda *a, **kw: R())
        assert catalogue.load_models("openrouter") == ["a/tools"]
        cache.delete("vault:models:openrouter")

    def test_model_list_is_filtered_capped_and_cached(self, monkeypatch):
        cache.delete("vault:models:openrouter")
        data = [{"id": "z/tools", "supported_parameters": ["tools", "temperature"]},
                {"id": "a/tools", "supported_parameters": ["tools"]},
                {"id": "no/tools", "supported_parameters": ["temperature"]},
                {"id": "", "supported_parameters": ["tools"]}, "junk"]
        data += [{"id": f"m/{n:04d}", "supported_parameters": ["tools"]} for n in range(catalogue.MODEL_LIST_MAX + 20)]
        asked = []

        class R:
            status_code = 200

            def json(self):
                return {"data": data}

        monkeypatch.setattr(catalogue, "_http", lambda method, url, **kw: asked.append((url, kw)) or R())
        names = catalogue.load_models("openrouter")
        assert asked == [("https://openrouter.ai/api/v1/models", {})]  # public list: no key is sent
        assert "no/tools" not in names and "" not in names and len(names) == catalogue.MODEL_LIST_MAX
        assert names[0] == "a/tools" and names == sorted(names)
        assert catalogue.load_models("openrouter") == names and len(asked) == 1  # cached for a day
        cache.delete("vault:models:openrouter")

    def test_model_list_failures_give_an_empty_list_and_are_not_cached(self, monkeypatch):
        cache.delete("vault:models:openrouter")

        class Down:
            status_code = 503

            def json(self):
                return {"data": [{"id": "x", "supported_parameters": ["tools"]}]}

        monkeypatch.setattr(catalogue, "_http", lambda *a, **kw: Down())
        assert catalogue.load_models("openrouter") == []
        assert cache.get("vault:models:openrouter") is None

        def boom(*a, **kw):
            raise catalogue.requests.ConnectionError("no network")

        monkeypatch.setattr(catalogue, "_http", boom)
        assert catalogue.load_models("openrouter") == []
        assert catalogue.load_models("deepseek") == []  # DeepSeek needs a key
        assert catalogue.load_models("openai", "sk") == []  # only OpenRouter and DeepSeek have lists

    def test_deepseek_model_list_uses_the_saved_key(self, monkeypatch):
        sent = []

        class R:
            status_code = 200

            def json(self):
                return {"data": [{"id": "deepseek-v4-pro"}, {"id": "deepseek-flash"}]}

        monkeypatch.setattr(catalogue, "_http", lambda method, url, **kw: sent.append((url, kw["headers"])) or R())
        assert catalogue.load_models("deepseek", "sk-d") == ["deepseek-flash", "deepseek-v4-pro"]
        assert sent == [("https://api.deepseek.com/models", {"Authorization": "Bearer sk-d"})]


# ---------------------------------------------------------------------------
# Forms
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestForms:
    def it(self, client_for, tenant_a):
        return verified_staff_client(client_for, tenant_a, "it@a.test", "it_admin")

    def test_model_pick_list_on_every_ai_form(self, client_for, tenant_a):
        client = self.it(client_for, tenant_a)
        for code in ("openai", "anthropic", "gemini", "deepseek", "openrouter"):
            page = client.get(f"/settings/integrations/add/{code}/").content.decode()
            assert 'list="suggest-model"' in page and '<datalist id="suggest-model">' in page, code
            for name in catalogue.get(code).config_fields[0].suggestions:
                assert f'<option value="{name}">' in page, (code, name)

    def test_deepseek_form_shows_the_notice_and_load_button(self, client_for, tenant_a):
        client = self.it(client_for, tenant_a)
        page = client.get("/settings/integrations/add/deepseek/").content.decode()
        assert "Please note:" in page and "servers in China" in page
        assert 'id="load-models"' in page and "Save the key first" in page
        conn = connect_ai("deepseek", "deepseek-flash")
        edit = client.get(f"/settings/integrations/{conn.pk}/edit/").content.decode()
        assert f"/settings/integrations/models/deepseek/?connection={conn.pk}" in edit and "Save the key first" not in edit
        openai = client.get("/settings/integrations/add/openai/").content.decode()
        assert "Please note:" not in openai and 'id="load-models"' not in openai

    def test_load_models_endpoint(self, client_for, tenant_a, monkeypatch):
        client = self.it(client_for, tenant_a)
        monkeypatch.setattr(catalogue, "load_models", lambda code, key="": ["a/one", "b/two"] if code == "openrouter" else [key])
        assert client.get("/settings/integrations/models/openrouter/").json()["models"] == ["a/one", "b/two"]
        assert client.get("/settings/integrations/models/openai/").status_code == 404
        assert client.get("/settings/integrations/models/nothing/").status_code == 404
        conn = connect_ai("deepseek", "deepseek-flash")
        assert client.get(f"/settings/integrations/models/deepseek/?connection={conn.pk}").json()["models"] == [KEY]  # the saved key
        assert client.get("/settings/integrations/models/deepseek/?connection=abc").json()["models"] == [""]
        other = connect_ai("openai", "gpt-5.4-mini")
        assert client.get(f"/settings/integrations/models/deepseek/?connection={other.pk}").json()["models"] == [""]  # not a DeepSeek key
        owner = verified_staff_client(client_for, tenant_a, "owner@a.test", "business_owner")
        assert owner.get("/settings/integrations/models/openrouter/").status_code == 403

    def test_saving_a_deepseek_connection(self, client_for, tenant_a):
        client = self.it(client_for, tenant_a)
        response = client.post("/settings/integrations/add/deepseek/",
                               {"label": "DeepSeek", "config__model": "deepseek-v4-pro", "secret__api_key": "sk-deepseek-secret"})
        assert response.status_code == 302
        with schema_context("tenant_a"):
            conn = Connection.objects.get(provider="deepseek")
            assert conn.config == {"model": "deepseek-v4-pro"} and conn.category == "ai"
        assert "sk-deepseek-secret" not in client.get("/settings/integrations/").content.decode()


# ---------------------------------------------------------------------------
# The AI order
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestOrder:
    def test_own_keys_oldest_first_and_backups_last(self, tenant_a):
        a = connect_ai("anthropic")
        b = connect_ai("openai", "gpt-5.4-mini")
        with schema_context("tenant_a"):
            Connection.objects.filter(pk=a.pk).update(is_backup=True)
        assert keys() == [f"own:{b.uid}", f"own:{a.uid}"]

    def test_saved_order_wins_and_new_keys_follow(self, tenant_a, monkeypatch):
        a, b = connect_ai("anthropic"), connect_ai("openai", "gpt-5.4-mini")
        item = fake_platform(monkeypatch)
        settings(order=[item["key"], "own:nonsense", f"own:{b.uid}", item["key"], 7])
        assert keys() == [item["key"], f"own:{b.uid}", f"own:{a.uid}"]

    def test_chosen_connection_goes_first_while_no_order_is_saved(self, tenant_a):
        a, b = connect_ai("anthropic"), connect_ai("openai", "gpt-5.4-mini")
        settings(connection_id=b.pk)
        assert keys() == [f"own:{b.uid}", f"own:{a.uid}"]
        settings(order=[f"own:{a.uid}"])
        assert keys() == [f"own:{a.uid}", f"own:{b.uid}"]

    def test_disabled_and_unsupported_keys_are_left_out(self, tenant_a, monkeypatch):
        a = connect_ai("anthropic")
        with schema_context("tenant_a"):
            Connection.objects.filter(pk=a.pk).update(status=Connection.Status.DISABLED)
        with schema_context("tenant_a"):
            Connection.objects.create(provider="ollama", category="ai", label="Local")  # not able to answer customers
        monkeypatch.setattr(sharing, "platform_sources", lambda: [{"key": "platform:x", "provider": "ollama", "read_key": lambda: "k"},
                                                                  {"key": "", "provider": "openai", "read_key": lambda: "k"},
                                                                  {"key": "platform:y", "provider": "openai", "read_key": "not callable"}],
                            raising=False)
        assert keys() == []

    def test_a_broken_platform_list_does_not_stop_own_keys(self, tenant_a, monkeypatch):
        a = connect_ai("anthropic")

        def broken():
            raise RuntimeError("database trouble")

        monkeypatch.setattr(sharing, "platform_sources", broken, raising=False)
        assert keys() == [f"own:{a.uid}"]

    def test_limits_by_payer(self, tenant_a, monkeypatch):
        own = connect_ai("anthropic")
        item = fake_platform(monkeypatch, allowance=D("5.00"))
        with schema_context("tenant_a"):
            AIRun.objects.create(provider="anthropic", model="m", result="answered", cost=D("20.00"), paid_by="business")
            AIRun.objects.create(provider="deepseek", model="m", result="answered", cost=D("3.00"), paid_by="platform")
            assert agent.spent_this_month() == D("20.00") and agent.spent_this_month(agent.PLATFORM) == D("3.00")
            assert [s.key for s in agent.usable_sources()] == [item["key"]]  # own keys are over the NZ$20 limit
            monkeypatch.setattr(sharing, "platform_allowance", lambda grant_id: D("0"), raising=False)
            assert agent.usable_sources() == []
            AISettings.objects.update_or_create(pk=1, defaults={"monthly_limit": D("50")})
            assert [s.key for s in agent.usable_sources()] == [f"own:{own.uid}"]

    def test_unknown_allowance_means_do_not_spend(self, tenant_a, monkeypatch):
        fake_platform(monkeypatch)

        def broken(grant_id):
            raise RuntimeError("cannot check")

        monkeypatch.setattr(sharing, "platform_allowance", broken, raising=False)
        with schema_context("tenant_a"):
            assert agent.platform_allowance("x") == D("0") and agent.usable_sources() == []


# ---------------------------------------------------------------------------
# Fallback in the WhatsApp AI and the website AI
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestFallback:
    def test_next_key_answers_when_the_first_fails(self, shop_ai, client, monkeypatch):
        second = connect_ai("deepseek", "deepseek-flash")
        ai = Script(monkeypatch, [providers.AIError("Anthropic Claude says: too many requests or no credit left."), text("Namaste!")])
        shop_ai(client, "Hello", 1)
        assert [a["provider"] for a in ai.asked] == ["anthropic", "deepseek"]
        assert ai.asked[1]["key"] == KEY and ai.asked[1]["model"] == "deepseek-flash"
        run = runs()[-1]
        assert run.result == "answered" and (run.provider, run.model, run.paid_by) == ("deepseek", "deepseek-flash", "business")
        assert run.source_label == second.label
        assert run.note.startswith("Used deepseek key after anthropic key failed: Anthropic Claude says: too many requests")

    def test_no_switch_after_tools_have_acted(self, shop_ai, client, monkeypatch):
        connect_ai("deepseek", "deepseek-flash")
        ai = Script(monkeypatch, [calls(("search_products", {"query": "goat"})), providers.AIError("timed out")])
        shop_ai(client, "1 kg goat", 1)  # Script raises if a third call (the next key) is made
        assert len(ai.asked) == 2 and runs()[-1].result == "failed" and runs()[-1].note == "timed out"
        assert chat().handed_over_at is not None

    def test_every_key_fails(self, shop_ai, client, monkeypatch):
        connect_ai("deepseek", "deepseek-flash")
        Script(monkeypatch, [providers.AIError("first down"), providers.AIError("second down")])
        shop_ai(client, "Hello", 1)
        run = runs()[-1]
        assert run.result == "failed" and run.note == "second down" and chat().handed_over_at is not None

    def test_platform_key_is_used_and_recorded(self, shop_ai, client, monkeypatch):
        item = fake_platform(monkeypatch, key="sk-platform-secret")
        settings(order=[item["key"]])
        ai = Script(monkeypatch, [Reply("Hi from the platform", [], 100, 10, None, D("0.002"))])
        shop_ai(client, "Hello", 1)
        assert ai.asked[0]["provider"] == "deepseek" and ai.asked[0]["key"] == "sk-platform-secret"
        run = runs()[-1]
        assert (run.paid_by, run.grant_id, run.source_label) == ("platform", item["grant_id"], "Platform DeepSeek")
        with schema_context("tenant_a"):
            assert run.cost == agent.cost_of("deepseek-flash", 0, 0, AISettings.objects.get(), reported_usd=D("0.002"))
            assert agent.spent_this_month() == D("0") and agent.spent_this_month(agent.PLATFORM) == run.cost
        assert "sk-platform-secret" not in str(run.note) + str(run.steps)

    def test_platform_key_when_own_limit_is_reached(self, shop_ai, client, monkeypatch):
        fake_platform(monkeypatch, allowance=D("1.00"))
        settings(monthly_limit=D("0"))
        ai = Script(monkeypatch, [text("Answered on the platform's key")])
        shop_ai(client, "Hello", 1)
        assert ai.asked[0]["provider"] == "deepseek" and runs()[-1].paid_by == "platform"

    def test_no_usable_key_hands_over(self, shop_ai, client, monkeypatch):
        fake_platform(monkeypatch, allowance=D("0"))
        settings(monthly_limit=D("0"))
        Script(monkeypatch, [])
        shop_ai(client, "Hello", 1)
        assert chat().handover_reason == "Monthly AI limit reached"

    def test_website_text_uses_the_next_key(self, tenant_a, client_for, monkeypatch):
        connect_ai()
        connect_ai("openrouter", "openrouter/auto")
        Script(monkeypatch, [providers.AIError("Anthropic Claude refused the API key."),
                             Reply("Fresh halal goat every day", [], 50, 8, None, D("0.0001"))])
        editor = verified_staff_client(client_for, tenant_a, "web@a.test", "business_owner")
        from apps.website import ai as website_ai

        with schema_context("tenant_a"):
            assert website_ai.generate("hero_heading") == "Fresh halal goat every day"
            run = AIRun.objects.latest("id")
            assert (run.provider, run.paid_by, run.result) == ("openrouter", "business", "answered")
            assert "Used openrouter key after anthropic key failed" in run.note and run.cost > 0
        assert editor  # the page user exists; generate() is the shared path for the website editor


# ---------------------------------------------------------------------------
# The AI order panel
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestOrderPanel:
    def test_panel_lists_keys_with_who_pays(self, client_for, tenant_a, monkeypatch):
        a = connect_ai("anthropic")
        item = fake_platform(monkeypatch)
        page = verified_staff_client(client_for, tenant_a, "it@a.test", "it_admin").get("/settings/integrations/").content.decode()
        assert 'id="ai-order"' in page and f'data-key="own:{a.uid}"' in page and f'data-key="{item["key"]}"' in page
        assert "Paid by: this business" in page and "Paid by: the platform" in page and 'draggable="true"' in page
        assert "Save order" in page and "sk-platform" not in page

    def test_save_order(self, client_for, tenant_a, monkeypatch):
        a, b = connect_ai("anthropic"), connect_ai("openai", "gpt-5.4-mini")
        item = fake_platform(monkeypatch)
        client = verified_staff_client(client_for, tenant_a, "it@a.test", "it_admin")
        response = client.post("/settings/integrations/ai-order/", {"order": [item["key"], f"own:{b.uid}", "own:forged", item["key"]]})
        assert response.status_code == 302
        with schema_context("tenant_a"):
            assert AISettings.objects.get().order == [item["key"], f"own:{b.uid}", f"own:{a.uid}"]
            event = AuditEvent.objects.filter(action="ai.order_change").latest("id")
            assert event.changes["order"][1] == [item["key"], f"own:{b.uid}", f"own:{a.uid}"]
        assert keys()[0] == item["key"]

    def test_empty_order_changes_nothing(self, client_for, tenant_a):
        connect_ai("anthropic")
        settings(order=["own:keep"])
        client = verified_staff_client(client_for, tenant_a, "it@a.test", "it_admin")
        client.post("/settings/integrations/ai-order/", {"order": ["own:forged"]})
        with schema_context("tenant_a"):
            assert AISettings.objects.get().order == ["own:keep"]

    def test_needs_permission_post_and_csrf(self, client_for, tenant_a):
        connect_ai("anthropic")
        owner = verified_staff_client(client_for, tenant_a, "owner@a.test", "business_owner")
        assert owner.post("/settings/integrations/ai-order/", {"order": ["x"]}).status_code == 403
        it = verified_staff_client(client_for, tenant_a, "it@a.test", "it_admin")
        assert it.get("/settings/integrations/ai-order/").status_code == 405
        it.handler.enforce_csrf_checks = True
        assert it.post("/settings/integrations/ai-order/", {"order": ["x"]}).status_code == 403

    def test_without_the_ai_module(self, client_for, tenant_a):
        from apps.licensing.services import set_module_enabled

        connect_ai("anthropic")
        client = verified_staff_client(client_for, tenant_a, "it@a.test", "it_admin")
        set_module_enabled(tenant_a, "ai", False)
        try:
            assert 'id="ai-order"' not in client.get("/settings/integrations/").content.decode()
            assert client.post("/settings/integrations/ai-order/", {"order": ["x"]}).status_code == 403
        finally:
            set_module_enabled(tenant_a, "ai", True)

    def test_not_on_the_platform_site(self, verified_admin_client, public_tenant):
        page = verified_admin_client(public_tenant).get("/settings/integrations/").content.decode()
        assert 'id="ai-order"' not in page
