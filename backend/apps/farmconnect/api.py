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
        # Student ID only: licence photos (task F.4) belong to the driving page
        rows = obj.documents.filter(kind=StudentDocument.Kind.STUDENT_ID).exclude(status=StudentDocument.Status.REPLACED)
        return DocumentSerializer(rows, many=True).data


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
        return StaffDocumentSerializer(obj.documents.filter(kind=StudentDocument.Kind.STUDENT_ID), many=True).data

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
            waiting=Count("documents", filter=Q(documents__status=StudentDocument.Status.UNDER_REVIEW,
                                                documents__kind=StudentDocument.Kind.STUDENT_ID)))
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
    if profile is None or profile.status == S.CLOSED:
        return []
    from .models import DriverProfile  # task F.4: the menu shows driver pages to approved drivers

    approved = DriverProfile.objects.filter(student=profile, status=DriverProfile.Status.APPROVED).exists()
    return ["farmconnect.student", "farmconnect.driver"] if approved else ["farmconnect.student"]


# ---------------------------------------------------------------------------
# Task F.2: availability, preferences and hours
#
#   GET  regions/                          active regions (student or staff login)
#   GET/PATCH me/preferences/              preferred region, desired weekly hours, start date
#   GET/POST me/availability/              weekly slots, exceptions and the weekly total
#   PATCH/DELETE me/availability/<id>/
#   POST me/availability-exceptions/       PATCH/DELETE me/availability-exceptions/<id>/
#   GET  me/hours/                         scheduled and actual hours (entered by staff)
#   POST me/hours/<id>/flag/               {"note"}: tell staff an entry is wrong
#   GET  students/<id>/availability/       farmconnect.view
#   GET/POST students/<id>/hours/          farmconnect.view / farmconnect.edit
#   PATCH/DELETE hours/<id>/               farmconnect.edit (a change clears the flag)
# ---------------------------------------------------------------------------
from . import availability as av  # noqa: E402
from .models import Availability, AvailabilityException, Region, WorkHoursRecord  # noqa: E402


def _forbidden(message: str) -> Response:
    return Response({"detail": message}, status=status.HTTP_403_FORBIDDEN)


def _hm(value) -> str | None:
    return None if value is None else value.strftime("%H:%M")


def slot_data(slot: Availability) -> dict:
    return {"id": str(slot.pk), "weekday": slot.weekday, "weekday_name": av.WEEKDAYS[slot.weekday], "start_time": _hm(slot.start_time),
            "end_time": _hm(slot.end_time), "hours": av.hours_text(av.slot_hours(slot.start_time, slot.end_time)),
            "effective_from": slot.effective_from, "effective_until": slot.effective_until}


def exception_data(item: AvailabilityException) -> dict:
    return {"id": str(item.pk), "start_date": item.start_date, "end_date": item.end_date, "kind": item.kind, "kind_label": item.get_kind_display(),
            "start_time": _hm(item.start_time), "end_time": _hm(item.end_time), "reason": item.reason, "reason_label": item.get_reason_display(),
            "note": item.note}


def hours_data(record: WorkHoursRecord) -> dict:
    by = record.created_by
    return {"id": str(record.pk), "date": record.date, "scheduled_hours": av.hours_text(record.scheduled_hours),
            "actual_hours": av.hours_text(record.actual_hours), "note": record.note, "flagged": record.flagged, "flag_note": record.flag_note,
            "flagged_at": record.flagged_at, "created_by_name": (by.get_full_name() or by.email) if by else "", "updated_at": record.updated_at,
            "job": str(record.job_id) if record.job_id else None, "job_title": record.job.title if record.job_id else ""}


def preferences_data(profile: StudentProfile) -> dict:
    return {"preferred_region": profile.preferred_region_id, "preferred_region_name": profile.preferred_region.name if profile.preferred_region else "",
            "desired_weekly_hours": av.hours_text(profile.desired_weekly_hours), "available_from": profile.available_from}


def availability_data(profile: StudentProfile) -> dict:
    return {"slots": [slot_data(s) for s in profile.availability.all()],
            "exceptions": [exception_data(e) for e in profile.exceptions.all()],
            "weekly_hours": av.hours_text(av.weekly_hours(profile))}


def hours_page(profile: StudentProfile) -> dict:
    records, weeks = av.hours_history(profile)
    return {"records": [hours_data(r) for r in records], "weeks": weeks}


def _run(fn, *args, ok_status=status.HTTP_200_OK, **kwargs):
    """Call a service; turn its refusals into answers. Returns (result, None) or (None, Response)."""
    try:
        return fn(*args, **kwargs), None
    except PermissionError as exc:
        return None, _forbidden(str(exc))
    except DjangoValidationError as exc:
        return None, _error(exc)


