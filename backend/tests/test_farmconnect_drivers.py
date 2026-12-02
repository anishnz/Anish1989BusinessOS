"""
FarmConnect task F.4 (D-199 to D-202): drivers, licence photos, cars and the driver checks.

- Only verified students with a full NZ licence may become drivers; the licence photo is
  checked like the student ID but never changes the student's own status.
- The licence number and number plates are encrypted; only the driver and staff with
  FarmConnect – Approve can read them, and each staff look is audited.
- Any change to a car sends it back to be checked; can_publish_trips explains what is missing.
- A daily job reminds 30 days ahead and marks drivers and cars expired after the date.

tenant_b gets the farmconnect module (fixtures from test_farmconnect_accounts.py).
"""
from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.utils import timezone
from django_tenants.utils import schema_context

from apps.audit.models import AuditEvent
from apps.farmconnect import drivers as dv
from apps.farmconnect import services, tasks
from apps.farmconnect.models import DriverProfile, StudentDocument, StudentProfile, Vehicle
from apps.licensing import services as licensing
from tests.conftest import PASSWORD, make_user
from tests.test_farmconnect_accounts import PNG, checker, emails, fc, new_student, private_media, upload  # noqa: F401 (fixtures)
from tests.test_farmconnect_jobs import boss, staff, student_in, verified, viewer  # noqa: F401 (fixtures)
from tests.test_rbac import api_client, give_role

S = StudentProfile.Status
DS = DriverProfile.Status
VS = Vehicle.Status
DOC = StudentDocument.Status
J = {"content_type": "application/json"}
TODAY = timezone.localdate


def day(offset: int):
    return TODAY() + timedelta(days=offset)


@pytest.fixture(autouse=True)
def driver_emails(monkeypatch):
    sent = []
    monkeypatch.setattr(tasks.driver_email_task, "delay", lambda schema, pk, kind, vpk="": sent.append((kind, vpk)))
    return sent


def car(**more) -> dict:
    return {"make": "Toyota", "model": "Corolla", "year": 2015, "colour": "Silver", "registration": "abc 123", "passenger_seats": 4,
            "rego_expires": day(200).isoformat(), "wof_expires": day(150).isoformat(), "insured": True, **more}


def apply(profile, number="ab 123456") -> DriverProfile:
    with schema_context("tenant_b"):
        return dv.apply(profile, {"full_licence_confirmed": True, "licence_number": number})[0]


def photo(profile) -> DriverProfile:
    with schema_context("tenant_b"):
        return dv.upload_licence(profile, SimpleUploadedFile("licence.png", PNG, content_type="image/png"))


def licence_doc(profile) -> StudentDocument:
    with schema_context("tenant_b"):
        return StudentDocument.objects.filter(student=profile, kind=StudentDocument.Kind.DRIVER_LICENCE).order_by("-uploaded_at").first()


def get(model, pk):
    with schema_context("tenant_b"):
        return model.objects.get(pk=pk)


def approved_driver(profile, reviewer, *, with_car=True) -> tuple[DriverProfile, Vehicle | None]:
    apply(profile)
    photo(profile)
    with schema_context("tenant_b"):
        services.decide(licence_doc(profile), True, expires_on=day(700), actor=reviewer)
        vehicle = None
        if with_car:
            vehicle = dv.add_vehicle(StudentProfile.objects.get(pk=profile.pk), car())
            dv.decide_vehicle(vehicle, True, actor=reviewer)
            vehicle = Vehicle.objects.get(pk=vehicle.pk)
        return DriverProfile.objects.get(student=profile), vehicle


@pytest.fixture
def officer(checker, fc, client_for):
    return api_client(client_for, fc, "checker@b.test")


@pytest.fixture
def me(verified):
    return verified[1]


@pytest.fixture
def sita(verified):
    return verified[0]


