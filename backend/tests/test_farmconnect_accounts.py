"""
FarmConnect task F.1 (D-185 to D-188): sign-up, email check, profiles,
encrypted private documents, the verification queue and decisions, account
statuses, expiry, closing an account, permissions and privacy.

tenant_b gets the farmconnect module in these tests; tenant_a does not.
"""
from datetime import timedelta
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.core import mail, signing
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from django_tenants.utils import schema_context

from apps.audit.models import AuditEvent
from apps.farmconnect import files, services, tasks
from apps.farmconnect.models import College, FarmConnectSettings, StudentDocument, StudentProfile
from apps.licensing import services as licensing
from tests.conftest import PASSWORD, make_user
from tests.test_rbac import api_client, give_role, make_role

S = StudentProfile.Status
D = StudentDocument.Status
TODAY = timezone.localdate
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 200
PDF = b"%PDF-1.7\n" + b"x" * 200
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 200


@pytest.fixture(autouse=True)
def private_media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    return settings.MEDIA_ROOT


@pytest.fixture(autouse=True)
def emails(monkeypatch):
    sent = []
    monkeypatch.setattr(tasks.student_email_task, "delay", lambda schema, pk, kind: sent.append((schema, kind)))
    monkeypatch.setattr(services.transaction, "on_commit", lambda fn, *a, **k: fn())
    return sent


@pytest.fixture
def fc(tenant_b):
    licensing.set_entitlements(tenant_b, licensing.active_modules(tenant_b) - licensing.CORE_MODULES | {"farmconnect"})
    licensing.set_module_enabled(tenant_b, "farmconnect", True)
    with schema_context("tenant_b"):
        College.objects.create(name="Test Institute of Technology", city="Auckland")
    return tenant_b


def college_id():
    with schema_context("tenant_b"):
        return College.objects.get().pk


def sign_up_data(**changes):
    data = {"email": "sita@example.com", "password": PASSWORD, "first_name": "Sita", "last_name": "Gurung", "nz_mobile": "021 555 0101",
            "whatsapp": "+977 984 1234567", "telegram": "@sita_g", "college": college_id(), "course": "Diploma in IT",
            "declared_nepali_student": True, "accept_terms": True}
    data.update(changes)
    return data


@pytest.fixture
def web(fc, client_for):
    client = client_for(fc)
    client.get("/api/auth/csrf/")
    return client


def post(client, path, data=None, **kw):
    return client.post(path, data or {}, content_type="application/json", REMOTE_ADDR=kw.pop("ip", "203.0.113.9"), **kw)


def new_student(email="sita@example.com", *, verify=True, **changes) -> StudentProfile:
    with schema_context("tenant_b"):
        profile = services.register(sign_up_data(email=email, **changes))
        if verify:
            profile = services.verify_email(services.verify_token(profile))
        return profile


def upload(profile, data=PNG, name="id.png"):
    with schema_context("tenant_b"):
        return services.upload_document(profile, SimpleUploadedFile(name, data, content_type="image/png"))


@pytest.fixture
def checker(fc):
    user = make_user("tenant_b", "checker@b.test")  # the staff app's API (staff=True would need two-step verification here)
    give_role("tenant_b", user, "verification_officer")
    return user


