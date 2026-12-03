"""
The FarmConnect landing page (3 Dec 2026): a business with the FarmConnect module gets a landing page on "/" (slider, live
numbers, how it works, the walkthrough video with captions, features, safety, about, developer, footer). Other businesses
keep the one-page shop site. Counts only (no names), cached 10 minutes; published texts only; a strict CSP; no outside scripts.
"""
import re

import pytest
from django.contrib.staticfiles import finders
from django.core.cache import cache
from django_tenants.utils import schema_context

from apps.licensing import services as licensing
from apps.website import content, page, views
from tests.test_farmconnect_accounts import PNG, checker, emails, fc, private_media  # noqa: F401 (fixtures)
from tests.test_farmconnect_jobs import make_farm, make_job, region, student_in, verified  # noqa: F401 (fixtures)
from tests.test_farmconnect_trips import driver, offer, places  # noqa: F401 (fixtures)
from tests.test_fulfilment import shop  # noqa: F401 (fixture)
from tests.test_website import site  # noqa: F401 (fixture: tenant_a's shop site)

STRICT = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; "
          "form-action 'none'; media-src 'self'")
SAFETY = ("FarmConnect does not promise jobs, hours, pay or visa outcomes, does not handle money and does not guarantee rides. "
          "Check your own visa conditions with Immigration New Zealand. For danger, call 111.")


@pytest.fixture
def fcsite(fc, client_for):  # noqa: F811
    """tenant_b: FarmConnect and the website module switched on; an anonymous visitor."""
    licensing.set_entitlements(fc, licensing.active_modules(fc) - licensing.CORE_MODULES | {"websites"})
    licensing.set_module_enabled(fc, "websites", True)
    cache.clear()
    yield client_for(fc)
    cache.clear()


def static(name: str) -> str:
    """A regex for a static file's address, with or without the hash collectstatic adds."""
    stem, ext = name.rsplit(".", 1)
    return "/static/" + re.escape(stem) + r"(?:\.[0-9a-f]{12})?\." + ext


def has(html: str, name: str) -> bool:
    return re.search(static(name), html) is not None


def get(client, path="/"):
    response = client.get(path)
    assert response.status_code == 200, response.status_code
    return response, response.content.decode()


def stats(html) -> dict:
    return {label: int(n) for n, label in re.findall(r'class="stat-n">(\d+)</span><span class="stat-l">([^<]+)</span>', html)}


def publish(schema, **texts):
    with schema_context(schema):
        content.save_draft({**content.draft_content(), **texts})
        return content.publish()


@pytest.mark.django_db
class TestLandingPage:
    def test_every_section_in_order_for_an_anonymous_visitor(self, fcsite):
        response, html = get(fcsite)
        assert not response.cookies  # no session, no CSRF cookie
        assert has(html, "website/farmconnect.css") and not has(html, "website/site.css")
        order = ['class="top"', "data-slider", 'id="how"', 'id="video"', 'id="features"', 'id="safety"', 'id="about"', 'class="dev"',
                 'class="foot"']
        where = [html.index(marker) for marker in order]
        assert where == sorted(where)
        assert 'class="nav-small"' in html and "<summary>" in html  # the phone menu
        for link in ("#how", "#features", "#rides", "#video", "#safety", "#about"):
            assert f'href="{link}"' in html and f'id="{link[1:]}"' in html
        assert SAFETY in html and 'href="#privacy"' in html and 'id="privacy"' in html
        assert "Built by Anish Shrestha" in html and page.DEVELOPER["title"] in html and "one system for many small businesses" in html
        assert "It is part of Anish1989 Business OS." in html
        assert len(re.findall(r'<li class="step">', html)) == 4

    def test_slider_has_accessible_controls_and_join_and_log_in(self, fcsite):
        html = get(fcsite)[1]
        assert html.count('role="group" aria-roledescription="slide"') == 4 and 'aria-roledescription="carousel"' in html
        assert "data-prev" in html and "Previous slide" in html and "data-next" in html and "Next slide" in html
        assert 'data-toggle aria-controls="slides">Pause</button>' in html
        assert html.count('class="dot"') == 4 and 'aria-label="Show slide 1: ' in html and 'aria-label="Show slide 4: Free for students"' in html
        assert html.count('href="/app/join"') >= 4 and html.count('href="/app/login"') >= 4
        assert html.count('<svg class="scene"') == 4 and 'class="scene" viewBox="0 0 480 320" aria-hidden="true"' in html
        assert "<h1>Find farm work. Share the ride.</h1>" in html  # the first slide uses the main heading (a default here)

    def test_video_with_poster_captions_and_a_text_summary(self, fcsite):
        html = get(fcsite)[1]
        assert re.search(r'<video controls preload="none"[^>]*poster="' + static("website/farmconnect/poster.jpg") + '"', html)
        assert re.search('<source src="' + static("website/farmconnect/farmconnect-walkthrough.mp4") + '" type="video/mp4">', html)
        assert re.search('<track kind="captions" src="' + static("website/farmconnect/captions.vtt") + '" srclang="en" label="English" default>', html)
        assert "Read the 11 steps instead" in html and len(re.findall(r"<li><strong>", html)) == 11

    def test_the_video_files_and_captions_are_shipped(self):
        for name in ("farmconnect-walkthrough.mp4", "poster.jpg", "captions.vtt"):
            assert finders.find(f"website/farmconnect/{name}"), name
        with open(finders.find("website/farmconnect/captions.vtt"), encoding="utf-8") as f:
            vtt = f.read()
        assert vtt.startswith("WEBVTT") and vtt.count(" --> ") == 13  # title, 11 steps, end
        assert "Step 11" in vtt and "00:01:06.000 --> 00:01:15.000" in vtt

    def test_csp_stays_strict_and_there_are_no_outside_scripts_or_inline_styles(self, fcsite):
        response, html = get(fcsite)
        assert response["Content-Security-Policy"] == STRICT == views.CSP_FARMCONNECT
        assert "unsafe" not in STRICT and "http" not in STRICT
        sources = re.findall(r"<script[^>]*\ssrc=\"([^\"]+)\"", html)
        assert len(sources) == 1 and re.fullmatch(static("website/farmconnect.js"), sources[0])
        inline = re.findall(r"<script(?![^>]*\ssrc=)([^>]*)>", html)
        assert inline == [' type="application/ld+json"']  # data only, never run
        assert "style=" not in html and "<style" not in html  # style-src 'self' blocks inline styles
        assert not re.search(r"\son[a-z]+=", html)  # no inline event handlers
        assert not re.search(r'src="(https?:)?//', html)  # nothing loaded from another site
        assert all(h.startswith("/static/") for h in re.findall(r'<link rel="stylesheet" href="([^"]+)"', html))

    def test_another_business_still_gets_the_shop_page(self, site):  # noqa: F811
        response, html = get(site)
        assert has(html, "website/site.css") and "farmconnect" not in html.lower() and "<script src" not in html
        assert response["Content-Security-Policy"] == views.CSP and "script-src 'none'" in views.CSP and "media-src" not in views.CSP

    def test_switching_farmconnect_off_brings_back_the_shop_page(self, fcsite, fc):  # noqa: F811
        licensing.set_module_enabled(fc, "farmconnect", False)
        response, html = get(fcsite)
        assert has(html, "website/site.css") and response["Content-Security-Policy"] == views.CSP

    def test_test_business_ribbon(self, fcsite, fc):  # noqa: F811
        type(fc).objects.filter(pk=fc.pk).update(is_test=True)
        assert "Test data: every name and number on this site is made up." in get(fcsite)[1]
        type(fc).objects.filter(pk=fc.pk).update(is_test=False)
        assert "Test data:" not in get(fcsite)[1]