# ---------------------------------------------------------------------------
# Becoming a driver
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestBecomingADriver:
    def test_apply_upload_and_see_it(self, sita, me):
        assert me.get("/api/farmconnect/me/driver/").status_code == 404
        response = me.post("/api/farmconnect/me/driver/", {"full_licence_confirmed": True, "licence_number": "ab 123456"}, **J)
        assert response.status_code == 201
        body = response.json()
        assert body["status"] == DS.DRAFT and body["licence_number"] == "AB123456" and body["licence_document"] is None
        assert body["can_publish_trips"] is False and "A photo of the licence is needed." in body["why_not"]
        response = me.post("/api/farmconnect/me/driver/licence/", {"file": SimpleUploadedFile("l.png", PNG, content_type="image/png")})
        assert response.status_code == 200 and response.json()["status"] == DS.UNDER_REVIEW
        assert response.json()["licence_document"]["status"] == DOC.UNDER_REVIEW
        again = me.post("/api/farmconnect/me/driver/", {"full_licence_confirmed": True, "licence_number": "AB123456"}, **J)
        assert again.status_code == 200 and again.json()["status"] == DS.UNDER_REVIEW

    @pytest.mark.parametrize("status", [S.PENDING_DOCUMENTS, S.UNDER_REVIEW, S.EXPIRED, S.SUSPENDED])
    def test_only_verified_students(self, fc, client_for, status):
        student_in(status, "other@example.com")
        client = api_client(client_for, fc, "other@example.com")
        response = client.post("/api/farmconnect/me/driver/", {"full_licence_confirmed": True, "licence_number": "AB123456"}, **J)
        assert response.status_code == 403 and response.json()["detail"] == dv.NOT_VERIFIED
        with schema_context("tenant_b"):
            assert not DriverProfile.objects.exists()

    @pytest.mark.parametrize("tick", [False, None, "true", 1])
    def test_full_licence_must_be_ticked(self, me, tick):
        data = {"licence_number": "AB123456"} if tick is None else {"full_licence_confirmed": tick, "licence_number": "AB123456"}
        response = me.post("/api/farmconnect/me/driver/", data, **J)
        assert response.status_code == 400 and "full_licence_confirmed" in response.json()["fields"]

    @pytest.mark.parametrize("number", ["", "A1234567", "ABC12345", "AB12345", "AB1234567", "12345678", "AB12345X"])
    def test_licence_number_format(self, me, number):
        response = me.post("/api/farmconnect/me/driver/", {"full_licence_confirmed": True, "licence_number": number}, **J)
        assert response.status_code == 400 and "licence_number" in response.json()["fields"]

    def test_photo_needs_details_first(self, sita):
        with schema_context("tenant_b"), pytest.raises(ValidationError, match="licence details first"):
            dv.upload_licence(sita, SimpleUploadedFile("l.png", PNG, content_type="image/png"))

    def test_one_photo_waiting_at_a_time(self, sita):
        apply(sita)
        photo(sita)
        with pytest.raises(ValidationError, match="licence photo is already being checked"):
            photo(sita)

    def test_licence_photo_never_changes_the_student_status(self, sita, checker):
        apply(sita)
        photo(sita)
        assert get(StudentProfile, sita.pk).status == S.APPROVED
        with schema_context("tenant_b"):
            services.decide(licence_doc(sita), False, reason="Blurry photo", actor=checker)
            assert StudentProfile.objects.get(pk=sita.pk).status == S.APPROVED
            # The student ID is untouched (still the approved one)
            ids = StudentDocument.objects.filter(student=sita, kind=StudentDocument.Kind.STUDENT_ID)
            assert list(ids.values_list("status", flat=True)) == [DOC.APPROVED]

    def test_a_licence_photo_does_not_count_as_a_student_id(self, fc, checker):
        profile = new_student("new@example.com")
        with schema_context("tenant_b"):
            services.upload_document(profile, SimpleUploadedFile("l.png", PNG, content_type="image/png"), kind=StudentDocument.Kind.DRIVER_LICENCE)
            profile = StudentProfile.objects.get(pk=profile.pk)
            assert profile.status == S.PENDING_DOCUMENTS  # not "being checked"
            doc = StudentDocument.objects.get(student=profile)
            services.decide(doc, True, expires_on=day(300), actor=checker)
            assert StudentProfile.objects.get(pk=profile.pk).status == S.PENDING_DOCUMENTS  # not verified by a licence
            assert StudentProfile.objects.get(pk=profile.pk).verified_at is None
        # and a student ID can still be uploaded while a licence photo waits
        upload(profile)
        assert get(StudentProfile, profile.pk).status == S.UNDER_REVIEW

    def test_student_id_queue_and_pages_ignore_licence_photos(self, sita, me, officer, checker):
        apply(sita)
        photo(sita)
        rows = officer.get("/api/farmconnect/students/?status=approved").json()["results"]
        assert [r["waiting"] for r in rows if r["id"] == str(sita.pk)] == [0]
        assert all(d["kind"] == "student_id" for d in officer.get(f"/api/farmconnect/students/{sita.pk}/").json()["documents"])
        assert all(d["kind"] == "student_id" for d in me.get("/api/farmconnect/me/").json()["documents"])

    def test_student_id_expiry_job_ignores_licences(self, sita, checker, emails):
        apply(sita)
        photo(sita)
        with schema_context("tenant_b"):
            services.decide(licence_doc(sita), True, expires_on=day(10), actor=checker)
            emails.clear()
            result = services.check_expiry()
            assert result == {"expired": 0, "reminded": 0}  # the student ID expires in 200 days
            assert StudentDocument.objects.get(student=sita, kind="driver_licence").reminded_at is None
        assert emails == []

    def test_taking_back_a_waiting_photo(self, sita, me):
        apply(sita)
        photo(sita)
        doc = licence_doc(sita)
        assert me.delete(f"/api/farmconnect/me/documents/{doc.pk}/").status_code == 200
        with schema_context("tenant_b"):
            assert DriverProfile.objects.get(student=sita).status == DS.DRAFT
            assert not StudentDocument.objects.filter(student=sita, kind="driver_licence").exists()
            assert StudentProfile.objects.get(pk=sita.pk).status == S.APPROVED

    def test_a_waiting_licence_photo_does_not_block_a_new_student_id(self, sita):
        apply(sita)
        photo(sita)
        document = upload(sita)  # a renewed student ID while the licence photo waits
        assert document.kind == "student_id" and document.status == DOC.UNDER_REVIEW

    def test_an_expired_student_id_is_not_saved_by_an_approved_licence(self, sita, checker):
        approved_driver(sita, checker, with_car=False)
        with schema_context("tenant_b"):
            assert services.check_expiry(day(250))["expired"] == 1  # the student ID ran out (200 days), the licence did not
            assert StudentProfile.objects.get(pk=sita.pk).status == S.EXPIRED
            services.refresh_status(StudentProfile.objects.get(pk=sita.pk))
            assert StudentProfile.objects.get(pk=sita.pk).status == S.EXPIRED

    def test_suspended_driver_cannot_change_details(self, sita, checker):
        driver = apply(sita)
        with schema_context("tenant_b"):
            dv.suspend(driver, "Unsafe driving report", actor=checker)
            with pytest.raises(ValidationError, match="suspended"):
                dv.apply(StudentProfile.objects.get(pk=sita.pk), {"full_licence_confirmed": True, "licence_number": "AB123456"})
        with pytest.raises(ValidationError, match="suspended"):
            photo(sita)


