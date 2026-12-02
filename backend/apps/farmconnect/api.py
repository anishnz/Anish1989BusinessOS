"""
FarmConnect API, task F.1 (/api/farmconnect/).

Public (no login, rate-limited):
  GET  colleges/                       active colleges for the sign-up form
  GET  sign-up/                        is sign-up open, and the welcome text
  POST sign-up/                        make an account; the same answer whether or not the email has one
  POST verify-email/                   {"token"} from the email link
  GET  profiles/<username>/            public: username and verified badge only

The student (logged in, own records only; the module must be on):
  GET/PATCH me/                        own profile and documents (no file contents)
  POST me/resend-verification/
  POST me/documents/                   multipart: file (PDF, JPG or PNG, up to 5 MB)
  GET  me/documents/<id>/file/         download own file
  DELETE me/documents/<id>/            take back a document still being checked
  POST me/close/                       {"confirm": "CLOSE"}

Staff (module farmconnect):
  GET  students/                       queue (status, q)                        farmconnect.view
  GET  students/<id>/                  one student with documents               farmconnect.view
  POST students/<id>/account/          {"action": reject|suspend|reinstate, "reason"}   farmconnect.edit
  GET  documents/<id>/file/            look at a file (audited)                farmconnect.approve
  POST documents/<id>/decision/        {"approve", "reason", "expires_on"}     farmconnect.approve
"""
from __future__ import annotations

from django.core.cache import cache
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import connection
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.csrf import csrf_protect
from django.utils.decorators import method_decorator
from rest_framework import serializers, status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.security import client_ip
from apps.audit.services import audit
from apps.core.apihelpers import Pages
from apps.rbac.permissions import ModulePermission

from . import files, services
from .models import College, StudentDocument, StudentProfile

S = StudentProfile.Status
SIGN_UPS_PER_HOUR = 5


def _error(exc: DjangoValidationError, code=status.HTTP_400_BAD_REQUEST) -> Response:
    if hasattr(exc, "message_dict"):
        fields = {k: " ".join(v) for k, v in exc.message_dict.items()}
        return Response({"detail": " ".join(fields.values()), "fields": fields}, status=code)
    return Response({"detail": " ".join(exc.messages)}, status=code)


def _closed() -> Response:
    return Response({"detail": "FarmConnect is not available here."}, status=status.HTTP_404_NOT_FOUND)


def _limited(name: str, address: str | None, limit: int) -> bool:
    key = f"farmconnect:{name}:{connection.schema_name}:{address or '-'}"
    cache.add(key, 0, 3600)
    try:
        count = cache.incr(key)
    except ValueError:
        cache.add(key, 1, 3600)
        count = 1
    return count > limit


