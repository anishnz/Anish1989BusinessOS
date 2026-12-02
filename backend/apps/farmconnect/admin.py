"""Admin pages (task F.1): colleges and FarmConnect settings. Students are handled in the staff app (/app/students)."""
from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.urls import reverse

from apps.core.business import BusinessOnlyAdminMixin

from . import services
from .models import College, FarmConnectSettings


@admin.register(College)
class CollegeAdmin(BusinessOnlyAdminMixin, admin.ModelAdmin):
    list_display = ["name", "city", "is_active"]
    list_filter = ["is_active"]
    search_fields = ["name", "city"]

    def has_delete_permission(self, request, obj=None):
        return False  # switch a college off instead: students point to it


@admin.register(FarmConnectSettings)
class FarmConnectSettingsAdmin(BusinessOnlyAdminMixin, admin.ModelAdmin):
    fields = ["sign_up_open", "welcome_text"]

    def has_add_permission(self, request, *args):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        if not self.has_view_or_change_permission(request):
            raise PermissionDenied
        return redirect(reverse("admin:farmconnect_farmconnectsettings_change", args=[services.current_settings().pk]))