# ---------------------------------------------------------------------------
# Encryption of the licence number and the plates
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestPrivateNumbers:
    def test_numbers_are_encrypted_at_rest(self, sita):
        driver = apply(sita, "AB123456")
        with schema_context("tenant_b"):
            vehicle = dv.add_vehicle(sita, car(registration="TEST01"))
            with connection.cursor() as cursor:
                cursor.execute("SELECT number_ciphertext FROM farmconnect_driverprofile WHERE id = %s", [driver.pk])
                raw_number = bytes(cursor.fetchone()[0])
                cursor.execute("SELECT plate_ciphertext FROM farmconnect_vehicle WHERE id = %s", [vehicle.pk])
                raw_plate = bytes(cursor.fetchone()[0])
            assert b"AB123456" not in raw_number and b"TEST01" not in raw_plate
            driver = DriverProfile.objects.get(pk=driver.pk)
            assert dv.licence_number(driver) == "AB123456" and driver.licence_number_hint == "456"
            assert dv.registration(Vehicle.objects.get(pk=vehicle.pk)) == "TEST01"
            assert Vehicle.objects.get(pk=vehicle.pk).registration_hint == "01"

    def test_a_copied_number_cannot_be_opened(self, sita, fc, checker):
        """The encryption is bound to the record: copying the secret to another row fails."""
        from apps.vault import crypto

        driver = apply(sita, "AB123456")
        other = student_in(S.APPROVED, "ram@example.com")
        other_driver = apply(other, "CD654321")
        with schema_context("tenant_b"):
            src = DriverProfile.objects.get(pk=driver.pk)
            DriverProfile.objects.filter(pk=other_driver.pk).update(
                number_kid=src.number_kid, number_wrapped_key=src.number_wrapped_key, number_key_nonce=src.number_key_nonce,
                number_nonce=src.number_nonce, number_ciphertext=src.number_ciphertext)
            with pytest.raises(crypto.VaultError):
                dv.licence_number(DriverProfile.objects.get(pk=other_driver.pk))

    def test_numbers_never_in_staff_lists_details_or_audit(self, sita, officer, staff, checker):
        driver = apply(sita, "AB123456")
        photo(sita)
        with schema_context("tenant_b"):
            dv.add_vehicle(sita, car(registration="TEST01"))
        for client in (officer, staff):
            rows = client.get("/api/farmconnect/staff/drivers/").json()
            detail = client.get(f"/api/farmconnect/staff/drivers/{driver.pk}/").json()
            text = str(rows) + str(detail)
            assert "AB123456" not in text and "TEST01" not in text
            assert detail["licence_number_hint"] == "456" and detail["vehicles"][0]["registration_hint"] == "01"
        with schema_context("tenant_b"):
            for event in AuditEvent.objects.all():
                assert "AB123456" not in str(event.changes) + str(event.metadata) + event.target_repr
                assert "TEST01" not in str(event.changes) + str(event.metadata) + event.target_repr

    def test_numbers_route_needs_approve_and_is_audited(self, sita, officer, staff, viewer):
        driver = apply(sita, "AB123456")
        with schema_context("tenant_b"):
            vehicle = dv.add_vehicle(sita, car(registration="TEST01"))
        assert staff.get(f"/api/farmconnect/staff/drivers/{driver.pk}/numbers/").status_code == 403
        assert viewer.get(f"/api/farmconnect/staff/drivers/{driver.pk}/numbers/").status_code == 403
        response = officer.get(f"/api/farmconnect/staff/drivers/{driver.pk}/numbers/")
        assert response.status_code == 200
        assert response.json() == {"licence_number": "AB123456", "vehicles": [{"id": str(vehicle.pk), "registration": "TEST01"}]}
        officer.get(f"/api/farmconnect/staff/drivers/{driver.pk}/numbers/")
        with schema_context("tenant_b"):
            views = AuditEvent.objects.filter(action="farmconnect.driver_number_view")
            assert views.count() == 2 and views.first().actor_email == "checker@b.test"
            assert views.first().target_id == str(driver.pk)

    def test_the_driver_sees_their_own_numbers(self, sita, me):
        apply(sita, "AB123456")
        with schema_context("tenant_b"):
            dv.add_vehicle(sita, car(registration="TEST01"))
        body = me.get("/api/farmconnect/me/driver/").json()
        assert body["licence_number"] == "AB123456" and body["vehicles"][0]["registration"] == "TEST01"