# ---------------------------------------------------------------------------
# Signing up
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestSignUp:
    def test_sign_up_then_check_the_email(self, web, emails):
        response = post(web, "/api/farmconnect/sign-up/", sign_up_data())
        assert response.status_code == 201 and "Check your email" in response.json()["detail"]
        with schema_context("tenant_b"):
            profile = StudentProfile.objects.select_related("user").get()
            assert (profile.status, profile.public_username, profile.student_code) == (S.PENDING_EMAIL, None, None)
            assert (profile.nz_mobile, profile.whatsapp, profile.telegram) == ("+64215550101", "+9779841234567", "sita_g")
            assert profile.user.email == "sita@example.com" and not profile.user.is_staff and profile.user.check_password(PASSWORD)
            event = AuditEvent.objects.get(action="farmconnect.register")
            assert "Sita" not in str(event.metadata) + event.target_repr and "0101" not in str(event.metadata)
            token = services.verify_token(profile)
        assert emails == [("tenant_b", "verify")]
        checked = post(web, "/api/farmconnect/verify-email/", {"token": token})
        assert checked.status_code == 200
        with schema_context("tenant_b"):
            profile.refresh_from_db()
            assert profile.status == S.PENDING_DOCUMENTS and profile.email_verified_at
            assert profile.public_username.startswith("student-") and len(profile.public_username) == 13
            assert profile.student_code == f"FC-{TODAY().year}-0001"
        again = post(web, "/api/farmconnect/verify-email/", {"token": token})  # opening the link twice is fine
        assert again.status_code == 200 and again.json()["public_username"] == profile.public_username

    def test_student_codes_count_up(self, fc):
        first, second = new_student("a@example.com"), new_student("b@example.com")
        assert (first.student_code[-4:], second.student_code[-4:]) == ("0001", "0002")

    def test_an_existing_email_gets_the_same_answer_and_nothing_happens(self, web, emails):
        make_user("tenant_b", "sita@example.com")
        response = post(web, "/api/farmconnect/sign-up/", sign_up_data(email="SITA@example.com"))
        assert response.status_code == 201 and "Check your email" in response.json()["detail"]
        with schema_context("tenant_b"):
            assert not StudentProfile.objects.exists()
            assert AuditEvent.objects.filter(action="farmconnect.register_existing").exists()
        assert emails == []

    @pytest.mark.parametrize("changes, field", [
        ({"email": "not-an-email"}, "email"),
        ({"password": "short"}, "password"),
        ({"password": "sita@example.com"}, "password"),
        ({"declared_nepali_student": False}, "declared_nepali_student"),
        ({"declared_nepali_student": "yes"}, "declared_nepali_student"),
        ({"accept_terms": None}, "accept_terms"),
        ({"first_name": " "}, "first_name"),
        ({"last_name": "x" * 61}, "last_name"),
        ({"nz_mobile": ""}, "nz_mobile"),
        ({"nz_mobile": "09 379 1000"}, "nz_mobile"),  # a real-format Auckland landline, not a mobile
        ({"nz_mobile": "+977 984 1234567"}, "nz_mobile"),
        ({"whatsapp": "123"}, "whatsapp"),
        ({"telegram": "bad name!"}, "telegram"),
        ({"college": 999999}, "college"),
        ({"study_ends": "soon"}, "study_ends"),
        ({"study_ends": (TODAY() - timedelta(days=400)).isoformat()}, "study_ends"),
    ])
    def test_mistakes(self, web, changes, field):
        response = post(web, "/api/farmconnect/sign-up/", sign_up_data(**changes))
        assert response.status_code == 400 and field in response.json()["fields"]
        with schema_context("tenant_b"):
            assert not StudentProfile.objects.exists()
            assert not get_user_model().objects.filter(email="sita@example.com").exists()

    def test_a_college_that_was_switched_off_cannot_be_chosen(self, web):
        with schema_context("tenant_b"):
            College.objects.update(is_active=False)
        response = post(web, "/api/farmconnect/sign-up/", sign_up_data())
        assert response.status_code == 400 and "college" in response.json()["fields"]

    def test_optional_details_can_be_left_out(self, web):
        response = post(web, "/api/farmconnect/sign-up/", sign_up_data(whatsapp="", telegram="", college="", course="", study_ends=""))
        assert response.status_code == 201

    def test_hidden_field_and_rate_limit(self, web):
        bot = post(web, "/api/farmconnect/sign-up/", {**sign_up_data(), "website": "http://spam.example"})
        assert bot.status_code == 201
        with schema_context("tenant_b"):
            assert not StudentProfile.objects.exists()
        for n in range(5):  # 5 an hour from one connection (the robot's try is not counted)
            assert post(web, "/api/farmconnect/sign-up/", sign_up_data(email=f"s{n}@example.com")).status_code == 201
        assert post(web, "/api/farmconnect/sign-up/", sign_up_data(email="s9@example.com")).status_code == 429
        assert post(web, "/api/farmconnect/sign-up/", sign_up_data(email="s9@example.com"), ip="198.51.100.1").status_code == 201

    def test_sign_up_can_be_closed_and_needs_the_module(self, web, tenant_a, client_for):
        with schema_context("tenant_b"):
            FarmConnectSettings.objects.update_or_create(pk=1, defaults={"sign_up_open": False})
        assert web.get("/api/farmconnect/sign-up/").json()["open"] is False
        assert post(web, "/api/farmconnect/sign-up/", sign_up_data()).status_code == 400
        other = client_for(tenant_a)
        other.get("/api/auth/csrf/")
        assert other.get("/api/farmconnect/colleges/").status_code == 404
        assert post(other, "/api/farmconnect/sign-up/", sign_up_data()).status_code == 404
        assert post(other, "/api/farmconnect/verify-email/", {"token": "x"}).status_code == 404

    @pytest.mark.parametrize("bad", ["", "nonsense", "expired", "other-email", "inactive"])
    def test_bad_email_links(self, web, monkeypatch, bad):
        with schema_context("tenant_b"):
            profile = services.register(sign_up_data())
            token = {"": "", "nonsense": "abc:def"}[bad] if bad in ("", "nonsense") else services.verify_token(profile)
            if bad == "other-email":
                token = signing.dumps({"p": str(profile.pk), "e": "else@example.com"}, salt=services.VERIFY_SALT)
            if bad == "inactive":
                get_user_model().objects.filter(pk=profile.user_id).update(is_active=False)
        if bad == "expired":
            monkeypatch.setattr(services, "VERIFY_MAX_AGE", -1)
        response = post(web, "/api/farmconnect/verify-email/", {"token": token})
        assert response.status_code == 400 and ("expired" in response.json()["detail"] if bad == "expired" else "not valid" in response.json()["detail"])
        with schema_context("tenant_b"):
            assert StudentProfile.objects.get().status == S.PENDING_EMAIL

    def test_public_profile_shows_only_the_username_and_badge(self, web, checker):
        profile = new_student()
        data = web.get(f"/api/farmconnect/profiles/{profile.public_username}/").json()
        assert data == {"public_username": profile.public_username, "verified": False}
        assert web.get("/api/farmconnect/profiles/student-nobody/").status_code == 404
        assert len(web.get("/api/farmconnect/colleges/").json()) == 1


