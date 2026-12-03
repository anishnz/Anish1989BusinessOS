"""
The public website (task 2.9): "/" on a business's address, plus robots.txt
and sitemap.xml. It uses no cookies and no sessions, and loads no scripts
(except the FarmConnect landing page's own small slider script).

The preview (/website/preview/) shows the saved draft to staff who may see
the website editor; the staff app shows it in a frame next to the fields.
"""
from __future__ import annotations

from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse
from django.template.loader import render_to_string
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_safe

from apps.rbac import policy

from . import content, page

CSP = "default-src 'self'; script-src 'none'; style-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
# The FarmConnect landing page adds only its own slider script and its own video (both from this site).
CSP_FARMCONNECT = CSP.replace("script-src 'none'", "script-src 'self'") + "; media-src 'self'"


def _render(texts: dict, url: str, **extra) -> tuple[str, str]:
    """The page and its CSP: the FarmConnect landing page when that module is on, otherwise the one-page site."""
    data = {**page.build(texts, url=url), **extra}
    if page.farmconnect_on():
        return render_to_string("website/farmconnect.html", page.farmconnect_page(data)), CSP_FARMCONNECT
    return render_to_string("website/site.html", data), CSP


def _main_url(request, path: str = "/") -> str:
    from apps.health.services import current_tenant
    from apps.tenants.domains import main_address, site_url

    tenant = current_tenant()
    host = main_address(tenant) if tenant else ""
    return site_url(host, request, path) if host else ""


def _require_site() -> None:
    if not policy.module_enabled("websites"):  # (the platform site has no website routes at all)
        raise Http404("No website here.")


@require_safe
def home(request):
    _require_site()
    html, csp = _render(content.live_content(), _main_url(request))  # no request: no cookies, no user
    response = HttpResponse(html)
    response["Content-Security-Policy"] = csp
    response["Cache-Control"] = "public, max-age=300"
    return response


@never_cache
@xframe_options_sameorigin
@require_safe
def preview(request):
    _require_site()
    user = request.user
    if not (user.is_authenticated and policy.has_perm(user, "websites.view")):
        raise PermissionDenied
    html, csp = _render(content.draft_content(), _main_url(request), preview=True)
    response = HttpResponse(html)
    response["Content-Security-Policy"] = csp.replace("frame-ancestors 'none'", "frame-ancestors 'self'")
    return response


@require_safe
def robots(request):
    _require_site()
    body = f"User-agent: *\nAllow: /\nDisallow: /admin/\nDisallow: /app/\nDisallow: /api/\nSitemap: {_main_url(request, '/sitemap.xml')}\n"
    return HttpResponse(body, content_type="text/plain")


@require_safe
def sitemap(request):
    _require_site()
    version = content.live()
    lastmod = f"<lastmod>{timezone.localtime(version.published_at):%Y-%m-%d}</lastmod>" if version else ""  # the business's date, not UTC
    from apps.events.services import form_available

    extra = f"<url><loc>{_main_url(request, '/enquiry/')}</loc></url>" if form_available() else ""
    body = ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            f"<url><loc>{_main_url(request)}</loc>{lastmod}</url>{extra}</urlset>\n")
    return HttpResponse(body, content_type="application/xml")