class Regions(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not services.module_on():
            return _closed()
        from apps.rbac import policy

        if services.profile_of(request.user) is None and not policy.require(request.user, "farmconnect.view", request=request._request).allowed:
            return _forbidden("You do not have access to FarmConnect.")
        if request.query_params.get("all") == "1":  # task F.5: rides also start in places that are not work regions (e.g. Auckland)
            return Response([{"id": r.id, "name": r.name, "work_region": r.work_region} for r in Region.objects.filter(active=True)])
        return Response([{"id": r.id, "name": r.name} for r in Region.objects.filter(active=True, work_region=True)])


# Reading is open to the student's own account (a closed account cannot log in); changing needs a verified
# account, checked in the services (403 "Your account must be verified first.").
class MyPreferences(_Student):
    def get(self, request):
        return self.gate() or Response(preferences_data(StudentProfile.objects.select_related("preferred_region").get(pk=self.profile.pk)))

    def patch(self, request):
        if (stop := self.gate()):
            return stop
        _, stop = _run(av.update_preferences, self.profile, request.data, actor=request.user)
        return stop or self.get(request)


class MyAvailability(_Student):
    def get(self, request):
        return self.gate() or Response(availability_data(self.profile))

    def post(self, request):
        if (stop := self.gate()):
            return stop
        slot, stop = _run(av.add_slot, self.profile, request.data, actor=request.user)
        return stop or Response(slot_data(slot), status=status.HTTP_201_CREATED)


class MySlot(_Student):
    def patch(self, request, pk):
        if (stop := self.gate()):
            return stop
        slot = get_object_or_404(Availability, pk=pk, student=self.profile)
        slot, stop = _run(av.change_slot, slot, request.data, actor=request.user)
        return stop or Response(slot_data(slot))

    def delete(self, request, pk):
        if (stop := self.gate()):
            return stop
        slot = get_object_or_404(Availability, pk=pk, student=self.profile)
        _, stop = _run(av.delete_slot, slot, actor=request.user)
        return stop or Response(status=status.HTTP_204_NO_CONTENT)


class MyExceptions(_Student):
    def post(self, request):
        if (stop := self.gate()):
            return stop
        item, stop = _run(av.add_exception, self.profile, request.data, actor=request.user)
        return stop or Response(exception_data(item), status=status.HTTP_201_CREATED)


class MyException(_Student):
    def patch(self, request, pk):
        if (stop := self.gate()):
            return stop
        item = get_object_or_404(AvailabilityException, pk=pk, student=self.profile)
        item, stop = _run(av.change_exception, item, request.data, actor=request.user)
        return stop or Response(exception_data(item))

    def delete(self, request, pk):
        if (stop := self.gate()):
            return stop
        item = get_object_or_404(AvailabilityException, pk=pk, student=self.profile)
        _, stop = _run(av.delete_exception, item, actor=request.user)
        return stop or Response(status=status.HTTP_204_NO_CONTENT)


class MyHours(_Student):
    def get(self, request):
        return self.gate() or Response(hours_page(self.profile))


class FlagHours(_Student):
    def post(self, request, pk):
        if (stop := self.gate()):
            return stop
        record = get_object_or_404(WorkHoursRecord, pk=pk, student=self.profile)
        record, stop = _run(av.flag_hours, record, request.data.get("note"), actor=request.user)
        return stop or Response(hours_data(record))


class StudentAvailability(_Staff):
    def get(self, request, pk):
        profile = get_object_or_404(StudentProfile.objects.select_related("preferred_region"), pk=pk)
        return Response({"preferences": preferences_data(profile), **availability_data(profile)})


class StudentHours(_Staff):
    permission_actions = {"POST": "edit"}

    def get(self, request, pk):
        return Response(hours_page(get_object_or_404(StudentProfile, pk=pk)))

    def post(self, request, pk):
        profile = get_object_or_404(StudentProfile, pk=pk)
        record, stop = _run(av.add_hours, profile, request.data, actor=request.user)
        return stop or Response(hours_data(record), status=status.HTTP_201_CREATED)


class HoursRecord(_Staff):
    permission_actions = {"PATCH": "edit", "DELETE": "edit"}

    def patch(self, request, pk):
        record = get_object_or_404(WorkHoursRecord, pk=pk)
        record, stop = _run(av.change_hours, record, request.data, actor=request.user)
        return stop or Response(hours_data(record))

    def delete(self, request, pk):
        av.delete_hours(get_object_or_404(WorkHoursRecord, pk=pk), actor=request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Task F.3: farms, jobs and applications
#
# The student (logged in, email checked; jobs are never public):
#   GET  jobs/?q=&region=&work_type=&starts_after=&starts_before=&page=    open jobs, 20 a page
#   GET  jobs/<id>/                         one open job, with can_apply and why_not
#   POST jobs/<id>/apply/                   {"cover_note"}
#   GET  me/applications/                   POST me/applications/<id>/withdraw/
# Staff (farmconnect.view to read, farmconnect.edit to change):
#   GET/POST staff/farms/                   GET/PATCH staff/farms/<id>/
#   GET/POST staff/jobs/?status=&farm=&q=   GET/PATCH staff/jobs/<id>/   POST staff/jobs/<id>/publish/ | close/
#   GET  staff/applications/?job=&status=   GET staff/applications/<id>/   POST staff/applications/<id>/status/
# ---------------------------------------------------------------------------
import math  # noqa: E402

from . import jobs as jb  # noqa: E402
from .models import Farm, Job, JobApplication  # noqa: E402

JOBS_PER_PAGE = 20
NO_DATE = object()


def _person(user) -> str:
    return (user.get_full_name() or user.email) if user else ""


def _my_application(job: Job, profile: StudentProfile) -> dict | None:
    application = JobApplication.objects.filter(job=job, student=profile).order_by("-applied_at").first()
    if application is None:
        return None
    return {"id": str(application.pk), "status": application.status, "status_label": application.get_status_display()}


def job_card(job: Job, profile: StudentProfile | None = None) -> dict:
    data = {"id": str(job.pk), "title": job.title, "farm_name": job.farm.name, "region": job.farm.region_id, "region_name": job.farm.region.name,
            "work_type": job.work_type, "work_type_label": job.get_work_type_display(), "location": job.location, "start_date": job.start_date,
            "end_date": job.end_date, "application_deadline": job.application_deadline, "pay_text": job.pay_text,
            "workers_required": job.workers_required, "verified_only": job.verified_only}
    if profile is not None:
        data["my_application"] = _my_application(job, profile)
    return data


def job_detail(job: Job, profile: StudentProfile) -> dict:
    farm = job.farm
    reason = jb.why_not(profile, job)
    return {**job_card(job, profile), "description": job.description, "working_days": job.working_days, "working_hours": job.working_hours,
            "requirements": job.requirements, "transport_text": job.transport_text, "accommodation_text": job.accommodation_text,
            "version": job.version, "can_apply": not reason, "why_not": reason,
            # the farm's contact details are for staff only
            "farm": {"id": str(farm.pk), "name": farm.name, "category_label": farm.get_category_display(), "region_name": farm.region.name,
                     "website": farm.website, "about": farm.about, "transport_notes": farm.transport_notes,
                     "accommodation_notes": farm.accommodation_notes}}


def application_data(application: JobApplication) -> dict:
    job = application.job
    return {"id": str(application.pk), "job": str(job.pk), "job_title": application.job_title, "farm_name": job.farm.name,
            "start_date": job.start_date, "end_date": job.end_date, "status": application.status,
            "status_label": application.get_status_display(), "reason": application.reason, "applied_at": application.applied_at,
            "updated_at": application.updated_at, "can_withdraw": application.status in jb.WITHDRAWABLE}


def staff_application_data(application: JobApplication, *, events: bool = False) -> dict:
    student = application.student
    data = {**application_data(application),
            "student": {"id": str(student.pk), "public_username": student.public_username, "student_code": student.student_code,
                        "name": student.full_name, "status": student.status, "status_label": student.get_status_display()},
            "student_was_verified": application.student_was_verified, "cover_note": application.cover_note,
            "job_version": application.job_version, "decided_by_name": _person(application.decided_by), "decided_at": application.decided_at}
    if events:
        data["events"] = [{"from_status": e.from_status, "to_status": e.to_status, "actor_name": _person(e.actor), "note": e.note, "at": e.at}
                          for e in application.events.select_related("actor")]
    return data


def farm_data(farm: Farm) -> dict:
    today = timezone_today()
    return {"id": str(farm.pk), "name": farm.name, "business_name": farm.business_name, "nzbn": farm.nzbn, "category": farm.category,
            "category_label": farm.get_category_display(), "region": farm.region_id, "region_name": farm.region.name, "address": farm.address,
            "website": farm.website, "contact_person": farm.contact_person, "contact_phone": farm.contact_phone,
            "contact_email": farm.contact_email, "transport_notes": farm.transport_notes, "accommodation_notes": farm.accommodation_notes,
            "about": farm.about, "status": farm.status, "status_label": farm.get_status_display(), "job_count": farm.jobs.count(),
            "open_job_count": farm.jobs.filter(jb.open_q(today)).count(), "created_at": farm.created_at, "updated_at": farm.updated_at}


def staff_job_data(job: Job) -> dict:
    today = timezone_today()
    counts = {r["status"]: r["n"] for r in job.applications.values("status").annotate(n=Count("pk")).order_by()}
    return {**job_card(job), "farm": str(job.farm_id), "description": job.description, "working_days": job.working_days,
            "working_hours": job.working_hours, "requirements": job.requirements, "transport_text": job.transport_text,
            "accommodation_text": job.accommodation_text, "status": job.status, "status_label": job.get_status_display(),
            "version": job.version, "published_at": job.published_at, "closed_at": job.closed_at, "is_open": jb.is_open(job, today),
            "ended": job.end_date < today, "application_counts": counts,
            "accepted_count": counts.get(JobApplication.Status.ACCEPTED, 0) + counts.get(JobApplication.Status.COMPLETED, 0),
            "created_at": job.created_at, "updated_at": job.updated_at}


def timezone_today():
    from django.utils import timezone

    return timezone.localdate()


def _query_date(request, key: str):
    value = request.query_params.get(key)
    if not value:
        return None
    from datetime import date

    try:
        return date.fromisoformat(value)
    except ValueError:
        return NO_DATE


class _JobStudent(_Student):
    """A student whose email is checked (jobs are never public)."""

    def gate(self) -> Response | None:
        if (stop := super().gate()):
            return stop
        if self.profile.status == S.PENDING_EMAIL:
            return _forbidden("Check your email first.")
        return None


class Jobs(_JobStudent):
    def get(self, request):
        if (stop := self.gate()):
            return stop
        rows = jb.open_jobs()
        q = (request.query_params.get("q") or "").strip()[:100]
        if q:
            rows = rows.filter(Q(title__icontains=q) | Q(farm__name__icontains=q) | Q(location__icontains=q) | Q(description__icontains=q))
        region = request.query_params.get("region")
        if region:
            if not region.isdigit():
                return Response({"detail": "Unknown region."}, status=status.HTTP_400_BAD_REQUEST)
            rows = rows.filter(farm__region_id=int(region))
        work_type = request.query_params.get("work_type")
        if work_type:
            if work_type not in Job.WorkType.values:
                return Response({"detail": "Unknown type of work."}, status=status.HTTP_400_BAD_REQUEST)
            rows = rows.filter(work_type=work_type)
        after, before = _query_date(request, "starts_after"), _query_date(request, "starts_before")
        if after is NO_DATE or before is NO_DATE:
            return Response({"detail": "Use dates as YYYY-MM-DD."}, status=status.HTTP_400_BAD_REQUEST)
        if after:
            rows = rows.filter(start_date__gte=after)
        if before:
            rows = rows.filter(start_date__lte=before)
        rows = rows.order_by("start_date", "title", "pk")
        count = rows.count()
        pages = max(1, math.ceil(count / JOBS_PER_PAGE))
        try:
            page = min(max(1, int(request.query_params.get("page") or 1)), pages)
        except ValueError:
            page = 1
        chunk = rows[(page - 1) * JOBS_PER_PAGE: page * JOBS_PER_PAGE]
        return Response({"count": count, "page": page, "pages": pages, "results": [job_card(j, self.profile) for j in chunk]})


class JobDetail(_JobStudent):
    def get(self, request, pk):
        if (stop := self.gate()):
            return stop
        return Response(job_detail(get_object_or_404(jb.open_jobs(), pk=pk), self.profile))


class ApplyForJob(_JobStudent):
    def post(self, request, pk):
        if (stop := self.gate()):
            return stop
        job = get_object_or_404(Job.objects.select_related("farm"), pk=pk, status=Job.Status.PUBLISHED, farm__status=Farm.Status.PUBLISHED)
        try:
            application = jb.apply(self.profile, job, request.data.get("cover_note"), actor=request.user)
        except jb.Conflict as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        except jb.TooMany as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_429_TOO_MANY_REQUESTS)
        except PermissionError as exc:
            return _forbidden(str(exc))
        except DjangoValidationError as exc:
            return _error(exc)
        return Response(application_data(application), status=status.HTTP_201_CREATED)


class MyApplications(_JobStudent):
    def get(self, request):
        if (stop := self.gate()):
            return stop
        rows = JobApplication.objects.filter(student=self.profile).select_related("job__farm")
        return Response([application_data(a) for a in rows])


class WithdrawApplication(_JobStudent):
    def post(self, request, pk):
        if (stop := self.gate()):
            return stop
        application = get_object_or_404(JobApplication, pk=pk, student=self.profile)
        application, stop = _run(jb.withdraw, application, actor=request.user)
        return stop or Response(application_data(JobApplication.objects.select_related("job__farm").get(pk=application.pk)))


class StaffFarms(_Staff):
    permission_actions = {"POST": "edit"}

    def get(self, request):
        rows = Farm.objects.select_related("region")
        wanted = request.query_params.get("status")
        if wanted:
            rows = rows.filter(status=wanted)
        q = (request.query_params.get("q") or "").strip()
        if q:
            rows = rows.filter(Q(name__icontains=q) | Q(business_name__icontains=q))
        return Response([farm_data(f) for f in rows])

    def post(self, request):
        farm, stop = _run(jb.create_farm, request.data, actor=request.user)
        return stop or Response(farm_data(farm), status=status.HTTP_201_CREATED)


class StaffFarm(_Staff):
    permission_actions = {"PATCH": "edit"}

    def get(self, request, pk):
        return Response(farm_data(get_object_or_404(Farm.objects.select_related("region"), pk=pk)))

    def patch(self, request, pk):
        farm, stop = _run(jb.update_farm, get_object_or_404(Farm, pk=pk), request.data, actor=request.user)
        return stop or Response(farm_data(Farm.objects.select_related("region").get(pk=farm.pk)))


class StaffJobs(_Staff):
    permission_actions = {"POST": "edit"}

    def get(self, request):
        rows = Job.objects.select_related("farm", "farm__region")
        wanted = request.query_params.get("status")
        if wanted:
            if wanted not in Job.Status.values:
                return Response({"detail": "Unknown status."}, status=status.HTTP_400_BAD_REQUEST)
            rows = rows.filter(status=wanted)
        farm = request.query_params.get("farm")
        if farm:
            rows = rows.filter(farm_id=jb._uuid(farm))
        q = (request.query_params.get("q") or "").strip()
        if q:
            rows = rows.filter(Q(title__icontains=q) | Q(farm__name__icontains=q))
        return Response([staff_job_data(j) for j in rows.order_by("-start_date", "title")])

    def post(self, request):
        job, stop = _run(jb.create_job, request.data, actor=request.user)
        return stop or Response(staff_job_data(Job.objects.select_related("farm__region").get(pk=job.pk)), status=status.HTTP_201_CREATED)


class StaffJob(_Staff):
    permission_actions = {"PATCH": "edit"}

    def get(self, request, pk):
        return Response(staff_job_data(get_object_or_404(Job.objects.select_related("farm__region"), pk=pk)))

    def patch(self, request, pk):
        job, stop = _run(jb.update_job, get_object_or_404(Job, pk=pk), request.data, actor=request.user)
        return stop or Response(staff_job_data(Job.objects.select_related("farm__region").get(pk=job.pk)))


class PublishJob(_Staff):
    permission_actions = {"POST": "edit"}

    def post(self, request, pk):
        job, stop = _run(jb.publish_job, get_object_or_404(Job, pk=pk), actor=request.user)
        return stop or Response(staff_job_data(Job.objects.select_related("farm__region").get(pk=job.pk)))


class CloseJob(_Staff):
    permission_actions = {"POST": "edit"}

    def post(self, request, pk):
        job = jb.close_job(get_object_or_404(Job, pk=pk), actor=request.user)
        return Response(staff_job_data(Job.objects.select_related("farm__region").get(pk=job.pk)))


class StaffApplications(_Staff):
    def get(self, request):
        rows = JobApplication.objects.select_related("job__farm", "student", "decided_by")
        job = request.query_params.get("job")
        if job:
            rows = rows.filter(job_id=jb._uuid(job))
        wanted = request.query_params.get("status")
        if wanted:
            if wanted not in JobApplication.Status.values:
                return Response({"detail": "Unknown status."}, status=status.HTTP_400_BAD_REQUEST)
            rows = rows.filter(status=wanted)
        return Response([staff_application_data(a) for a in rows])


class StaffApplication(_Staff):
    def get(self, request, pk):
        application = get_object_or_404(JobApplication.objects.select_related("job__farm", "student", "decided_by"), pk=pk)
        return Response(staff_application_data(application, events=True))


class ApplicationStatus(_Staff):
    permission_actions = {"POST": "edit"}

    def post(self, request, pk):
        application = get_object_or_404(JobApplication, pk=pk)
        result, stop = _run(jb.set_status, application, str(request.data.get("status") or ""), request.data.get("reason"), actor=request.user)
        if stop:
            return stop
        application, warning = result
        data = staff_application_data(JobApplication.objects.select_related("job__farm", "student", "decided_by").get(pk=application.pk),
                                      events=True)
        if warning:
            data["warning"] = warning
        return Response(data)


# ---------------------------------------------------------------------------
# Task F.4: drivers and cars
#
#   GET/POST me/driver/                    the student's driver details (POST: the full-licence tick and the licence number)
#   POST me/driver/licence/                multipart "file": photo of the licence
#   POST me/vehicles/                      PATCH me/vehicles/<id>/   POST me/vehicles/<id>/retire/
#   GET  staff/drivers/                    queue (status)                               farmconnect.view
#   GET  staff/drivers/<id>/               no numbers or plates                         farmconnect.view
#   GET  staff/drivers/<id>/numbers/       licence number and plates (audited)          farmconnect.approve
#   POST staff/drivers/<id>/decision/      {"approve", "reason"}                        farmconnect.approve
#   POST staff/drivers/<id>/suspend/       {"reason"}                                   farmconnect.edit or approve
#   POST staff/drivers/<id>/reinstate/                                                  farmconnect.edit or approve
#   POST staff/vehicles/<id>/decision/     {"approve", "reason"}                        farmconnect.approve
# ---------------------------------------------------------------------------
import uuid as uuidlib  # noqa: E402

from apps.rbac import policy  # noqa: E402

from . import drivers as dv  # noqa: E402
from .models import DriverProfile, Vehicle  # noqa: E402

VEHICLE_LIMIT_PER_HOUR = 20


def _vehicle_base(vehicle: Vehicle) -> dict:
    return {"id": str(vehicle.pk), "make": vehicle.make, "model": vehicle.model, "year": vehicle.year, "colour": vehicle.colour,
            "passenger_seats": vehicle.passenger_seats, "rego_expires": vehicle.rego_expires, "wof_expires": vehicle.wof_expires,
            "insured": vehicle.insured, "status": vehicle.status, "status_label": vehicle.get_status_display(), "reason": vehicle.reason,
            "current": dv.vehicle_current(vehicle)}


def vehicle_me(vehicle: Vehicle) -> dict:
    return {**_vehicle_base(vehicle), "registration": dv.registration(vehicle)}


def staff_vehicle(vehicle: Vehicle) -> dict:
    return {**_vehicle_base(vehicle), "registration_hint": vehicle.registration_hint,
            "reviewer_name": _person(vehicle.reviewer), "reviewed_at": vehicle.reviewed_at}


def _licence_document(driver: DriverProfile) -> dict | None:
    document = (StudentDocument.objects.filter(student=driver.student, kind=StudentDocument.Kind.DRIVER_LICENCE)
                .exclude(status=StudentDocument.Status.REPLACED).order_by("-uploaded_at").first())
    if document is None:
        return None
    return {"id": str(document.pk), "status": document.status, "status_label": document.get_status_display(),
            "uploaded_at": document.uploaded_at, "reason": document.reason, "expires_on": document.expires_on,
            "has_file": document.file_deleted_at is None}


def driver_me(driver: DriverProfile) -> dict:
    return {"id": str(driver.pk), "status": driver.status, "status_label": driver.get_status_display(),
            "full_licence_confirmed": driver.full_licence_confirmed, "licence_number": dv.licence_number(driver),
            "licence_expires": driver.licence_expires, "reason": driver.reason, "licence_document": _licence_document(driver),
            "can_publish_trips": dv.can_publish_trips(driver), "why_not": dv.why_not(driver),
            "vehicles": [vehicle_me(v) for v in driver.vehicles.exclude(status=Vehicle.Status.RETIRED)]}


def _driver_row(driver: DriverProfile) -> dict:
    student = driver.student
    return {"id": str(driver.pk), "student": {"id": str(student.pk), "public_username": student.public_username,
                                              "student_code": student.student_code, "name": student.full_name},
            "status": driver.status, "status_label": driver.get_status_display(), "licence_number_hint": driver.licence_number_hint,
            "licence_expires": driver.licence_expires,
            "vehicles_to_check": sum(1 for v in driver.vehicles.all() if v.status == Vehicle.Status.UNDER_REVIEW),
            "updated_at": driver.updated_at}


def staff_driver(driver: DriverProfile) -> dict:
    return {**_driver_row(driver), "reason": driver.reason,
            "reviewer_name": _person(driver.reviewer), "reviewed_at": driver.reviewed_at,
            "full_licence_confirmed": driver.full_licence_confirmed, "licence_document": _licence_document(driver),
            "can_publish_trips": dv.can_publish_trips(driver), "why_not": dv.why_not(driver),
            "vehicles": [staff_vehicle(v) for v in driver.vehicles.select_related("reviewer")]}


class _Driving(_Student):
    def driver(self):
        return DriverProfile.objects.select_related("student").filter(student=self.profile).first()


class MyDriver(_Driving):
    def get(self, request):
        if (stop := self.gate()):
            return stop
        driver = self.driver()
        if driver is None:
            return Response({"detail": "You have not asked to be a driver yet."}, status=status.HTTP_404_NOT_FOUND)
        return Response(driver_me(driver))

    def post(self, request):
        if (stop := self.gate()):
            return stop
        result, stop = _run(dv.apply, self.profile, request.data, actor=request.user)
        if stop:
            return stop
        driver, created = result
        return Response(driver_me(DriverProfile.objects.select_related("student").get(pk=driver.pk)),
                        status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class MyLicence(_Driving):
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        if (stop := self.gate()):
            return stop
        if _limited("licence", str(self.profile.pk), 10):
            return Response({"detail": "Too many uploads this hour. Try again later."}, status=status.HTTP_429_TOO_MANY_REQUESTS)
        driver, stop = _run(dv.upload_licence, self.profile, request.FILES.get("file"), actor=request.user)
        return stop or Response(driver_me(DriverProfile.objects.select_related("student").get(pk=driver.pk)))


class MyVehicles(_Driving):
    def post(self, request):
        if (stop := self.gate()):
            return stop
        if _limited("vehicle", str(self.profile.pk), VEHICLE_LIMIT_PER_HOUR):
            return Response({"detail": "Too many changes this hour. Try again later."}, status=status.HTTP_429_TOO_MANY_REQUESTS)
        vehicle, stop = _run(dv.add_vehicle, self.profile, request.data, actor=request.user)
        return stop or Response(vehicle_me(vehicle), status=status.HTTP_201_CREATED)


class MyVehicle(_Driving):
    def patch(self, request, pk):
        if (stop := self.gate()):
            return stop
        vehicle = get_object_or_404(Vehicle, pk=pk, driver__student=self.profile)
        vehicle, stop = _run(dv.change_vehicle, vehicle, request.data, actor=request.user)
        return stop or Response(vehicle_me(vehicle))


class RetireVehicle(_Driving):
    def post(self, request, pk):
        if (stop := self.gate()):
            return stop
        vehicle = get_object_or_404(Vehicle, pk=pk, driver__student=self.profile)
        vehicle, stop = _run(dv.retire_vehicle, vehicle, actor=request.user)
        return stop or Response(vehicle_me(vehicle))


class StaffDrivers(_Staff):
    def get(self, request):
        rows = DriverProfile.objects.select_related("student").prefetch_related("vehicles")
        wanted = request.query_params.get("status") or ""
        student = request.query_params.get("student") or ""
        if student:  # one student's driver profile, whatever its status (the staff student page links to it)
            try:
                rows = rows.filter(student_id=uuidlib.UUID(student))
            except ValueError:
                return Response({"detail": "Unknown student."}, status=status.HTTP_400_BAD_REQUEST)
            return Response([_driver_row(d) for d in rows])
        if wanted:
            if wanted not in DriverProfile.Status.values:
                return Response({"detail": "Unknown status."}, status=status.HTTP_400_BAD_REQUEST)
            rows = rows.filter(status=wanted).order_by("-updated_at", "pk")
        else:  # the queue: drivers or cars waiting for a check, oldest first
            rows = rows.filter(Q(status=DriverProfile.Status.UNDER_REVIEW) | Q(vehicles__status=Vehicle.Status.UNDER_REVIEW)).distinct()
            rows = rows.order_by("updated_at", "pk")
        return Response([_driver_row(d) for d in rows[:200]])


def _staff_driver_response(pk) -> Response:
    return Response(staff_driver(DriverProfile.objects.select_related("student", "reviewer").get(pk=pk)))


class StaffDriver(_Staff):
    def get(self, request, pk):
        get_object_or_404(DriverProfile, pk=pk)
        return _staff_driver_response(pk)


class DriverNumbers(_Staff):
    permission_actions = {"GET": "approve"}

    def get(self, request, pk):
        driver = get_object_or_404(DriverProfile.objects.select_related("student"), pk=pk)
        audit("farmconnect.driver_number_view", target=driver, actor=request.user)  # never the numbers themselves
        return Response({"licence_number": dv.licence_number(driver),
                         "vehicles": [{"id": str(v.pk), "registration": dv.registration(v)} for v in driver.vehicles.all()]})


class DriverDecision(_Staff):
    permission_actions = {"POST": "approve"}

    def post(self, request, pk):
        driver = get_object_or_404(DriverProfile, pk=pk)
        approve = request.data.get("approve")
        if not isinstance(approve, bool):
            return Response({"detail": "Say approve true or false."}, status=status.HTTP_400_BAD_REQUEST)
        _, stop = _run(dv.decide, driver, approve, reason=str(request.data.get("reason") or ""), actor=request.user)
        return stop or _staff_driver_response(pk)


class _EditOrApprove(_Staff):
    """Suspend and reinstate: FarmConnect – Edit or FarmConnect – Approve."""

    permission_actions = {"POST": "view"}

    def allowed(self, request) -> bool:
        return any(policy.require(request.user, f"farmconnect.{a}", request=request._request).allowed for a in ("edit", "approve"))


class SuspendDriver(_EditOrApprove):
    def post(self, request, pk):
        if not self.allowed(request):
            return _forbidden("You do not have permission to do this.")
        driver = get_object_or_404(DriverProfile, pk=pk)
        _, stop = _run(dv.suspend, driver, str(request.data.get("reason") or ""), actor=request.user)
        return stop or _staff_driver_response(pk)


class ReinstateDriver(_EditOrApprove):
    def post(self, request, pk):
        if not self.allowed(request):
            return _forbidden("You do not have permission to do this.")
        driver = get_object_or_404(DriverProfile, pk=pk)
        _, stop = _run(dv.reinstate, driver, actor=request.user)
        return stop or _staff_driver_response(pk)


class VehicleDecision(_Staff):
    permission_actions = {"POST": "approve"}

    def post(self, request, pk):
        vehicle = get_object_or_404(Vehicle, pk=pk)
        approve = request.data.get("approve")
        if not isinstance(approve, bool):
            return Response({"detail": "Say approve true or false."}, status=status.HTTP_400_BAD_REQUEST)
        _, stop = _run(dv.decide_vehicle, vehicle, approve, reason=str(request.data.get("reason") or ""), actor=request.user)
        return stop or _staff_driver_response(vehicle.driver_id)


# ---------------------------------------------------------------------------
# Task F.5: shared rides and seat bookings (times in answers are New Zealand time)
#
# Passengers (logged in, email checked; asking for seats needs a verified account):
#   GET  trips/?from=&to=&date=&page=        open rides, 20 a page
#   GET  trips/<id>/                         POST trips/<id>/bookings/ {"seats", "note"}
#   GET  me/bookings/                        POST me/bookings/<id>/cancel/ {"reason"}   POST me/bookings/<id>/payment/ {"status", "method"}
# Drivers (own rides only):
#   GET/POST me/trips/                       GET/PATCH me/trips/<id>/   POST me/trips/<id>/cancel/ {"reason"} | complete/
#   POST me/trip-bookings/<id>/decision/ {"accept", "reason"} | cancel/ {"reason"} | attendance/ {"status"} | payment/ {"status", "method"}
# Staff (farmconnect.view to read, farmconnect.edit to cancel; never phone numbers):
#   GET  staff/trips/?status=&from=&to=&date=   GET staff/trips/<id>/   POST staff/trips/<id>/cancel/ {"reason"}
# ---------------------------------------------------------------------------
from django.utils import timezone as dj_timezone  # noqa: E402

from . import trips as tp  # noqa: E402
from .models import Booking, Trip  # noqa: E402

TRIPS_PER_PAGE = 20


def _iso(moment):
    return dj_timezone.localtime(moment).isoformat() if moment else None


def _money(value):
    return None if value is None else f"{value:.2f}"


def _person_short(profile: StudentProfile) -> dict:
    return {"public_username": profile.public_username, "first_name": profile.first_name}


def _my_booking(trip: Trip, profile: StudentProfile | None) -> dict | None:
    if profile is None:
        return None
    rows = list(trip.bookings.filter(passenger=profile).order_by("-requested_at"))
    booking = next((b for b in rows if b.status in tp.ACTIVE), rows[0] if rows else None)
    if booking is None:
        return None
    return {"id": str(booking.pk), "status": booking.status, "status_label": booking.get_status_display(), "seats": booking.seats}


def trip_card(trip: Trip, profile: StudentProfile | None = None) -> dict:
    vehicle = trip.vehicle  # make, model and colour only: never the plate
    return {"id": str(trip.pk), "origin": trip.origin_id, "origin_name": trip.origin.name, "destination": trip.destination_id,
            "destination_name": trip.destination.name, "departs_at": _iso(trip.departs_at), "returns_at": _iso(trip.returns_at),
            "pickup": trip.pickup, "dropoff": trip.dropoff, "seats_offered": trip.seats_offered, "seats_left": tp.seats_left(trip),
            "share_per_seat": _money(trip.share_per_seat), "free": trip.share_per_seat is None,
            "driver": _person_short(trip.driver.student), "car": {"make": vehicle.make, "model": vehicle.model, "colour": vehicle.colour},
            "job": {"id": str(trip.job_id), "title": trip.job.title} if trip.job_id else None, "notes": trip.notes,
            "status": trip.status, "status_label": trip.get_status_display(),
            "my_booking": _my_booking(trip, profile), "is_mine": profile is not None and trip.driver.student_id == profile.pk}


def _trip_lite(trip: Trip) -> dict:
    return {"id": str(trip.pk), "origin_name": trip.origin.name, "destination_name": trip.destination.name,
            "departs_at": _iso(trip.departs_at), "returns_at": _iso(trip.returns_at), "pickup": trip.pickup, "dropoff": trip.dropoff,
            "status": trip.status, "status_label": trip.get_status_display()}


def _booking_base(booking: Booking) -> dict:
    return {"id": str(booking.pk), "seats": booking.seats, "status": booking.status, "status_label": booking.get_status_display(),
            "note": booking.note, "total": _money(booking.total), "share_per_seat": _money(booking.share_per_seat),
            "payment_status": booking.payment_status, "payment_status_label": booking.get_payment_status_display(),
            "payment_method": booking.payment_method, "late_cancel": booking.late_cancel, "cancel_reason": booking.cancel_reason,
            "cancelled_by": booking.cancelled_by, "reject_reason": booking.reject_reason, "requested_at": _iso(booking.requested_at)}


def booking_data(booking: Booking) -> dict:
    """The passenger's view: the driver's phone only while the seat is accepted, until 2 days after the ride."""
    trip = booking.trip
    left = tp.has_left(trip)
    return {**_booking_base(booking), "trip": _trip_lite(trip), "driver": _person_short(trip.driver.student),
            "car": {"make": trip.vehicle.make, "model": trip.vehicle.model, "colour": trip.vehicle.colour},
            "contact": tp.contact_for(booking, trip.driver.student),
            "can_cancel": booking.status in tp.ACTIVE and not left,
            "can_mark_payment": booking.status in tp.TAKEN and booking.payment_status != Booking.Payment.NOT_NEEDED}


def driver_booking(booking: Booking) -> dict:
    return {**_booking_base(booking), "passenger": _person_short(booking.passenger),
            "contact": tp.contact_for(booking, booking.passenger)}


def driver_trip(trip: Trip, profile: StudentProfile) -> dict:
    now = dj_timezone.now()
    bookings = trip.bookings.select_related("passenger", "trip").order_by("requested_at", "pk")
    return {**trip_card(trip, profile), "vehicle": str(trip.vehicle_id), "cancel_reason": trip.cancel_reason,
            "can_change": trip.status == Trip.Status.PUBLISHED and not tp.has_left(trip, now),
            "can_complete": trip.status == Trip.Status.PUBLISHED and tp.has_left(trip, now),
            "attendance_open": trip.status == Trip.Status.COMPLETED and now <= tp.attendance_until(trip),
            "bookings": [driver_booking(b) for b in bookings]}


def staff_trip(trip: Trip, *, bookings: bool = False) -> dict:
    student = trip.driver.student
    data = {**trip_card(trip), "cancel_reason": trip.cancel_reason, "published_at": _iso(trip.published_at),
            "cancelled_at": _iso(trip.cancelled_at), "completed_at": _iso(trip.completed_at),
            "driver": {"id": str(trip.driver_id), "student_id": str(student.pk), **_person_short(student)},
            "seats_taken": tp.seats_taken(trip)}
    if bookings:  # never phone numbers for staff
        data["bookings"] = [{**_booking_base(b), "passenger": {"student_id": str(b.passenger_id), **_person_short(b.passenger)}}
                            for b in trip.bookings.select_related("passenger").order_by("requested_at", "pk")]
    return data


TRIP_ROWS = ("driver__student", "vehicle", "origin", "destination", "job")


def _trip_filters(request, rows):
    """from, to (region ids) and date (YYYY-MM-DD, New Zealand day). Returns (rows, error Response or None)."""
    for key, field in (("from", "origin_id"), ("to", "destination_id")):
        value = request.query_params.get(key)
        if value:
            if not value.isdigit():
                return rows, Response({"detail": "Unknown region."}, status=status.HTTP_400_BAD_REQUEST)
            rows = rows.filter(**{field: int(value)})
    day = _query_date(request, "date")
    if day is NO_DATE:
        return rows, Response({"detail": "Use dates as YYYY-MM-DD."}, status=status.HTTP_400_BAD_REQUEST)
    if day:
        from datetime import datetime, time, timedelta

        start = dj_timezone.make_aware(datetime.combine(day, time.min))
        rows = rows.filter(departs_at__gte=start, departs_at__lt=start + timedelta(days=1))
    return rows, None


class Trips(_JobStudent):
    def get(self, request):
        if (stop := self.gate()):
            return stop
        tp.expire_pending()
        rows, stop = _trip_filters(request, tp.bookable_trips().select_related(*TRIP_ROWS))
        if stop:
            return stop
        rows = rows.order_by("departs_at", "pk")
        count = rows.count()
        pages = max(1, math.ceil(count / TRIPS_PER_PAGE))
        try:
            page = min(max(1, int(request.query_params.get("page") or 1)), pages)
        except ValueError:
            page = 1
        chunk = rows[(page - 1) * TRIPS_PER_PAGE: page * TRIPS_PER_PAGE]
        return Response({"count": count, "page": page, "pages": pages, "results": [trip_card(t, self.profile) for t in chunk]})


class TripDetail(_JobStudent):
    def get(self, request, pk):
        if (stop := self.gate()):
            return stop
        trip = get_object_or_404(Trip.objects.select_related(*TRIP_ROWS), pk=pk)
        visible = (trip.status == Trip.Status.PUBLISHED and not tp.has_left(trip)) or trip.driver.student_id == self.profile.pk \
            or trip.bookings.filter(passenger=self.profile).exists()
        if not visible:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(trip_card(trip, self.profile))


def _ride_errors(fn, *args, ok_status=status.HTTP_200_OK, **kwargs):
    """Like _run, with the ride conflicts (409) and limits (429)."""
    try:
        return fn(*args, **kwargs), None
    except tp.Conflict as exc:
        return None, Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
    except tp.TooMany as exc:
        return None, Response({"detail": str(exc)}, status=status.HTTP_429_TOO_MANY_REQUESTS)
    except PermissionError as exc:
        return None, _forbidden(str(exc))
    except DjangoValidationError as exc:
        return None, _error(exc)


BOOKING_ROWS = ("trip__driver__student", "trip__vehicle", "trip__origin", "trip__destination", "passenger")


def _booking_response(pk, *, code=status.HTTP_200_OK) -> Response:
    return Response(booking_data(Booking.objects.select_related(*BOOKING_ROWS).get(pk=pk)), status=code)


class RequestSeats(_JobStudent):
    def post(self, request, pk):
        if (stop := self.gate()):
            return stop
        trip = get_object_or_404(Trip, pk=pk)
        booking, stop = _ride_errors(tp.request_seats, self.profile, trip, request.data, actor=request.user)
        return stop or _booking_response(booking.pk, code=status.HTTP_201_CREATED)


class MyBookings(_JobStudent):
    def get(self, request):
        if (stop := self.gate()):
            return stop
        tp.expire_pending()
        rows = Booking.objects.filter(passenger=self.profile).select_related(*BOOKING_ROWS).order_by("-trip__departs_at", "-requested_at")
        return Response([booking_data(b) for b in rows])


class CancelMyBooking(_JobStudent):
    def post(self, request, pk):
        if (stop := self.gate()):
            return stop
        booking = get_object_or_404(Booking, pk=pk, passenger=self.profile)
        _, stop = _ride_errors(tp.cancel_booking, booking, request.data.get("reason"), by=Booking.By.PASSENGER, actor=request.user)
        return stop or _booking_response(booking.pk)


class MyBookingPayment(_JobStudent):
    def post(self, request, pk):
        if (stop := self.gate()):
            return stop
        booking = get_object_or_404(Booking, pk=pk, passenger=self.profile)
        _, stop = _ride_errors(tp.mark_payment, booking, request.data.get("status"), str(request.data.get("method") or ""),
                               actor=request.user)
        return stop or _booking_response(booking.pk)


class _DriverRides(_JobStudent):
    """The driver's own rides. Any driver status may read; offering and changing check the driver in the services."""

    def gate(self) -> Response | None:
        if (stop := super().gate()):
            return stop
        self.driver = DriverProfile.objects.filter(student=self.profile).first()
        if self.driver is None:
            return _forbidden("Become a driver first (Driving page).")
        return None

    def trip(self, pk) -> Trip:
        return get_object_or_404(Trip.objects.select_related(*TRIP_ROWS), pk=pk, driver=self.driver)

    def respond(self, pk, *, code=status.HTTP_200_OK) -> Response:
        return Response(driver_trip(Trip.objects.select_related(*TRIP_ROWS).get(pk=pk), self.profile), status=code)


class MyTrips(_DriverRides):
    def get(self, request):
        if (stop := self.gate()):
            return stop
        tp.expire_pending()
        rows = Trip.objects.filter(driver=self.driver).select_related(*TRIP_ROWS).order_by("-departs_at", "pk")
        return Response([driver_trip(t, self.profile) for t in rows])

    def post(self, request):
        if (stop := self.gate()):
            return stop
        trip, stop = _ride_errors(tp.publish_trip, self.profile, request.data, actor=request.user)
        return stop or self.respond(trip.pk, code=status.HTTP_201_CREATED)


class MyTrip(_DriverRides):
    def get(self, request, pk):
        if (stop := self.gate()):
            return stop
        tp.expire_pending()
        return self.respond(self.trip(pk).pk)

    def patch(self, request, pk):
        if (stop := self.gate()):
            return stop
        trip, stop = _ride_errors(tp.change_trip, self.trip(pk), request.data, actor=request.user)
        return stop or self.respond(trip.pk)


class CancelMyTrip(_DriverRides):
    def post(self, request, pk):
        if (stop := self.gate()):
            return stop
        trip, stop = _ride_errors(tp.cancel_trip, self.trip(pk), request.data.get("reason"), by=Booking.By.DRIVER, actor=request.user)
        return stop or self.respond(trip.pk)


class CompleteMyTrip(_DriverRides):
    def post(self, request, pk):
        if (stop := self.gate()):
            return stop
        trip, stop = _ride_errors(tp.complete_trip, self.trip(pk), actor=request.user)
        return stop or self.respond(trip.pk)


class _TripBooking(_DriverRides):
    def booking(self, pk) -> Booking:
        return get_object_or_404(Booking, pk=pk, trip__driver=self.driver)


class TripBookingDecision(_TripBooking):
    def post(self, request, pk):
        if (stop := self.gate()):
            return stop
        booking = self.booking(pk)
        _, stop = _ride_errors(tp.decide_booking, booking, request.data.get("accept"), request.data.get("reason"), actor=request.user)
        return stop or self.respond(booking.trip_id)


class TripBookingCancel(_TripBooking):
    def post(self, request, pk):
        if (stop := self.gate()):
            return stop
        booking = self.booking(pk)
        _, stop = _ride_errors(tp.cancel_booking, booking, request.data.get("reason"), by=Booking.By.DRIVER, actor=request.user)
        return stop or self.respond(booking.trip_id)


class TripBookingAttendance(_TripBooking):
    def post(self, request, pk):
        if (stop := self.gate()):
            return stop
        booking = self.booking(pk)
        _, stop = _ride_errors(tp.set_attendance, booking, str(request.data.get("status") or ""), actor=request.user)
        return stop or self.respond(booking.trip_id)


class TripBookingPayment(_TripBooking):
    def post(self, request, pk):
        if (stop := self.gate()):
            return stop
        booking = self.booking(pk)
        _, stop = _ride_errors(tp.mark_payment, booking, request.data.get("status"), str(request.data.get("method") or ""),
                               actor=request.user)
        return stop or self.respond(booking.trip_id)


class StaffTrips(_Staff):
    def get(self, request):
        rows = Trip.objects.select_related(*TRIP_ROWS)
        wanted = request.query_params.get("status")
        if wanted:
            if wanted not in Trip.Status.values:
                return Response({"detail": "Unknown status."}, status=status.HTTP_400_BAD_REQUEST)
            rows = rows.filter(status=wanted)
        rows, stop = _trip_filters(request, rows)
        if stop:
            return stop
        return Response([staff_trip(t) for t in rows.order_by("-departs_at", "pk")[:200]])


class StaffTrip(_Staff):
    def get(self, request, pk):
        return Response(staff_trip(get_object_or_404(Trip.objects.select_related(*TRIP_ROWS), pk=pk), bookings=True))


class StaffCancelTrip(_Staff):
    permission_actions = {"POST": "edit"}

    def post(self, request, pk):
        trip = get_object_or_404(Trip, pk=pk)
        _, stop = _ride_errors(tp.cancel_trip, trip, request.data.get("reason"), by=Booking.By.STAFF, actor=request.user)
        return stop or Response(staff_trip(Trip.objects.select_related(*TRIP_ROWS).get(pk=pk), bookings=True))


# ---------------------------------------------------------------------------
# Task F.8a: dashboards (counts only; no names, phone numbers, licence numbers or plates)
# ---------------------------------------------------------------------------
from . import dashboard as dash  # noqa: E402


class StaffDashboard(_Staff):
    def get(self, request):
        try:
            weeks = dash.parse_weeks(request.query_params.get("weeks"))
        except ValueError:
            return Response({"detail": f"Weeks must be a number from {dash.MIN_WEEKS} to {dash.MAX_WEEKS}."},
                            status=status.HTTP_400_BAD_REQUEST)
        return Response(dash.staff_dashboard(weeks))


class MyDashboard(_JobStudent):
    def get(self, request):
        if (stop := self.gate()):
            return stop
        return Response(dash.my_dashboard(self.profile))