@pytest.mark.django_db
class TestNumbers:
    def test_counts_only_never_names_and_zero_is_hidden(self, fcsite, driver, places):  # noqa: F811
        html = get(fcsite)[1]
        assert stats(html) == {"verified students": 1}  # Sita (the driver); no jobs, rides or seats yet: hidden
        cache.clear()
        make_job(make_farm(places["te_puke"]))
        offer(driver, places)  # 3 seats, in 3 days
        student_in("approved", "hari@example.com")
        student_in("under_review", "gita@example.com")  # not checked yet: not counted
        html = get(fcsite)[1]
        found = stats(html)
        assert found["verified students"] == 2 and found["farm jobs open now"] == 1 and found["upcoming rides"] == 1
        assert found.get("seats offered this month", 3) == 3  # (a ride 3 days ahead can fall in next month)
        for private in ("sita@example.com", "hari@example.com", "Gurung", "Kaimai Kiwifruit", "boss@farm.example.com", "07 000 0000",
                        "Library steps", "ABC 123", "abc 123"):
            assert private not in html

    def test_no_numbers_section_when_everything_is_zero(self, fcsite):
        html = get(fcsite)[1]
        assert 'class="stat-n"' not in html and "stats-h" not in html

    def test_numbers_are_cached_for_ten_minutes(self, fcsite, monkeypatch):
        saved = {}
        real_set = cache.set
        monkeypatch.setattr(cache, "set", lambda key, value, timeout=None: (saved.update({key: timeout}), real_set(key, value, timeout)))
        student_in("approved", "hari@example.com")
        assert stats(get(fcsite)[1]) == {"verified students": 1}
        assert list(saved.values()) == [600] and page.STATS_SECONDS == 600
        assert all(key.endswith(":tenant_b") for key in saved)  # one cache entry per business
        student_in("approved", "gita@example.com")
        assert stats(get(fcsite)[1]) == {"verified students": 1}  # still the cached number
        cache.clear()
        assert stats(get(fcsite)[1]) == {"verified students": 2}


@pytest.mark.django_db
class TestTexts:
    def test_defaults_before_anything_is_published(self, fcsite):
        html = get(fcsite)[1]
        with schema_context("tenant_b"):
            texts = content.defaults()
        assert f"<title>{texts['seo_title']}</title>" in html and "– farm jobs and shared rides" in texts["seo_title"]
        assert texts["hero_text"] in html
        assert "Order on WhatsApp" not in html and "Welcome to" not in html  # not the shop defaults

    def test_only_published_texts_show(self, fcsite):
        publish("tenant_b", hero_heading="Kiwifruit season is here", about_text="We meet every Sunday in Mt Roskill.",
                contact_text="Email the team any time.")
        with schema_context("tenant_b"):
            content.save_draft({**content.draft_content(), "hero_heading": "Draft only heading", "about_text": "Draft only about"})
        html = get(fcsite)[1]
        assert "<h1>Kiwifruit season is here</h1>" in html and "We meet every Sunday in Mt Roskill." in html
        assert "Email the team any time." in html
        assert "Draft only" not in html
        assert "free community for Nepali students in New Zealand" in html  # the fixed platform paragraph stays

    def test_the_default_about_text_is_not_repeated(self, fcsite):
        html = get(fcsite)[1]
        assert html.count("is a free community for Nepali students in New Zealand") == 1