# ---------------------------------------------------------------------------
# Staff decisions on the driver
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestDriverChecks:
    def test_approving_the_photo_approves_the_driver(self, sita, officer, driver_emails):
        driver = apply(sita)
        photo(sita)
        doc = licence_doc(sita)
        response = officer.post(f"/api/farmconnect/documents/{doc.pk}/decision/", {"approve": True, "expires_on": day(500).isoformat()}, **J)
        assert response.status_code == 200
        driver = get(DriverProfile, driver.pk)
        assert driver.status == DS.APPROVED and driver.licence_expires == day(500) and driver.reviewer.email == "checker@b.test"
        assert get(StudentDocument, doc.pk).status == DOC.APPROVED
        assert ("approved", "") in driver_emails
        with schema_context("tenant_b"):
            assert AuditEvent.objects.filter(action="farmconnect.driver_decision", metadata__decision="approved").count() == 1

    def test_rejecting_the_photo_rejects_the_driver(self, sita, officer, driver_emails):
        driver = apply(sita)
        photo(sita)
        doc = licence_doc(sita)
        assert officer.post(f"/api/farmconnect/documents/{doc.pk}/decision/", {"approve": False}, **J).status_code == 400
        response = officer.post(f"/api/farmconnect/documents/{doc.pk}/decision/", {"approve": False, "reason": "This is a learner licence"}, **J)
        assert response.status_code == 200
        driver = get(DriverProfile, driver.pk)
        assert driver.status == DS.REJECTED and driver.reason == "This is a learner licence"
        assert ("rejected", "") in driver_emails
        # a new photo starts a new check
        assert photo(sita).status == DS.UNDER_REVIEW

    def test_approve_needs_a_future_expiry(self, sita, checker):
        apply(sita)
        photo(sita)
        with schema_context("tenant_b"):
            with pytest.raises(ValidationError, match="licence has already expired"):
                services.decide(licence_doc(sita), True, expires_on=TODAY(), actor=checker)

    def test_nobody_checks_their_own(self, sita, fc):
        driver = apply(sita)
        photo(sita)
        with schema_context("tenant_b"):
            vehicle = dv.add_vehicle(sita, car())
            me_as_staff = StudentProfile.objects.get(pk=sita.pk).user
            with pytest.raises(ValidationError, match="own"):
                services.decide(licence_doc(sita), True, expires_on=day(300), actor=me_as_staff)
            with pytest.raises(ValidationError, match="own"):
                dv.decide(driver, False, reason="no", actor=me_as_staff)
            with pytest.raises(ValidationError, match="own"):
                dv.decide_vehicle(vehicle, True, actor=me_as_staff)
            with pytest.raises(ValidationError, match="own"):
                dv.suspend(driver, "abc", actor=me_as_staff)

    def test_new_number_is_checked_again_and_staff_approve_it(self, sita, checker, officer):
        driver, _ = approved_driver(sita, checker)
        with schema_context("tenant_b"):
            dv.apply(StudentProfile.objects.get(pk=sita.pk), {"full_licence_confirmed": True, "licence_number": "AB123456"})
            assert DriverProfile.objects.get(pk=driver.pk).status == DS.APPROVED  # same number: nothing changes
            dv.apply(StudentProfile.objects.get(pk=sita.pk), {"full_licence_confirmed": True, "licence_number": "XY999999"})
            assert DriverProfile.objects.get(pk=driver.pk).status == DS.UNDER_REVIEW
        response = officer.post(f"/api/farmconnect/staff/drivers/{driver.pk}/decision/", {"approve": True}, **J)
        assert response.status_code == 200 and response.json()["status"] == DS.APPROVED
        assert officer.post(f"/api/farmconnect/staff/drivers/{driver.pk}/decision/", {"approve": True}, **J).status_code == 400

    def test_driver_decision_rules(self, sita, officer, staff):
        driver = apply(sita)
        assert officer.post(f"/api/farmconnect/staff/drivers/{driver.pk}/decision/", {"approve": True}, **J).status_code == 400  # draft
        photo(sita)
        assert officer.post(f"/api/farmconnect/staff/drivers/{driver.pk}/decision/", {"approve": "yes"}, **J).status_code == 400
        response = officer.post(f"/api/farmconnect/staff/drivers/{driver.pk}/decision/", {"approve": True}, **J)
        assert response.status_code == 400 and "licence photo" in response.json()["detail"]  # photo not approved yet
        assert staff.post(f"/api/farmconnect/staff/drivers/{driver.pk}/decision/", {"approve": False, "reason": "No"}, **J).status_code == 403
        assert officer.post(f"/api/farmconnect/staff/drivers/{driver.pk}/decision/", {"approve": False, "reason": "x"}, **J).status_code == 400
        response = officer.post(f"/api/farmconnect/staff/drivers/{driver.pk}/decision/", {"approve": False, "reason": "Name does not match"}, **J)
        assert response.status_code == 200 and response.json()["status"] == DS.REJECTED and response.json()["reason"] == "Name does not match"

    def test_renewal_keeps_an_approved_driver_driving(self, sita, checker, driver_emails):
        driver, _ = approved_driver(sita, checker)
        assert photo(sita).status == DS.APPROVED
        with schema_context("tenant_b"):
            services.decide(licence_doc(sita), False, reason="Blurry", actor=checker)
            assert DriverProfile.objects.get(pk=driver.pk).status == DS.APPROVED
        assert ("renewal_rejected", "") in driver_emails
        photo(sita)
        with schema_context("tenant_b"):
            services.decide(licence_doc(sita), True, expires_on=day(1500), actor=checker)
            driver = DriverProfile.objects.get(pk=driver.pk)
            assert driver.status == DS.APPROVED and driver.licence_expires == day(1500)
            old = StudentDocument.objects.filter(student=sita, kind="driver_licence", status=DOC.REPLACED)
            assert old.count() == 1  # the first approved photo is replaced
            assert StudentDocument.objects.filter(student=sita, kind="student_id", status=DOC.APPROVED).count() == 1

    def test_suspend_and_reinstate(self, sita, checker, staff, viewer, officer, driver_emails):
        driver, _ = approved_driver(sita, checker)
        assert viewer.post(f"/api/farmconnect/staff/drivers/{driver.pk}/suspend/", {"reason": "Report"}, **J).status_code == 403
        assert staff.post(f"/api/farmconnect/staff/drivers/{driver.pk}/suspend/", {"reason": ""}, **J).status_code == 400
        response = staff.post(f"/api/farmconnect/staff/drivers/{driver.pk}/suspend/", {"reason": "Passenger report"}, **J)
        assert response.status_code == 200 and response.json()["status"] == DS.SUSPENDED
        assert ("suspended", "") in driver_emails
        assert staff.post(f"/api/farmconnect/staff/drivers/{driver.pk}/suspend/", {"reason": "Again"}, **J).status_code == 400
        with schema_context("tenant_b"):
            assert dv.why_not(DriverProfile.objects.get(pk=driver.pk)) == ["The driver account is suspended."]
        response = officer.post(f"/api/farmconnect/staff/drivers/{driver.pk}/reinstate/", **J)
        assert response.status_code == 200 and response.json()["status"] == DS.APPROVED and response.json()["reason"] == ""
        assert viewer.post(f"/api/farmconnect/staff/drivers/{driver.pk}/reinstate/", **J).status_code == 403
        assert staff.post(f"/api/farmconnect/staff/drivers/{driver.pk}/reinstate/", **J).status_code == 400  # not suspended
        with schema_context("tenant_b"):
            actions = list(AuditEvent.objects.filter(action__in=["farmconnect.driver_suspend", "farmconnect.driver_reinstate"])
                           .order_by("id").values_list("action", flat=True))
        assert actions == ["farmconnect.driver_suspend", "farmconnect.driver_reinstate"]

    def test_a_photo_approved_while_suspended_keeps_the_driver_suspended(self, sita, checker):
        driver = apply(sita)
        photo(sita)
        with schema_context("tenant_b"):
            dv.suspend(driver, "Report", actor=checker)
            services.decide(licence_doc(sita), True, expires_on=day(400), actor=checker)
            assert DriverProfile.objects.get(pk=driver.pk).status == DS.SUSPENDED
            assert dv.reinstate(driver, actor=checker).status == DS.APPROVED  # now the approved photo counts

    def test_an_expired_approved_photo_does_not_count(self, sita, checker, officer):
        driver, _ = approved_driver(sita, checker, with_car=False)
        with schema_context("tenant_b"):
            StudentDocument.objects.filter(student=sita, kind="driver_licence").update(expires_on=TODAY())
            dv.suspend(driver, "Check", actor=checker)
            assert dv.reinstate(driver, actor=checker).status == DS.DRAFT
            dv.apply(StudentProfile.objects.get(pk=sita.pk), {"full_licence_confirmed": True, "licence_number": "XY999999"})
            DriverProfile.objects.filter(pk=driver.pk).update(status=DS.UNDER_REVIEW)
        response = officer.post(f"/api/farmconnect/staff/drivers/{driver.pk}/decision/", {"approve": True}, **J)
        assert response.status_code == 400 and "current licence photo" in response.json()["detail"]

    def test_approving_clears_an_old_reminder(self, sita, checker):
        driver, _ = approved_driver(sita, checker, with_car=False)
        with schema_context("tenant_b"):
            DriverProfile.objects.filter(pk=driver.pk).update(reminded_at=timezone.now())
        photo(sita)
        with schema_context("tenant_b"):
            services.decide(licence_doc(sita), True, expires_on=day(1500), actor=checker)
            assert DriverProfile.objects.get(pk=driver.pk).reminded_at is None

    def test_reinstate_goes_back_to_what_the_photos_say(self, sita, checker):
        driver = apply(sita)
        with schema_context("tenant_b"):
            dv.suspend(driver, "Check", actor=checker)
            assert dv.reinstate(driver, actor=checker).status == DS.DRAFT
        photo(sita)
        with schema_context("tenant_b"):
            dv.suspend(driver, "Check", actor=checker)
            assert dv.reinstate(driver, actor=checker).status == DS.UNDER_REVIEW

    def test_suspending_the_student_suspends_the_driver(self, sita, checker):
        driver, _ = approved_driver(sita, checker)
        boss_user = make_user("tenant_b", "boss2@b.test")
        with schema_context("tenant_b"):
            services.set_account(StudentProfile.objects.get(pk=sita.pk), "suspend", reason="Rules broken", actor=boss_user)
            driver = DriverProfile.objects.get(pk=driver.pk)
            assert driver.status == DS.SUSPENDED and "account is suspended" in driver.reason

    def test_closing_the_account_deletes_numbers_and_plates(self, sita, me, checker):
        driver, vehicle = approved_driver(sita, checker)
        assert me.post("/api/farmconnect/me/close/", {"confirm": "CLOSE"}, **J).status_code == 200
        with schema_context("tenant_b"):
            driver = DriverProfile.objects.get(pk=driver.pk)
            vehicle = Vehicle.objects.get(pk=vehicle.pk)
            assert driver.status == DS.SUSPENDED and driver.number_ciphertext is None and driver.licence_number_hint == ""
            assert dv.licence_number(driver) == ""
            assert vehicle.status == VS.RETIRED and vehicle.plate_ciphertext is None and vehicle.registration_hint == ""
            assert dv.registration(vehicle) == ""
            assert StudentDocument.objects.get(student=sita, kind="driver_licence").file_deleted_at is not None
            with pytest.raises(ValidationError, match="closed"):
                dv.reinstate(driver, actor=checker)


