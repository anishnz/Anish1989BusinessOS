"""
Packages and quotes API (task 3.2).

GET    /api/events/quote-settings/              valid days and terms                          events.view
PUT    /api/events/quote-settings/              change them                                   events.configure
GET    /api/events/packages/                    all packages (?offered=1: only offered ones)  events.view
POST   /api/events/packages/                    add one                                       events.configure
PATCH  /api/events/packages/<id>/               change one                                    events.configure
DELETE /api/events/packages/<id>/               delete one no quote has used                  events.configure
GET    /api/events/enquiries/<id>/quotes/       the enquiry's quotes, every version           events.view
POST   /api/events/enquiries/<id>/quotes/       start a new quote (version 1, a draft)        events.create
POST   /api/events/enquiries/<id>/quotes/ai-draft/  {"revision": n}: AI fills the draft lines   events.create
GET    /api/events/quotes/<id>/                 one version with its lines and warnings       events.view
PUT    /api/events/quotes/<id>/                 save the draft (whole quote, with revision)   events.edit
(every quote row also carries public_url, the customer's link or null, and accepted_at / accepted_name, task 3.3)
DELETE /api/events/quotes/<id>/                 delete a draft                                events.delete
POST   /api/events/quotes/<id>/send/            mark as sent (locks it)                       events.edit
POST   /api/events/quotes/<id>/new-version/     a draft copy of the sent version              events.edit
POST   /api/events/quotes/<id>/cancel/          {"reason": "..."} cancel a sent quote         events.edit
"""
from django.core.exceptions import ValidationError as DjangoValidationError
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.rbac.permissions import ModulePermission

from . import quotes
from .api import _error
from .models import Enquiry, Package, Quote, QuoteLine


class _Base(APIView):
    permission_classes = [ModulePermission]
    permission_module = "events"


class PackageSerializer(serializers.ModelSerializer):
    class Meta:
        model = Package
        fields = ["id", "name", "description", "items", "price_per_guest", "min_guests", "is_active", "sort_order", "updated_at"]


class LineSerializer(serializers.ModelSerializer):
    unit_label = serializers.CharField(source="get_unit_display", read_only=True)

    class Meta:
        model = QuoteLine
        fields = ["id", "kind", "package", "name", "description", "quantity", "unit", "unit_label", "unit_price", "line_total"]


class QuoteRowSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    expired = serializers.SerializerMethodField()
    public_url = serializers.SerializerMethodField()

    class Meta:
        model = Quote
        fields = ["id", "label", "number", "version", "revision", "status", "status_label", "expired", "total", "valid_until",
                  "sent_at", "sent_by_email", "created_at", "updated_at", "public_url", "accepted_at", "accepted_name"]

    def get_expired(self, obj):
        from django.utils import timezone

        return obj.status == Quote.Status.SENT and obj.valid_until < timezone.localdate()

    def get_public_url(self, obj):
        """The customer's link (sent and accepted versions); null otherwise (task 3.3)."""
        return quotes.public_url(obj)


class QuoteSerializer(QuoteRowSerializer):
    lines = LineSerializer(many=True, read_only=True)
    warnings = serializers.SerializerMethodField()
    enquiry_name = serializers.CharField(source="enquiry.name", read_only=True)
    event_date = serializers.DateField(source="enquiry.event_date", read_only=True)
    has_draft = serializers.SerializerMethodField()

    class Meta(QuoteRowSerializer.Meta):
        fields = QuoteRowSerializer.Meta.fields + [
            "enquiry", "enquiry_name", "event_date", "revision", "guests", "notes", "terms", "discount_kind", "discount_value",
            "discount_reason", "subtotal", "discount_amount", "gst", "cancel_reason", "lines", "warnings", "has_draft"]

    def get_warnings(self, obj):
        return quotes.warnings(obj) if obj.status == Quote.Status.DRAFT else []

    def get_has_draft(self, obj):
        return Quote.objects.filter(number=obj.number, status=Quote.Status.DRAFT).exclude(pk=obj.pk).values_list("pk", flat=True).first()


def _quote(quote: Quote) -> dict:
    quote = Quote.objects.select_related("enquiry", "enquiry__customer").prefetch_related("lines__package").get(pk=quote.pk)
    return QuoteSerializer(quote).data