# ---------------------------------------------------------------------------
# What each person may see
# ---------------------------------------------------------------------------
class DocumentSerializer(serializers.ModelSerializer):
    kind_label = serializers.CharField(source="get_kind_display", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    has_file = serializers.SerializerMethodField()

    class Meta:
        model = StudentDocument
        fields = ["id", "kind", "kind_label", "status", "status_label", "original_name", "content_type", "size", "uploaded_at",
                  "expires_on", "reason", "reviewed_at", "has_file"]

    def get_has_file(self, obj):
        return obj.file_deleted_at is None


class StaffDocumentSerializer(DocumentSerializer):
    class Meta(DocumentSerializer.Meta):
        fields = DocumentSerializer.Meta.fields + ["reviewed_by_email", "sha256"]


class OwnProfileSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    email = serializers.CharField(source="user.email", read_only=True)
    college_name = serializers.CharField(source="college.name", read_only=True, default="")
    documents = serializers.SerializerMethodField()

    class Meta:
        model = StudentProfile
        fields = ["id", "status", "status_label", "status_reason", "public_username", "student_code", "email", "first_name", "middle_name",
                  "last_name", "nz_mobile", "whatsapp", "telegram", "college", "college_name", "course", "study_ends",
                  "email_verified_at", "verified_at", "created_at", "documents"]

    def get_documents(self, obj):
        return DocumentSerializer(obj.documents.exclude(status=StudentDocument.Status.REPLACED), many=True).data


class StaffRowSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    name = serializers.CharField(source="full_name", read_only=True)
    college_name = serializers.CharField(source="college.name", read_only=True, default="")
    waiting = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = StudentProfile
        fields = ["id", "status", "status_label", "public_username", "student_code", "name", "college_name", "created_at", "waiting"]


class StaffProfileSerializer(OwnProfileSerializer):
    def get_documents(self, obj):
        return StaffDocumentSerializer(obj.documents.all(), many=True).data

    class Meta(OwnProfileSerializer.Meta):
        fields = OwnProfileSerializer.Meta.fields + ["verified_by_email", "declared_nepali_student", "terms_accepted_at", "closed_at"]


def _file_response(document: StudentDocument) -> HttpResponse:
    try:
        data = files.read(document)
    except FileNotFoundError:
        return Response({"detail": "The file is no longer kept."}, status=status.HTTP_404_NOT_FOUND)
    response = HttpResponse(data, content_type=document.content_type)
    # Shown in the browser's own viewer, never run as a page of this site
    response["Content-Disposition"] = f'inline; filename="{document.pk}.{document.content_type.split("/")[-1]}"'
    response["X-Content-Type-Options"] = "nosniff"
    response["Content-Security-Policy"] = "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; sandbox"
    response["Cache-Control"] = "private, no-store"
    return response


# ---------------------------------------------------------------------------
# Public
# ---------------------------------------------------------------------------
class Colleges(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        if not services.module_on():
            return _closed()
        return Response([{"id": c.id, "name": c.name, "city": c.city} for c in College.objects.filter(is_active=True)])


@method_decorator(csrf_protect, name="dispatch")
class SignUp(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        if not services.module_on():
            return _closed()
        s = services.current_settings()
        return Response({"open": s.sign_up_open, "welcome_text": s.welcome_text})

    def post(self, request):
        if not services.module_on():
            return _closed()
        if request.data.get("website"):  # hidden field: robots fill it in
            return Response({"detail": "Check your email to finish signing up."}, status=status.HTTP_201_CREATED)
        if _limited("signup", client_ip(request._request), SIGN_UPS_PER_HOUR):
            return Response({"detail": "Too many sign-ups from this connection. Try again in an hour."}, status=status.HTTP_429_TOO_MANY_REQUESTS)
        try:
            services.register(request.data)
        except DjangoValidationError as exc:
            return _error(exc)
        return Response({"detail": "Check your email to finish signing up."}, status=status.HTTP_201_CREATED)


@method_decorator(csrf_protect, name="dispatch")
class VerifyEmail(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        if not services.module_on():
            return _closed()
        if _limited("verify", client_ip(request._request), 30):
            return Response({"detail": "Too many tries. Try again in an hour."}, status=status.HTTP_429_TOO_MANY_REQUESTS)
        try:
            profile = services.verify_email(str(request.data.get("token") or ""))
        except DjangoValidationError as exc:
            return _error(exc)
        return Response({"detail": "Your email is checked. Log in to upload your student ID.", "public_username": profile.public_username})


class PublicProfile(APIView):
    permission_classes = [AllowAny]

    def get(self, request, username):
        if not services.module_on():
            return _closed()
        profile = StudentProfile.objects.filter(public_username=username).exclude(status=S.CLOSED).first()
        if profile is None:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response({"public_username": profile.public_username, "verified": profile.status == S.APPROVED})


# ---------------------------------------------------------------------------
# The student
# ---------------------------------------------------------------------------
class _Student(APIView):
    permission_classes = [IsAuthenticated]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        self.profile = services.profile_of(request.user)

    def gate(self) -> Response | None:
        if not services.module_on():
            return _closed()
        if self.profile is None:  # a closed account cannot log in (the login is switched off)
            return Response({"detail": "This login has no student account."}, status=status.HTTP_403_FORBIDDEN)
        return None

    def own(self):
        return Response(OwnProfileSerializer(StudentProfile.objects.select_related("college", "user").get(pk=self.profile.pk)).data)


class Me(_Student):
    def get(self, request):
        return self.gate() or self.own()

    def patch(self, request):
        if (stop := self.gate()):
            return stop
        try:
            services.update_profile(self.profile, request.data, actor=request.user)
        except DjangoValidationError as exc:
            return _error(exc)
        return self.own()


class Resend(_Student):
    def post(self, request):
        if (stop := self.gate()):
            return stop
        if _limited("resend", str(self.profile.pk), 3):
            return Response({"detail": "We already sent 3 emails this hour. Check your spam folder."}, status=status.HTTP_429_TOO_MANY_REQUESTS)
        if not services.resend_verification(self.profile):
            return Response({"detail": "Your email is already checked."}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"detail": "We sent the email again."})


class MyDocuments(_Student):
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        if (stop := self.gate()):
            return stop
        if _limited("upload", str(self.profile.pk), 10):
            return Response({"detail": "Too many uploads this hour. Try again later."}, status=status.HTTP_429_TOO_MANY_REQUESTS)
        try:
            services.upload_document(self.profile, request.FILES.get("file"), actor=request.user)
        except DjangoValidationError as exc:
            return _error(exc)
        return Response(OwnProfileSerializer(StudentProfile.objects.get(pk=self.profile.pk)).data, status=status.HTTP_201_CREATED)


class MyDocument(_Student):
    def get(self, request, pk):
        if (stop := self.gate()):
            return stop
        document = get_object_or_404(StudentDocument, pk=pk, student=self.profile)
        audit("farmconnect.document_view", target=document, actor=request.user, metadata={"by_owner": True})
        return _file_response(document)

    def delete(self, request, pk):
        if (stop := self.gate()):
            return stop
        document = get_object_or_404(StudentDocument, pk=pk, student=self.profile)
        try:
            services.delete_document(document, actor=request.user)
        except DjangoValidationError as exc:
            return _error(exc)
        return self.own()


class CloseMine(_Student):
    parser_classes = [JSONParser]

    def post(self, request):
        if (stop := self.gate()):
            return stop
        if request.data.get("confirm") != "CLOSE":
            return Response({"detail": "Type CLOSE to confirm."}, status=status.HTTP_400_BAD_REQUEST)
        services.close_account(self.profile, actor=request.user)
        from django.contrib.auth import logout

        logout(request._request)
        return Response({"detail": "Your account is closed and your documents are deleted."})


# ---------------------------------------------------------------------------
# Staff
# ---------------------------------------------------------------------------
class _Staff(APIView):
    permission_classes = [ModulePermission]
    permission_module = "farmconnect"


class Students(_Staff):
    def get(self, request):
        rows = StudentProfile.objects.select_related("college").annotate(
            waiting=Count("documents", filter=Q(documents__status=StudentDocument.Status.UNDER_REVIEW)))
        counts = {r["status"]: r["n"] for r in StudentProfile.objects.values("status").annotate(n=Count("pk")).order_by()}
        wanted = request.query_params.get("status") or ""
        if wanted:
            if wanted not in S.values:
                return Response({"detail": "Unknown status."}, status=status.HTTP_400_BAD_REQUEST)
            rows = rows.filter(status=wanted)
        q = (request.query_params.get("q") or "").strip()
        if q:
            rows = rows.filter(Q(public_username__icontains=q) | Q(student_code__iexact=q) | Q(first_name__icontains=q)
                               | Q(last_name__icontains=q) | Q(user__email__iexact=q))
        order = ["created_at"] if wanted == S.UNDER_REVIEW else ["-created_at"]  # the queue: oldest first
        pages = Pages()
        page = pages.paginate_queryset(rows.order_by(*order, "pk"), request, view=self)
        response = pages.get_paginated_response(StaffRowSerializer(page, many=True).data)
        response.data["counts"] = {s: counts.get(s, 0) for s in S.values}
        response.data["statuses"] = [{"value": v, "label": label} for v, label in S.choices]
        return response


class Student(_Staff):
    def get(self, request, pk):
        profile = get_object_or_404(StudentProfile.objects.select_related("college", "user"), pk=pk)
        audit("farmconnect.student_view", target=profile, actor=request.user)
        return Response(StaffProfileSerializer(profile).data)


class StudentAccount(_Staff):
    permission_actions = {"POST": "edit"}

    def post(self, request, pk):
        profile = get_object_or_404(StudentProfile, pk=pk)
        try:
            services.set_account(profile, str(request.data.get("action") or ""), reason=str(request.data.get("reason") or ""), actor=request.user)
        except DjangoValidationError as exc:
            return _error(exc)
        return Response(StaffProfileSerializer(StudentProfile.objects.select_related("college", "user").get(pk=pk)).data)


class DocumentFile(_Staff):
    permission_actions = {"GET": "approve"}

    def get(self, request, pk):
        document = get_object_or_404(StudentDocument, pk=pk)
        audit("farmconnect.document_view", target=document, actor=request.user, metadata={"by_owner": False})
        return _file_response(document)


class DocumentDecision(_Staff):
    permission_actions = {"POST": "approve"}

    def post(self, request, pk):
        document = get_object_or_404(StudentDocument, pk=pk)
        approve = request.data.get("approve")
        if not isinstance(approve, bool):
            return Response({"detail": "Say approve true or false."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            services.decide(document, approve, reason=str(request.data.get("reason") or ""), expires_on=request.data.get("expires_on"),
                            actor=request.user)
        except DjangoValidationError as exc:
            return _error(exc)
        return Response(StaffProfileSerializer(StudentProfile.objects.select_related("college", "user").get(pk=document.student_id)).data)


def portal_codes(user) -> list[str]:
    """Extra menu codes for /api/rbac/me/permissions/: "farmconnect.student" for a student with an open account."""
    if not services.module_on():
        return []
    profile = services.profile_of(user)
    return ["farmconnect.student"] if profile is not None and profile.status != S.CLOSED else []