# ---------------------------------------------------------------------------
# Cars
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestCars:
    def test_add_change_retire(self, sita, me, checker):
        apply(sita)
        response = me.post("/api/farmconnect/me/vehicles/", car(), **J)
        assert response.status_code == 201
        body = response.json()
        assert body["status"] == VS.UNDER_REVIEW and body["registration"] == "ABC123" and body["current"] is False
        with schema_context("tenant_b"):
            dv.decide_vehicle(Vehicle.objects.get(pk=body["id"]), True, actor=checker)
        assert me.get("/api/farmconnect/me/driver/").json()["vehicles"][0]["current"] is True
        response = me.patch(f"/api/farmconnect/me/vehicles/{body['id']}/", {"colour": "Red"}, **J)
        assert response.status_code == 200 and response.json()["status"] == VS.UNDER_REVIEW and response.json()["colour"] == "Red"
        with schema_context("tenant_b"):
            assert AuditEvent.objects.get(action="farmconnect.vehicle_change").metadata == {"fields": ["colour"]}
        response = me.post(f"/api/farmconnect/me/vehicles/{body['id']}/retire/", **J)
        assert response.status_code == 200 and response.json()["status"] == VS.RETIRED
        assert me.get("/api/farmconnect/me/driver/").json()["vehicles"] == []
        assert me.patch(f"/api/farmconnect/me/vehicles/{body['id']}/", {"colour": "Blue"}, **J).status_code == 400
        assert me.post(f"/api/farmconnect/me/vehicles/{body['id']}/retire/", **J).status_code == 400

    @pytest.mark.parametrize("field,value", [("registration", "ABC-1234"), ("registration", "AB 1!"), ("registration", ""),
                                             ("plate", None), ("passenger_seats", 0), ("passenger_seats", 8), ("passenger_seats", True),
                                             ("year", 1984), ("year", "old"), ("make", ""), ("model", "x" * 41), ("colour", ""),
                                             ("rego_expires", "today"), ("insured", False), ("insured", "true")])
    def test_bad_cars(self, sita, me, field, value):
        apply(sita)
        data = car(**{field: value}) if field != "plate" else {k: v for k, v in car().items() if k != "registration"}
        response = me.post("/api/farmconnect/me/vehicles/", data, **J)
        expected = "registration" if field == "plate" else field
        assert response.status_code == 400 and expected in response.json()["fields"]

    @pytest.mark.parametrize("field", ["rego_expires", "wof_expires"])
    def test_dates_must_be_in_the_future(self, sita, me, field):
        apply(sita)
        for when in (TODAY(), day(-3)):
            response = me.post("/api/farmconnect/me/vehicles/", car(**{field: when.isoformat()}), **J)
            assert response.status_code == 400 and field in response.json()["fields"]
        assert me.post("/api/farmconnect/me/vehicles/", car(**{field: day(1).isoformat()}), **J).status_code == 201

    def test_year_up_to_next_year(self, sita, me):
        apply(sita)
        assert me.post("/api/farmconnect/me/vehicles/", car(year=TODAY().year + 1), **J).status_code == 201
        assert me.post("/api/farmconnect/me/vehicles/", car(year=TODAY().year + 2), **J).status_code == 400
        assert me.post("/api/farmconnect/me/vehicles/", car(year=1985, passenger_seats=7), **J).status_code == 201

    def test_any_change_is_checked_again(self, sita, checker):
        apply(sita)
        with schema_context("tenant_b"):
            vehicle = dv.add_vehicle(sita, car())
            for change in ({"registration": "NEW1"}, {"passenger_seats": 2}, {"wof_expires": day(300).isoformat()}, {"make": "Honda"}):
                dv.decide_vehicle(Vehicle.objects.get(pk=vehicle.pk), True, actor=checker)
                changed = dv.change_vehicle(Vehicle.objects.get(pk=vehicle.pk), change)
                assert changed.status == VS.UNDER_REVIEW and changed.reviewer is None, change
            assert dv.registration(Vehicle.objects.get(pk=vehicle.pk)) == "NEW1"
            dv.decide_vehicle(Vehicle.objects.get(pk=vehicle.pk), True, actor=checker)
            same = dv.change_vehicle(Vehicle.objects.get(pk=vehicle.pk), {"make": "Honda", "registration": "new 1"})
            assert same.status == VS.APPROVED  # nothing really changed

    def test_at_most_three_cars(self, sita, me):
        apply(sita)
        ids = [me.post("/api/farmconnect/me/vehicles/", car(), **J).json()["id"] for _ in range(3)]
        response = me.post("/api/farmconnect/me/vehicles/", car(), **J)
        assert response.status_code == 400 and "up to 3" in response.json()["detail"]
        me.post(f"/api/farmconnect/me/vehicles/{ids[0]}/retire/", **J)
        assert me.post("/api/farmconnect/me/vehicles/", car(), **J).status_code == 201

    def test_cars_need_a_driver_profile_that_may_change(self, sita, me, checker):
        assert me.post("/api/farmconnect/me/vehicles/", car(), **J).status_code == 400
        driver = apply(sita)
        with schema_context("tenant_b"):
            vehicle = dv.add_vehicle(sita, car())
            dv.suspend(driver, "Report", actor=checker)
        assert me.post("/api/farmconnect/me/vehicles/", car(), **J).status_code == 400
        assert me.patch(f"/api/farmconnect/me/vehicles/{vehicle.pk}/", {"colour": "Red"}, **J).status_code == 400

    def test_another_drivers_car_is_not_found(self, sita, me, fc):
        other = student_in(S.APPROVED, "ram@example.com")
        apply(other)
        with schema_context("tenant_b"):
            vehicle = dv.add_vehicle(other, car())
        apply(sita)
        assert me.patch(f"/api/farmconnect/me/vehicles/{vehicle.pk}/", {"colour": "Red"}, **J).status_code == 404
        assert me.post(f"/api/farmconnect/me/vehicles/{vehicle.pk}/retire/", **J).status_code == 404

    def test_staff_decide_on_cars(self, sita, officer, staff, driver_emails):
        driver = apply(sita)
        with schema_context("tenant_b"):
            vehicle = dv.add_vehicle(sita, car())
        path = f"/api/farmconnect/staff/vehicles/{vehicle.pk}/decision/"
        assert staff.post(path, {"approve": True}, **J).status_code == 403
        assert officer.post(path, {"approve": 1}, **J).status_code == 400
        assert officer.post(path, {"approve": False, "reason": ""}, **J).status_code == 400
        response = officer.post(path, {"approve": False, "reason": "WoF date looks wrong"}, **J)
        assert response.status_code == 200 and response.json()["id"] == str(driver.pk)
        assert response.json()["vehicles"][0]["status"] == VS.REJECTED and response.json()["vehicles"][0]["reason"] == "WoF date looks wrong"
        assert ("vehicle_rejected", str(vehicle.pk)) in driver_emails
        assert officer.post(path, {"approve": True}, **J).status_code == 400  # already decided
        with schema_context("tenant_b"):
            dv.change_vehicle(Vehicle.objects.get(pk=vehicle.pk), {"wof_expires": day(90).isoformat()})
        assert officer.post(path, {"approve": True}, **J).json()["vehicles"][0]["status"] == VS.APPROVED
        assert ("vehicle_approved", str(vehicle.pk)) in driver_emails

    def test_cannot_approve_a_car_whose_dates_passed_while_waiting(self, sita, checker):
        apply(sita)
        with schema_context("tenant_b"):
            vehicle = dv.add_vehicle(sita, car())
            Vehicle.objects.filter(pk=vehicle.pk).update(wof_expires=TODAY())
            with pytest.raises(ValidationError, match="no longer current"):
                dv.decide_vehicle(vehicle, True, actor=checker)
            Vehicle.objects.filter(pk=vehicle.pk).update(wof_expires=day(5), rego_expires=TODAY())
            with pytest.raises(ValidationError, match="no longer current"):
                dv.decide_vehicle(vehicle, True, actor=checker)
            Vehicle.objects.filter(pk=vehicle.pk).update(rego_expires=day(5), insured=False)
            with pytest.raises(ValidationError, match="no longer current"):
                dv.decide_vehicle(vehicle, True, actor=checker)