# ---------------------------------------------------------------------------
# The student's own account
# ---------------------------------------------------------------------------
def student_client(client_for, fc, email="sita@example.com"):
    return api_client(client_for, fc, email)


@pytest.mark.django_db
class TestStudent:
    def test_login_shows_the_student_menu_and_own_details(self, fc, client_for):
        new_student()
        me = student_client(client_for, fc)
        assert "farmconnect.student" in me.get("/api/rbac/me/permissions/").json()["usable"]
        data = me.get("/api/farmconnect/me/").json()
        assert data["status"] == S.PENDING_DOCUMENTS and data["email"] == "sita@example.com" and data["documents"] == []
        changed = me.patch("/api/farmconnect/me/", {"course": "Master of IT", "status": "approved", "student_code": "FC-1"}, content_type="application/json")
        assert changed.status_code == 200 and changed.json()["course"] == "Master of IT" and changed.json()["status"] == S.PENDING_DOCUMENTS
        assert me.patch("/api/farmconnect/me/", {"nz_mobile": "nope"}, content_type="application/json").status_code == 400
        # Staff pages are closed to students
        assert me.get("/api/farmconnect/students/").status_code == 403

    def test_upload_the_student_id(self, fc, client_for, private_media):
        new_student()
        me = student_client(client_for, fc)
        response = me.post("/api/farmconnect/me/documents/", {"file": SimpleUploadedFile("../../My ID <card>.png", PNG, "image/png")})
        assert response.status_code == 201
        data = response.json()
        assert data["status"] == S.UNDER_REVIEW
        [doc] = data["documents"]
        assert doc["status"] == D.UNDER_REVIEW and doc["original_name"] == "My ID _card_.png" and doc["size"] == len(PNG)
        stored = Path(private_media) / "tenant_b" / "farmconnect" / f"{doc['id']}.bin"
        assert stored.exists() and PNG not in stored.read_bytes()  # encrypted on disk
        own = me.get(f"/api/farmconnect/me/documents/{doc['id']}/file/")
        assert own.status_code == 200 and own.content == PNG and own["Content-Type"] == "image/png"
        assert "sandbox" in own["Content-Security-Policy"] and own["Cache-Control"] == "private, no-store"
        again = me.post("/api/farmconnect/me/documents/", {"file": SimpleUploadedFile("id2.png", PNG, "image/png")})
        assert again.status_code == 400 and "already being checked" in again.json()["detail"]
        taken_back = me.delete(f"/api/farmconnect/me/documents/{doc['id']}/")
        assert taken_back.status_code == 200 and taken_back.json()["status"] == S.PENDING_DOCUMENTS and not stored.exists()

    @pytest.mark.parametrize("name, data, words", [
        ("id.gif", b"GIF89a" + b"\x00" * 10, "PDF, JPG or PNG"),
        ("id", PNG, "PDF, JPG or PNG"),
        ("id.png", b"MZ\x90\x00 not a picture", "does not look like"),
        ("id.pdf", PNG, "does not look like"),
        ("id.png", b"", "empty"),
        ("id.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * (files.MAX_BYTES), "bigger than 5 MB"),
    ])
    def test_bad_files(self, fc, name, data, words):
        profile = new_student()
        with pytest.raises(Exception, match=words):
            upload(profile, data, name)
        with schema_context("tenant_b"):
            assert not StudentDocument.objects.exists()

    def test_file_names_are_cleaned(self):
        assert files.clean_name("../../etc/My ID <card>.png") == "My ID _card_.png"
        assert files.clean_name("C:\\Users\\me\\id.pdf") == "id.pdf"
        assert files.clean_name("...") == "document"

    def test_a_deleted_file_is_never_read(self, fc):
        doc = upload(new_student())
        with schema_context("tenant_b"):
            doc.file_deleted_at = timezone.now()
            with pytest.raises(FileNotFoundError):
                files.read(doc)

    def test_only_a_document_being_checked_can_be_taken_back(self, fc, checker):
        doc = upload(new_student())
        with schema_context("tenant_b"):
            services.decide(doc, True, expires_on=TODAY() + timedelta(days=30), actor=checker)
            with pytest.raises(Exception, match="still being checked"):
                services.delete_document(StudentDocument.objects.get(pk=doc.pk))

    def test_pdf_and_jpg_are_fine(self, fc):
        assert upload(new_student("a@example.com"), PDF, "id.PDF").content_type == "application/pdf"
        assert upload(new_student("b@example.com"), JPG, "id.jpeg").content_type == "image/jpeg"

    def test_no_upload_before_the_email_check(self, fc):
        profile = new_student(verify=False)
        with pytest.raises(Exception, match="Check your email first"):
            upload(profile)

    def test_resend_the_email(self, fc, client_for, emails):
        new_student(verify=False)
        me = student_client(client_for, fc)
        for _ in range(3):
            assert me.post("/api/farmconnect/me/resend-verification/").status_code == 200
        assert me.post("/api/farmconnect/me/resend-verification/").status_code == 429
        assert emails.count(("tenant_b", "verify")) == 4  # sign-up + 3
        with schema_context("tenant_b"):
            profile = StudentProfile.objects.get()
            services.verify_email(services.verify_token(profile))
            profile.refresh_from_db()
            assert services.resend_verification(profile) is False

    def test_nobody_reaches_another_students_file(self, fc, client_for):
        doc = upload(new_student())
        new_student("ram@example.com")
        other = student_client(client_for, fc, "ram@example.com")
        assert other.get(f"/api/farmconnect/me/documents/{doc.pk}/file/").status_code == 404
        assert other.delete(f"/api/farmconnect/me/documents/{doc.pk}/").status_code == 404
        assert other.get(f"/api/farmconnect/documents/{doc.pk}/file/").status_code == 403

    def test_a_login_without_a_student_account(self, fc, client_for):
        make_user("tenant_b", "plain@b.test")
        plain = api_client(client_for, fc, "plain@b.test")
        assert plain.get("/api/farmconnect/me/").status_code == 403
        assert "farmconnect.student" not in plain.get("/api/rbac/me/permissions/").json()["usable"]

    def test_close_my_account(self, fc, client_for, private_media):
        profile = new_student()
        doc = upload(profile)
        me = student_client(client_for, fc)
        assert me.post("/api/farmconnect/me/close/", {"confirm": "yes"}, content_type="application/json").status_code == 400
        assert me.post("/api/farmconnect/me/close/", {"confirm": "CLOSE"}, content_type="application/json").status_code == 200
        with schema_context("tenant_b"):
            profile.refresh_from_db()
            user = profile.user
            assert profile.status == S.CLOSED and profile.nz_mobile == "" and profile.first_name == "Closed" and profile.closed_at
            assert not user.is_active and user.email.endswith("@closed.invalid") and not user.has_usable_password()
            doc.refresh_from_db()
            assert doc.file_deleted_at and doc.original_name == "" and not Path(files.path_for(doc)).exists()
            assert AuditEvent.objects.get(action="farmconnect.account_closed").metadata == {"by_student": True}
            assert services.close_account(profile) == profile  # twice is fine
        assert me.get("/api/farmconnect/me/").status_code in (401, 403)


# ---------------------------------------------------------------------------
# Checking documents
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestVerification:
    def test_the_queue_and_a_decision(self, fc, client_for, checker, emails):
        profile = new_student()
        doc = upload(profile)
        officer = api_client(client_for, fc, "checker@b.test")
        queue = officer.get("/api/farmconnect/students/?status=under_review").json()
        assert queue["count"] == 1 and queue["results"][0]["waiting"] == 1 and queue["counts"]["under_review"] == 1
        detail = officer.get(f"/api/farmconnect/students/{profile.pk}/").json()
        assert detail["documents"][0]["id"] == str(doc.pk) and detail["declared_nepali_student"] is True
        look = officer.get(f"/api/farmconnect/documents/{doc.pk}/file/")
        assert look.status_code == 200 and look.content == PNG
        with schema_context("tenant_b"):
            assert AuditEvent.objects.filter(action="farmconnect.document_view", metadata__by_owner=False).count() == 1
        expiry = (TODAY() + timedelta(days=300)).isoformat()
        ok = officer.post(f"/api/farmconnect/documents/{doc.pk}/decision/", {"approve": True, "expires_on": expiry}, content_type="application/json")
        assert ok.status_code == 200 and ok.json()["status"] == S.APPROVED and ok.json()["verified_by_email"] == "checker@b.test"
        assert ok.json()["documents"][0]["expires_on"] == expiry
        assert ("tenant_b", "approved") in emails
        assert client_for(fc).get(f"/api/farmconnect/profiles/{profile.public_username}/").json()["verified"] is True
        twice = officer.post(f"/api/farmconnect/documents/{doc.pk}/decision/", {"approve": False, "reason": "x"}, content_type="application/json")
        assert twice.status_code == 400 and "already decided" in twice.json()["detail"]

    def test_reject_needs_a_reason_and_the_student_can_upload_again(self, fc, checker, emails):
        profile = new_student()
        doc = upload(profile)
        with schema_context("tenant_b"):
            with pytest.raises(Exception, match="Reason: required"):
                services.decide(doc, False, actor=checker)
            services.decide(doc, False, reason="The photo is blurry", actor=checker)
            profile.refresh_from_db()
            doc.refresh_from_db()
            assert profile.status == S.PENDING_DOCUMENTS and doc.status == D.REJECTED and doc.reason == "The photo is blurry"
            assert "The photo is blurry" in services.email_body(profile, "rejected", "https://x")
        assert ("tenant_b", "rejected") in emails
        upload(profile)
        with schema_context("tenant_b"):
            profile.refresh_from_db()
            assert profile.status == S.UNDER_REVIEW

    @pytest.mark.parametrize("expires_on, words", [
        (None, "Give the date"), ("soon", "Give the date"), ("today", "already expired"), ("yesterday", "already expired")])
    def test_approving_needs_a_future_expiry_date(self, fc, checker, expires_on, words):
        doc = upload(new_student())
        value = {"today": TODAY().isoformat(), "yesterday": (TODAY() - timedelta(days=1)).isoformat()}.get(expires_on, expires_on)
        with schema_context("tenant_b"):
            with pytest.raises(Exception, match=words):
                services.decide(doc, True, expires_on=value, actor=checker)
            services.decide(doc, True, expires_on=TODAY() + timedelta(days=1), actor=checker)

    def test_nobody_checks_their_own_document(self, fc):
        profile = new_student()
        doc = upload(profile)
        with schema_context("tenant_b"):
            with pytest.raises(Exception, match="your own document"):
                services.decide(doc, True, expires_on=TODAY() + timedelta(days=9), actor=profile.user)
            with pytest.raises(Exception, match="your own account"):
                services.set_account(profile, "suspend", reason="x", actor=profile.user)

    def test_a_new_id_replaces_the_old_one(self, fc, checker):
        profile = new_student()
        first = upload(profile)
        with schema_context("tenant_b"):
            services.decide(first, True, expires_on=TODAY() + timedelta(days=10), actor=checker)
        second = upload(profile)
        with schema_context("tenant_b"):
            profile.refresh_from_db()
            assert profile.status == S.APPROVED  # still verified while the new one is checked
            services.decide(second, True, expires_on=TODAY() + timedelta(days=400), actor=checker)
            first.refresh_from_db()
            assert first.status == D.REPLACED

    def test_permissions(self, fc, client_for):
        doc = upload(new_student())
        viewer = make_user("tenant_b", "viewer@b.test")
        role = make_role("tenant_b", "fc_viewer", ["farmconnect.view"])
        with schema_context("tenant_b"):
            from apps.rbac.models import UserRole

            UserRole.objects.create(user=viewer, role=role)
        client = api_client(client_for, fc, "viewer@b.test")
        assert client.get("/api/farmconnect/students/").status_code == 200
        assert client.get(f"/api/farmconnect/documents/{doc.pk}/file/").status_code == 403
        assert client.post(f"/api/farmconnect/documents/{doc.pk}/decision/", {"approve": True}, content_type="application/json").status_code == 403
        assert client.post(f"/api/farmconnect/students/{doc.student_id}/account/", {"action": "suspend", "reason": "x"},
                           content_type="application/json").status_code == 403
        with schema_context("tenant_b"):
            assert AuditEvent.objects.filter(action="farmconnect.student_view").exists() is False
        client.get(f"/api/farmconnect/students/{doc.student_id}/")
        with schema_context("tenant_b"):
            assert AuditEvent.objects.filter(action="farmconnect.student_view").count() == 1

    def test_the_verification_officer_role(self, fc, checker, client_for):
        doc = upload(new_student())
        officer = api_client(client_for, fc, "checker@b.test")
        assert officer.post(f"/api/farmconnect/students/{doc.student_id}/account/", {"action": "suspend", "reason": "x"},
                            content_type="application/json").status_code == 403  # suspending needs FarmConnect – Edit
        future = (TODAY() + timedelta(days=30)).isoformat()
        wrong = officer.post(f"/api/farmconnect/documents/{doc.pk}/decision/", {"approve": "yes", "expires_on": future}, content_type="application/json")
        assert wrong.status_code == 400 and "true or false" in wrong.json()["detail"]

    def test_other_businesses_cannot_see_students(self, fc, tenant_a, client_for):
        doc = upload(new_student())
        make_user("tenant_a", "boss@a.test", staff=True, superuser=True)
        boss_a = api_client(client_for, tenant_a, "boss@a.test")
        assert boss_a.get("/api/farmconnect/students/").status_code == 403
        assert boss_a.get(f"/api/farmconnect/documents/{doc.pk}/file/").status_code == 403

    def test_queue_filters(self, fc, checker, client_for):
        new_student("a@example.com")
        upload(new_student("b@example.com"))
        officer = api_client(client_for, fc, "checker@b.test")
        assert officer.get("/api/farmconnect/students/").json()["count"] == 2
        assert officer.get("/api/farmconnect/students/?status=nonsense").status_code == 400
        with schema_context("tenant_b"):
            code = StudentProfile.objects.get(user__email="b@example.com").student_code
        assert officer.get(f"/api/farmconnect/students/?q={code}").json()["count"] == 1
        assert officer.get("/api/farmconnect/students/?q=a@example.com").json()["count"] == 1


# ---------------------------------------------------------------------------
# Account statuses and expiry
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestStatuses:
    def test_suspend_reject_and_reinstate(self, fc, checker, emails):
        profile = new_student()
        doc = upload(profile)
        with schema_context("tenant_b"):
            services.decide(doc, True, expires_on=TODAY() + timedelta(days=30), actor=checker)
            with pytest.raises(Exception, match="Reason: required"):
                services.set_account(profile, "suspend", actor=checker)
            with pytest.raises(Exception, match="Unknown action"):
                services.set_account(profile, "delete", actor=checker)
            with pytest.raises(Exception, match="Only a Not eligible or Suspended"):
                services.set_account(profile, "reinstate", actor=checker)
            services.set_account(profile, "suspend", reason="Fake reviews", actor=checker)
            profile.refresh_from_db()
            assert (profile.status, profile.status_reason) == (S.SUSPENDED, "Fake reviews")
            with pytest.raises(Exception, match="cannot upload"):
                services.upload_document(profile, SimpleUploadedFile("id.png", PNG, "image/png"))
            services.set_account(profile, "reinstate", actor=checker)
            profile.refresh_from_db()
            assert (profile.status, profile.status_reason) == (S.APPROVED, "")  # back to what the documents say
            services.set_account(profile, "reject", reason="Not a student in NZ", actor=checker)
            assert AuditEvent.objects.filter(action="farmconnect.account_status").order_by("id").last().changes["status"][1] == S.REJECTED
        assert ("tenant_b", "suspend") in emails and ("tenant_b", "reject") in emails

    def test_reinstating_an_account_whose_email_was_never_checked(self, fc, checker):
        profile = new_student(verify=False)
        with schema_context("tenant_b"):
            services.set_account(profile, "suspend", reason="x", actor=checker)
            services.set_account(profile, "reinstate", actor=checker)
            profile.refresh_from_db()
            assert profile.status == S.PENDING_EMAIL

    def test_a_closed_account_cannot_be_changed(self, fc, checker):
        profile = new_student()
        with schema_context("tenant_b"):
            services.close_account(profile)
            with pytest.raises(Exception, match="closed"):
                services.set_account(profile, "suspend", reason="x", actor=checker)

    def test_expiry_and_reminders(self, fc, checker, emails):
        profile = new_student()
        doc = upload(profile)
        with schema_context("tenant_b"):
            services.decide(doc, True, expires_on=TODAY() + timedelta(days=40), actor=checker)
            assert services.check_expiry() == {"expired": 0, "reminded": 0}
            assert services.check_expiry(TODAY() + timedelta(days=10)) == {"expired": 0, "reminded": 1}
            assert services.check_expiry(TODAY() + timedelta(days=11)) == {"expired": 0, "reminded": 0}  # once only
            assert services.check_expiry(TODAY() + timedelta(days=40)) == {"expired": 1, "reminded": 0}
            profile.refresh_from_db()
            doc.refresh_from_db()
            assert profile.status == S.EXPIRED and doc.status == D.EXPIRED
        assert ("tenant_b", "expiring") in emails and ("tenant_b", "expired") in emails
        upload(profile)
        with schema_context("tenant_b"):
            profile.refresh_from_db()
            assert profile.status == S.UNDER_REVIEW

    def test_the_daily_job_runs_only_where_the_module_is_on(self, fc, monkeypatch):
        ran = []
        monkeypatch.setattr(services, "check_expiry", lambda: ran.append(1) or {"expired": 0})
        results = tasks.check_expiry_task.run()
        assert results["tenant_a"] == "not run" and ran == [1]
        assert results["tenant_b"]["student_ids"] == {"expired": 0}  # task F.4: the driver checks run in the same job
        assert set(results["tenant_b"]["drivers"]) == {"drivers_expired", "drivers_reminded", "vehicles_expired", "vehicles_reminded"}


# ---------------------------------------------------------------------------
# Emails
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestEmails:
    def test_the_check_email_has_a_working_link(self, fc):
        profile = new_student(verify=False)
        mail.outbox.clear()
        with schema_context("tenant_b"):
            assert services.send_email(profile, "verify") is True
        [email] = mail.outbox
        assert email.to == ["sita@example.com"] and "/app/verify-email?token=" in email.body and "Kia ora Sita" in email.body
        token = email.body.split("token=")[1].split()[0]
        with schema_context("tenant_b"):
            assert services.verify_email(token).status == S.PENDING_DOCUMENTS

    def test_no_email_to_a_closed_account_and_a_broken_server_is_logged(self, fc, monkeypatch):
        profile = new_student()
        import django.core.mail

        monkeypatch.setattr(django.core.mail, "send_mail", lambda *a, **k: (_ for _ in ()).throw(OSError("down")))
        with schema_context("tenant_b"):
            assert services.send_email(profile, "approved") is False
            assert AuditEvent.objects.filter(action="farmconnect.email_failed").exists()
            services.close_account(profile)
            profile.refresh_from_db()
            assert services.send_email(profile, "approved") is False

    def test_a_closed_account_gets_no_email(self, fc):
        profile = new_student()
        with schema_context("tenant_b"):
            services.close_account(profile)
            profile.refresh_from_db()
            mail.outbox.clear()
            assert services.send_email(profile, "approved") is False
        assert mail.outbox == []

    def test_the_job_finds_the_student(self, fc, monkeypatch):
        profile = new_student()
        sent = []
        monkeypatch.setattr(services, "send_email", lambda p, kind: sent.append((p.pk, kind)))
        tasks.student_email_task.run("tenant_b", str(profile.pk), "approved")
        tasks.student_email_task.run("tenant_b", "00000000-0000-0000-0000-000000000000", "approved")
        assert sent == [(profile.pk, "approved")]


@pytest.mark.django_db
def test_a_file_copied_to_another_document_cannot_be_opened(fc):
    """Even with its keys copied too: the encryption is tied to the document id."""
    first, second = upload(new_student("a@example.com")), upload(new_student("b@example.com"))
    with schema_context("tenant_b"):
        Path(files.path_for(second)).write_bytes(Path(files.path_for(first)).read_bytes())
        for key in ("key_id", "wrapped_key", "key_nonce", "nonce"):
            setattr(second, key, getattr(first, key))
        with pytest.raises(Exception, match="could not be opened"):
            files.read(second)
        assert files.read(first) == PNG


@pytest.mark.django_db
def test_a_students_login_cannot_be_deleted_only_closed(fc):
    from django.db.models import ProtectedError

    profile = new_student()
    with schema_context("tenant_b"):
        with pytest.raises(ProtectedError):
            get_user_model().objects.get(pk=profile.user_id).delete()
