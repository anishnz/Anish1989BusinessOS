"""Template data for the platform-shared AI keys panel (vault/_platform_offers.html)."""
from django import template
from django.db import connection
from django_tenants.utils import get_public_schema_name

from apps.vault import sharing

register = template.Library()


@register.simple_tag
def platform_ai_panel():
    """On the platform site: the platform's AI keys (to share). On a business site: offered and accepted keys."""
    if connection.schema_name == get_public_schema_name():
        return {"platform": True, "keys": sharing.platform_ai_connections()}
    return {"platform": False, "offers": sharing.offers_for_business()}