# ---------------------------------------------------------------------------
# Can this driver offer rides?
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestCanPublishTrips:
    def test_an_approved_driver_with_a_current_car_can(self, sita, me, checker):
        approved_driver(sita, checker)
        body = me.get("/api/farmconnect/me/driver/").json()
        assert body["can_publish_trips"] is True and body["why_not"] == []

    def test_each_reason(self, sita, checker):
        driver, vehicle = approved_driver(sita, checker)
        car_needed = "A checked car with current registration, WoF and insurance is needed."
        with schema_context("tenant_b"):
            def reasons(today=None):
                return dv.why_not(DriverProfile.objects.select_related("student").get(pk=driver.pk), today)

            assert reasons() == []
            assert dv.can_publish_trips(None) is False
            Vehicle.objects.filter(pk=vehicle.pk).update(wof_expires=day(-1))
            assert reasons() == [car_needed]
            Vehicle.objects.filter(pk=vehicle.pk).update(wof_expires=TODAY())
            assert reasons() == []  # valid on the day itself
            Vehicle.objects.filter(pk=vehicle.pk).update(rego_expires=day(-1))
            assert reasons() == [car_needed]
            Vehicle.objects.filter(pk=vehicle.pk).update(rego_expires=day(9), insured=False)
            assert reasons() == [car_needed]
            Vehicle.objects.filter(pk=vehicle.pk).update(insured=True, status=VS.UNDER_REVIEW)
            assert reasons() == [car_needed]
            Vehicle.objects.filter(pk=vehicle.pk).update(status=VS.APPROVED)
            DriverProfile.objects.filter(pk=driver.pk).update(licence_expires=day(-1))
            assert reasons() == [dv.DRIVER_WHY[DS.EXPIRED]]
            DriverProfile.objects.filter(pk=driver.pk).update(licence_expires=TODAY())
            assert reasons() == []
            for status in (DS.DRAFT, DS.UNDER_REVIEW, DS.REJECTED, DS.SUSPENDED, DS.EXPIRED):
                DriverProfile.objects.filter(pk=driver.pk).update(status=status)
                assert reasons() == [dv.DRIVER_WHY[status]], status
            DriverProfile.objects.filter(pk=driver.pk).update(status=DS.APPROVED)
            StudentProfile.objects.filter(pk=sita.pk).update(status=S.EXPIRED)
            assert reasons() == ["The student account must be verified."]
            assert reasons(day(800)) == ["The student account must be verified.", dv.DRIVER_WHY[DS.EXPIRED], car_needed]


