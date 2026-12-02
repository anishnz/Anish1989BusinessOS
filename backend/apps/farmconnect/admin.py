"""Admin pages (task F.1): colleges and FarmConnect settings. Students are handled in the staff app (/app/students)."""
from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.urls import reverse

from apps.core.business import BusinessOnlyAdminMixin

from . import services


class _EditAdds:
    """FarmConnect has no "create" action: FarmConnect – Edit may also add colleges, regions and routes (task F.3)."""

    def has_add_permission(self, request, *args):
        opts = self.model._meta
        return super().has_add_permission(request, *args) or (
            self.has_module_permission(request) and request.user.has_perm(f"{opts.app_label}.change_{opts.model_name}"))

from .models import Booking, College, DriverProfile, Farm, FarmConnectSettings, Job, Region, Route, Trip, Vehicle


@admin.register(College)
class CollegeAdmin(_EditAdds, BusinessOnlyAdminMixin, admin.ModelAdmin):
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


@admin.register(Region)
class RegionAdmin(_EditAdds, BusinessOnlyAdminMixin, admin.ModelAdmin):
    """Task F.2: work regions students can prefer (F.3 adds farms and jobs to them)."""

    list_display = ["name", "active", "work_region", "sort_order"]
    list_editable = ["active", "work_region", "sort_order"]
    list_filter = ["active", "work_region"]
    search_fields = ["name"]

    def has_delete_permission(self, request, obj=None):
        return False  # switch a region off instead: students point to it


@admin.register(Route)
class RouteAdmin(_EditAdds, BusinessOnlyAdminMixin, admin.ModelAdmin):
    """Task F.3: trip routes between regions (carpools use them in F.5)."""

    list_display = ["__str__", "active", "sort_order"]
    list_editable = ["active", "sort_order"]
    list_filter = ["active"]

    def has_delete_permission(self, request, obj=None):
        return False  # switch a route off instead


class _ReadOnly(BusinessOnlyAdminMixin, admin.ModelAdmin):
    """Task F.3: farms and jobs are kept in the staff app (/app/farms, /app/farm-jobs); here they are a read-only list."""

    def has_add_permission(self, request, *args):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Farm)
class FarmAdmin(_ReadOnly):
    list_display = ["name", "category", "region", "status"]
    list_filter = ["status", "category", "region"]
    search_fields = ["name", "business_name"]


@admin.register(Job)
class JobAdmin(_ReadOnly):
    list_display = ["title", "farm", "work_type", "start_date", "end_date", "status"]
    list_filter = ["status", "work_type"]
    search_fields = ["title", "farm__name"]


@admin.register(DriverProfile)
class DriverAdmin(_ReadOnly):
    """Task F.4: drivers are checked in the staff app (/app/drivers). No licence numbers here."""

    list_display = ["__str__", "status", "licence_number_hint", "licence_expires", "updated_at"]
    list_filter = ["status"]
    fields = ["student", "status", "licence_number_hint", "licence_expires", "reason", "reviewed_at"]


@admin.register(Vehicle)
class VehicleAdmin(_ReadOnly):
    """Task F.4: no number plates here (only the last two characters)."""

    list_display = ["__str__", "driver", "registration_hint", "passenger_seats", "rego_expires", "wof_expires", "status"]
    list_filter = ["status"]
    fields = ["driver", "make", "model", "year", "colour", "registration_hint", "passenger_seats", "rego_expires", "wof_expires",
              "insured", "status", "reason", "reviewed_at"]


@admin.register(Trip)
class TripAdmin(_ReadOnly):
    """Task F.5: rides are offered and run in the staff app (/app/trips). No phone numbers or plates here."""

    list_display = ["__str__", "driver", "origin", "destination", "departs_at", "seats_offered", "share_per_seat", "status"]
    list_filter = ["status", "origin", "destination"]
    fields = ["driver", "vehicle", "origin", "destination", "pickup", "dropoff", "departs_at", "returns_at", "seats_offered",
              "share_per_seat", "job", "notes", "status", "cancel_reason", "published_at", "cancelled_at", "completed_at"]


@admin.register(Booking)
class BookingAdmin(_ReadOnly):
    list_display = ["__str__", "trip", "passenger", "seats", "status", "payment_status", "requested_at"]
    list_filter = ["status", "payment_status"]
    fields = ["trip", "passenger", "seats", "status", "share_per_seat", "total", "payment_status", "payment_method",
              "requested_at", "decided_at", "cancelled_at", "cancelled_by", "cancel_reason", "late_cancel", "completed_at"]