class Settings(_Base):
    permission_actions = {"GET": "view", "PUT": "configure"}

    def get(self, request):
        s = quotes.current_settings()
        return Response({"valid_days": s.valid_days, "terms": s.terms})

    def put(self, request):
        try:
            s = quotes.save_settings(request.data, actor=request.user)
        except DjangoValidationError as exc:
            return _error(exc)
        return Response({"valid_days": s.valid_days, "terms": s.terms})


class PackageList(_Base):
    permission_actions = {"GET": "view", "POST": "configure"}

    def get(self, request):
        rows = Package.objects.all()
        if request.query_params.get("offered"):
            rows = rows.filter(is_active=True)
        return Response(PackageSerializer(rows, many=True).data)

    def post(self, request):
        try:
            package = quotes.create_package(request.data, actor=request.user)
        except DjangoValidationError as exc:
            return _error(exc)
        return Response(PackageSerializer(package).data, status=status.HTTP_201_CREATED)


class PackageDetail(_Base):
    permission_actions = {"PATCH": "configure", "DELETE": "configure"}

    def patch(self, request, pk):
        package = get_object_or_404(Package, pk=pk)
        try:
            quotes.update_package(package, request.data, actor=request.user)
        except DjangoValidationError as exc:
            return _error(exc)
        return Response(PackageSerializer(package).data)

    def delete(self, request, pk):
        try:
            quotes.delete_package(get_object_or_404(Package, pk=pk), actor=request.user)
        except DjangoValidationError as exc:
            return _error(exc)
        return Response(status=status.HTTP_204_NO_CONTENT)


class EnquiryQuotes(_Base):
    def get(self, request, pk):
        enquiry = get_object_or_404(Enquiry, pk=pk)
        return Response(QuoteRowSerializer(enquiry.quotes.all(), many=True).data)

    def post(self, request, pk):
        enquiry = get_object_or_404(Enquiry, pk=pk)
        try:
            quote = quotes.create(enquiry, actor=request.user)
        except DjangoValidationError as exc:
            return _error(exc)
        return Response(_quote(quote), status=status.HTTP_201_CREATED)


class EnquiryAIDraft(_Base):
    """Task 3.4: the AI drafts the lines (a draft, never sent). The same permission as creating a quote."""

    def post(self, request, pk):
        from . import quote_ai

        enquiry = get_object_or_404(Enquiry, pk=pk)
        try:
            quote, notes = quote_ai.ai_draft(enquiry, actor=request.user, revision=request.data.get("revision"))
        except DjangoValidationError as exc:
            response = _error(exc)
            if "revision" in getattr(exc, "message_dict", {}):
                response.status_code = status.HTTP_409_CONFLICT
            return response
        return Response({**_quote(quote), "notes_for_staff": notes})


class QuoteDetail(_Base):
    def get(self, request, pk):
        return Response(_quote(get_object_or_404(Quote, pk=pk)))

    def put(self, request, pk):
        quote = get_object_or_404(Quote, pk=pk)
        try:
            quotes.save_draft(quote, request.data, actor=request.user)
        except DjangoValidationError as exc:
            response = _error(exc)
            if "revision" in getattr(exc, "message_dict", {}):
                response.status_code = status.HTTP_409_CONFLICT
            return response
        return Response(_quote(quote))

    def delete(self, request, pk):
        try:
            quotes.delete_draft(get_object_or_404(Quote, pk=pk), actor=request.user)
        except DjangoValidationError as exc:
            return _error(exc)
        return Response(status=status.HTTP_204_NO_CONTENT)


class _Action(_Base):
    permission_actions = {"POST": "edit"}

    def post(self, request, pk):
        quote = get_object_or_404(Quote, pk=pk)
        try:
            result = self.run(quote, request)
        except DjangoValidationError as exc:
            return _error(exc)
        return Response(_quote(result))


class QuoteSend(_Action):
    def run(self, quote, request):
        return quotes.mark_sent(quote, actor=request.user)


class QuoteNewVersion(_Action):
    def run(self, quote, request):
        return quotes.new_version(quote, actor=request.user)


class QuoteCancel(_Action):
    def run(self, quote, request):
        return quotes.cancel(quote, str(request.data.get("reason") or ""), actor=request.user)