# ---------------------------------------------------------------------------
# Daily job
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestExpiryJob:
    def test_reminders_once_then_expiry(self, sita, checker, driver_emails):
        driver, vehicle = approved_driver(sita, checker)
        with schema_context("tenant_b"):
            DriverProfile.objects.filter(pk=driver.pk).update(licence_expires=day(40))
            Vehicle.objects.filter(pk=vehicle.pk).update(wof_expires=day(50), rego_expires=day(60))
            driver_emails.clear()
            zero = {"drivers_expired": 0, "drivers_reminded": 0, "vehicles_expired": 0, "vehicles_reminded": 0}
            assert dv.check_expiry() == zero
            assert dv.check_expiry(day(10)) == {**zero, "drivers_reminded": 1}
            assert dv.check_expiry(day(11)) == zero  # once only
            assert dv.check_expiry(day(20)) == {**zero, "vehicles_reminded": 1}
            assert dv.check_expiry(day(21)) == zero
            assert driver_emails == [("expiring", ""), ("vehicle_expiring", str(vehicle.pk))]
            assert dv.check_expiry(day(40)) == zero  # the last valid day
            assert dv.check_expiry(day(41)) == {**zero, "drivers_expired": 1}
            assert DriverProfile.objects.get(pk=driver.pk).status == DS.EXPIRED
            assert StudentDocument.objects.get(student=sita, kind="driver_licence").status == DOC.EXPIRED
            assert StudentProfile.objects.get(pk=sita.pk).status == S.APPROVED  # the student account is untouched
            assert dv.check_expiry(day(51)) == {**zero, "vehicles_expired": 1}
            assert Vehicle.objects.get(pk=vehicle.pk).status == VS.EXPIRED
            assert ("expired", "") in driver_emails and ("vehicle_expired", str(vehicle.pk)) in driver_emails
            assert AuditEvent.objects.filter(action__in=["farmconnect.driver_expired", "farmconnect.vehicle_expired"]).count() == 2

    def test_rego_expiry_also_counts(self, sita, checker):
        _, vehicle = approved_driver(sita, checker)
        with schema_context("tenant_b"):
            Vehicle.objects.filter(pk=vehicle.pk).update(rego_expires=day(3), wof_expires=day(300))
            assert dv.check_expiry()["vehicles_reminded"] == 1
            assert dv.check_expiry(day(4))["vehicles_expired"] == 1

    def test_expired_driver_and_car_come_back_after_a_new_check(self, sita, checker):
        driver, vehicle = approved_driver(sita, checker)
        with schema_context("tenant_b"):
            dv.check_expiry(day(800))
            assert DriverProfile.objects.get(pk=driver.pk).status == DS.EXPIRED
        assert photo(sita).status == DS.UNDER_REVIEW
        with schema_context("tenant_b"):
            services.decide(licence_doc(sita), True, expires_on=day(1000), actor=checker)
            driver = DriverProfile.objects.get(pk=driver.pk)
            assert driver.status == DS.APPROVED and driver.reminded_at is None
            Vehicle.objects.filter(pk=vehicle.pk).update(status=VS.EXPIRED, reminded_at=timezone.now())
            renewed = dv.change_vehicle(Vehicle.objects.get(pk=vehicle.pk), {"wof_expires": day(300).isoformat()})
            assert renewed.status == VS.UNDER_REVIEW and renewed.reminded_at is None

    def test_the_daily_task_runs_both_checks(self, sita, checker, monkeypatch):
        approved_driver(sita, checker)
        result = tasks.check_expiry_task()
        assert "tenant_b" in str(result) and "drivers" in str(result) and "student_ids" in str(result)


# ---------------------------------------------------------------------------
# Menus, staff lists and other businesses
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestAccessAndLists:
    def test_driver_portal_code_only_for_approved_drivers(self, sita, me, checker):
        assert "farmconnect.driver" not in me.get("/api/rbac/me/permissions/").json()["usable"]
        apply(sita)
        assert "farmconnect.driver" not in me.get("/api/rbac/me/permissions/").json()["usable"]
        approved_driver(sita, checker)
        usable = me.get("/api/rbac/me/permissions/").json()["usable"]
        assert "farmconnect.driver" in usable and "farmconnect.student" in usable

    def test_students_cannot_use_staff_routes(self, sita, me):
        driver = apply(sita)
        with schema_context("tenant_b"):
            vehicle = dv.add_vehicle(sita, car())
        for path in ("staff/drivers/", f"staff/drivers/{driver.pk}/", f"staff/drivers/{driver.pk}/numbers/"):
            assert me.get(f"/api/farmconnect/{path}").status_code == 403
        for path in (f"staff/drivers/{driver.pk}/decision/", f"staff/drivers/{driver.pk}/suspend/",
                     f"staff/drivers/{driver.pk}/reinstate/", f"staff/vehicles/{vehicle.pk}/decision/"):
            assert me.post(f"/api/farmconnect/{path}", {"approve": True, "reason": "abc"}, **J).status_code == 403

    def test_staff_without_a_student_account_cannot_use_student_routes(self, staff):
        assert staff.get("/api/farmconnect/me/driver/").status_code == 403
        assert staff.post("/api/farmconnect/me/vehicles/", car(), **J).status_code == 403

    def test_queue_and_filters(self, sita, officer, viewer, checker, fc):
        waiting = apply(sita)
        photo(sita)
        other = student_in(S.APPROVED, "ram@example.com")
        done, _ = approved_driver(other, checker, with_car=False)
        third = student_in(S.APPROVED, "gita@example.com")
        car_only, _ = approved_driver(third, checker, with_car=False)
        with schema_context("tenant_b"):
            dv.add_vehicle(third, car())
        rows = viewer.get("/api/farmconnect/staff/drivers/").json()
        assert [r["id"] for r in rows] == [str(waiting.pk), str(car_only.pk)]  # waiting drivers or cars, oldest first
        assert [r["vehicles_to_check"] for r in rows] == [0, 1]
        rows = officer.get("/api/farmconnect/staff/drivers/?status=approved").json()
        assert {r["id"] for r in rows} == {str(done.pk), str(car_only.pk)}
        assert officer.get("/api/farmconnect/staff/drivers/?status=nope").status_code == 400
        rows = officer.get(f"/api/farmconnect/staff/drivers/?student={other.pk}").json()
        assert [r["id"] for r in rows] == [str(done.pk)] and rows[0]["student"]["public_username"] == other.public_username
        assert officer.get(f"/api/farmconnect/staff/drivers/?student={new_student('x@example.com').pk}").json() == []
        assert officer.get("/api/farmconnect/staff/drivers/?student=bad").status_code == 400
        detail = viewer.get(f"/api/farmconnect/staff/drivers/{waiting.pk}/").json()
        assert detail["licence_document"]["status"] == DOC.UNDER_REVIEW and detail["can_publish_trips"] is False
        assert detail["student"]["student_code"] == sita.student_code

    def test_staff_can_open_the_licence_photo(self, sita, officer, staff):
        apply(sita)
        photo(sita)
        doc = licence_doc(sita)
        assert staff.get(f"/api/farmconnect/documents/{doc.pk}/file/").status_code == 403
        response = officer.get(f"/api/farmconnect/documents/{doc.pk}/file/")
        assert response.status_code == 200 and response.content == PNG

    def test_another_business_cannot_see_drivers(self, sita, tenant_a, client_for, checker):
        driver, vehicle = approved_driver(sita, checker)
        licensing.set_entitlements(tenant_a, licensing.active_modules(tenant_a) - licensing.CORE_MODULES | {"farmconnect"})
        licensing.set_module_enabled(tenant_a, "farmconnect", True)
        user = make_user("tenant_a", "officer-a@a.test")
        give_role("tenant_a", user, "verification_officer")
        other = api_client(client_for, tenant_a, "officer-a@a.test")
        assert other.get("/api/farmconnect/staff/drivers/").json() == []
        assert other.get(f"/api/farmconnect/staff/drivers/{driver.pk}/").status_code == 404
        assert other.get(f"/api/farmconnect/staff/drivers/{driver.pk}/numbers/").status_code == 404
        assert other.post(f"/api/farmconnect/staff/vehicles/{vehicle.pk}/decision/", {"approve": False, "reason": "abc"}, **J).status_code == 404

    def test_the_module_off_closes_the_driver_pages(self, sita, me, fc):
        licensing.set_module_enabled(fc, "farmconnect", False)
        assert me.get("/api/farmconnect/me/driver/").status_code in (403, 404)
        assert me.post("/api/farmconnect/me/vehicles/", car(), **J).status_code in (403, 404)

    def test_emails_say_the_right_thing(self, sita, checker):
        driver, vehicle = approved_driver(sita, checker)
        with schema_context("tenant_b"):
            driver = DriverProfile.objects.select_related("student").get(pk=driver.pk)
            for kind in dv.SUBJECTS:
                body = dv.email_body(driver, kind, vehicle, "https://x.test")
                assert body.startswith("Kia ora ") and "https://x.test/app/student/driving" in body and "does not guarantee" in body
            assert "Toyota Corolla (Silver)" in dv.email_body(driver, "vehicle_approved", vehicle, "")
            assert "AB123456" not in str([dv.email_body(driver, k, vehicle, "") for k in dv.SUBJECTS])
            from django.core import mail

            assert dv.send_email(driver, "approved") is True
            assert mail.outbox[-1].subject == dv.SUBJECTS["approved"] and mail.outbox[-1].to == ["sita@example.com"]
