"""
FarmConnect task F.3 (D-194 to D-198): regions and routes, farms, job listings,
job search and applications.

- Jobs are never public; students with a checked email see open jobs of published farms.
- Each job has "Verified students only" (on by default); otherwise any student whose
  email is checked and whose account is waiting for or being checked may apply.
- One active application per student and job, 20 a day; staff move applications
  through fixed steps, a "not successful" answer needs a reason.
- Farm contact details are never sent to students.

tenant_b gets the farmconnect module (fixtures from test_farmconnect_accounts.py).
"""
from datetime import timedelta

import pytest
from django.utils import timezone
from django_tenants.utils import schema_context

from apps.audit.models import AuditEvent
from apps.farmconnect import jobs as jb
from apps.farmconnect import services, tasks
from apps.farmconnect.models import ApplicationEvent, Farm, Job, JobApplication, Region, Route, StudentProfile, WorkHoursRecord
from apps.licensing import services as licensing
from tests.conftest import PASSWORD, make_user
from tests.test_farmconnect_accounts import checker, emails, fc, new_student, private_media, upload  # noqa: F401 (fixtures)
from tests.test_rbac import api_client, make_role

S = StudentProfile.Status
A = JobApplication.Status
J = {"content_type": "application/json"}
TODAY = timezone.localdate


def day(offset: int) -> str:
    return (TODAY() + timedelta(days=offset)).isoformat()


@pytest.fixture(autouse=True)
def job_emails(monkeypatch):
    sent = []
    monkeypatch.setattr(tasks.application_email_task, "delay", lambda schema, pk, kind: sent.append((schema, pk, kind)))
    return sent


@pytest.fixture
def region(fc):
    with schema_context("tenant_b"):
        return Region.objects.create(name="Te Puke", sort_order=1)


@pytest.fixture
def boss(fc):
    user = make_user("tenant_b", "coordinator@b.test")
    role = make_role("tenant_b", "fc_coordinator", ["farmconnect.view", "farmconnect.edit"])
    with schema_context("tenant_b"):
        from apps.rbac.models import UserRole

        UserRole.objects.create(user=user, role=role)
    return user


@pytest.fixture
def staff(boss, fc, client_for):
    return api_client(client_for, fc, "coordinator@b.test")


@pytest.fixture
def viewer(fc, client_for):
    user = make_user("tenant_b", "viewer@b.test")
    role = make_role("tenant_b", "fc_viewer", ["farmconnect.view"])
    with schema_context("tenant_b"):
        from apps.rbac.models import UserRole

        UserRole.objects.create(user=user, role=role)
    return api_client(client_for, fc, "viewer@b.test")


def make_farm(region, *, status="published", **more) -> Farm:
    with schema_context("tenant_b"):
        data = {"name": "Kaimai Kiwifruit", "category": "kiwifruit", "region": region.pk, "status": status,
                "contact_person": "Ram", "contact_phone": "07 000 0000", "contact_email": "boss@farm.example.com",
                "about": "Kiwifruit orchard", **more}
        return jb.create_farm(data)


def make_job(farm, *, publish=True, **more) -> Job:
    with schema_context("tenant_b"):
        data = {"farm": str(farm.pk), "title": "Kiwifruit thinning", "description": "Thin the fruit.", "work_type": "thinning",
                "start_date": day(5), "end_date": day(40), "workers_required": 2, "pay_text": "NZ$23.50 an hour", **more}
        job = jb.create_job(data)
        return jb.publish_job(job) if publish else job


def student_in(status: str, email: str) -> StudentProfile:
    """A student whose account is in `status` (pending_documents, under_review, approved, ...)."""
    if status == S.PENDING_EMAIL:
        return new_student(email, verify=False)
    profile = new_student(email)
    if status == S.PENDING_DOCUMENTS:
        return profile
    doc = upload(profile)
    if status == S.UNDER_REVIEW:
        with schema_context("tenant_b"):
            return StudentProfile.objects.get(pk=profile.pk)
    reviewer = make_user("tenant_b", f"rev-{email}")
    with schema_context("tenant_b"):
        services.decide(doc, True, expires_on=TODAY() + timedelta(days=200), actor=reviewer)
        if status in (S.REJECTED, S.SUSPENDED):
            services.set_account(StudentProfile.objects.get(pk=profile.pk), "reject" if status == S.REJECTED else "suspend", reason="Test")
        if status == S.EXPIRED:
            StudentProfile.objects.filter(pk=profile.pk).update(status=S.EXPIRED)
        return StudentProfile.objects.get(pk=profile.pk)


@pytest.fixture
def verified(fc, client_for):
    profile = student_in(S.APPROVED, "sita@example.com")
    return profile, api_client(client_for, fc, "sita@example.com")


@pytest.fixture
def unverified(fc, client_for):
    profile = student_in(S.UNDER_REVIEW, "hari@example.com")
    return profile, api_client(client_for, fc, "hari@example.com")


@pytest.fixture
def setup(region):
    farm = make_farm(region)
    return farm, make_job(farm)


def apply(client, job, note="I can start Monday."):
    return client.post(f"/api/farmconnect/jobs/{job.pk}/apply/", {"cover_note": note}, **J)


def move(client, application_id, status, reason=None):
    data = {"status": status} if reason is None else {"status": status, "reason": reason}
    return client.post(f"/api/farmconnect/staff/applications/{application_id}/status/", data, **J)


# ---------------------------------------------------------------------------
# Regions and routes
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestRegionsAndRoutes:
    def test_trip_only_regions_are_not_offered_to_students(self, region, verified):
        with schema_context("tenant_b"):
            Region.objects.create(name="Auckland", sort_order=9, work_region=False)
        assert verified[1].get("/api/farmconnect/regions/").json() == [{"id": region.pk, "name": "Te Puke"}]
        # rides may start anywhere, so ?all=1 also lists active non-work regions (task F.5)
        names = [r["name"] for r in verified[1].get("/api/farmconnect/regions/?all=1").json()]
        assert sorted(names) == ["Auckland", "Te Puke"]
        assert [r["name"] for r in verified[1].get("/api/farmconnect/regions/?all=0").json()] == ["Te Puke"]

    def test_a_route_needs_two_different_places_once(self, region):
        from django.db import IntegrityError, transaction

        with schema_context("tenant_b"):
            auckland = Region.objects.create(name="Auckland", work_region=False)
            Route.objects.create(origin=auckland, destination=region)
            assert str(Route.objects.get()) == "Auckland to Te Puke"
            with pytest.raises(IntegrityError), transaction.atomic():
                Route.objects.create(origin=auckland, destination=region)
            with pytest.raises(IntegrityError), transaction.atomic():
                Route.objects.create(origin=region, destination=region)

    def test_a_farm_needs_an_active_work_region(self, region, staff):
        with schema_context("tenant_b"):
            auckland = Region.objects.create(name="Auckland", work_region=False)
            off = Region.objects.create(name="Old", active=False)
        for bad in (auckland.pk, off.pk, "x", None):
            response = staff.post("/api/farmconnect/staff/farms/", {"name": "F", "category": "kiwifruit", "region": bad}, **J)
            assert response.status_code == 400 and "region" in response.json()["fields"]


# ---------------------------------------------------------------------------
# Farms (staff)
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestFarms:
    def test_create_read_and_change_a_farm(self, region, staff):
        made = staff.post("/api/farmconnect/staff/farms/", {"name": " Bay Avocado ", "category": "avocado", "region": region.pk,
                                                             "nzbn": "9429000000000", "website": "https://bay.example.com",
                                                             "contact_phone": "+64 7 000 0000", "contact_email": "A@Bay.example.com"}, **J)
        assert made.status_code == 201
        farm = made.json()
        assert farm["name"] == "Bay Avocado" and farm["status"] == "draft" and farm["region_name"] == "Te Puke"
        assert farm["contact_email"] == "a@bay.example.com" and farm["job_count"] == 0 and farm["open_job_count"] == 0
        changed = staff.patch(f"/api/farmconnect/staff/farms/{farm['id']}/", {"status": "published", "about": "Avocados"}, **J)
        assert changed.status_code == 200 and changed.json()["status"] == "published" and changed.json()["about"] == "Avocados"
        assert staff.get(f"/api/farmconnect/staff/farms/{farm['id']}/").json()["category_label"] == "Avocado"
        with schema_context("tenant_b"):
            assert AuditEvent.objects.filter(action="farmconnect.farm_create").count() == 1
            assert AuditEvent.objects.get(action="farmconnect.farm_update").metadata == {"fields": ["about", "status"]}
        assert staff.patch(f"/api/farmconnect/staff/farms/{farm['id']}/", {"about": "Avocados"}, **J).status_code == 200
        with schema_context("tenant_b"):
            assert AuditEvent.objects.filter(action="farmconnect.farm_update").count() == 1  # nothing changed

    @pytest.mark.parametrize("data, field", [
        ({"name": ""}, "name"), ({"name": "x" * 121}, "name"), ({"category": "pigs"}, "category"), ({"nzbn": "12345"}, "nzbn"),
        ({"nzbn": "94290000000ab"}, "nzbn"), ({"website": "ftp://x.example.com"}, "website"), ({"website": "not a site"}, "website"),
        ({"contact_phone": "call me"}, "contact_phone"), ({"contact_email": "nope"}, "contact_email"), ({"status": "gone"}, "status"),
        ({"about": "x" * 1001}, "about"), ({"transport_notes": "x" * 501}, "transport_notes"),
    ])
    def test_bad_farms(self, region, staff, data, field):
        response = staff.post("/api/farmconnect/staff/farms/", {"name": "F", "category": "kiwifruit", "region": region.pk, **data}, **J)
        assert response.status_code == 400 and field in response.json()["fields"]

    def test_list_filters(self, region, staff):
        make_farm(region, name="Alpha Orchard")
        make_farm(region, name="Beta Berries", status="draft")
        assert [f["name"] for f in staff.get("/api/farmconnect/staff/farms/?status=draft").json()] == ["Beta Berries"]
        assert [f["name"] for f in staff.get("/api/farmconnect/staff/farms/?q=alpha").json()] == ["Alpha Orchard"]

    def test_view_only_staff_cannot_change(self, region, viewer):
        farm = make_farm(region)
        assert viewer.get("/api/farmconnect/staff/farms/").status_code == 200
        assert viewer.post("/api/farmconnect/staff/farms/", {"name": "F", "category": "kiwifruit", "region": region.pk}, **J).status_code == 403
        assert viewer.patch(f"/api/farmconnect/staff/farms/{farm.pk}/", {"about": "x"}, **J).status_code == 403


# ---------------------------------------------------------------------------
# Jobs (staff)
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestStaffJobs:
    def test_create_publish_change_and_close(self, region, staff):
        farm = make_farm(region)
        made = staff.post("/api/farmconnect/staff/jobs/", {"farm": str(farm.pk), "title": "Picking", "description": "Pick", "work_type": "picking",
                                                            "start_date": day(3), "end_date": day(30)}, **J)
        assert made.status_code == 201
        job = made.json()
        assert job["status"] == "draft" and job["verified_only"] is True and job["workers_required"] == 1 and job["version"] == 1
        assert job["is_open"] is False and job["ended"] is False
        path = f"/api/farmconnect/staff/jobs/{job['id']}/"
        assert staff.patch(path, {"title": "Picking 2"}, **J).json()["version"] == 1  # drafts do not count versions
        published = staff.post(path + "publish/", **J).json()
        assert published["status"] == "published" and published["is_open"] is True and published["published_at"]
        assert staff.patch(path, {"pay_text": "NZ$24 an hour"}, **J).json()["version"] == 2
        assert staff.patch(path, {"pay_text": "NZ$24 an hour"}, **J).json()["version"] == 2  # no change, no new version
        closed = staff.post(path + "close/", **J).json()
        assert closed["status"] == "closed" and closed["is_open"] is False and closed["closed_at"]
        refused = staff.patch(path, {"title": "x"}, **J)
        assert refused.status_code == 400 and "closed" in refused.json()["detail"]
        again = staff.post(path + "publish/", **J).json()
        assert again["status"] == "published" and again["closed_at"] is None
        with schema_context("tenant_b"):
            actions = list(AuditEvent.objects.filter(action__startswith="farmconnect.job_").order_by("id").values_list("action", flat=True))
        assert actions == ["farmconnect.job_create", "farmconnect.job_update", "farmconnect.job_publish", "farmconnect.job_update",
                           "farmconnect.job_close", "farmconnect.job_publish"]

    def test_publishing_needs_a_published_farm_and_future_dates(self, region, staff):
        farm = make_farm(region, status="draft")
        job = make_job(farm, publish=False)
        response = staff.post(f"/api/farmconnect/staff/jobs/{job.pk}/publish/", **J)
        assert response.status_code == 400 and "farm" in response.json()["fields"]
        with schema_context("tenant_b"):
            Farm.objects.filter(pk=farm.pk).update(status="published")
            Job.objects.filter(pk=job.pk).update(start_date=TODAY() - timedelta(days=9), end_date=TODAY() - timedelta(days=1))
        response = staff.post(f"/api/farmconnect/staff/jobs/{job.pk}/publish/", **J)
        assert response.status_code == 400 and "end_date" in response.json()["fields"]
        with schema_context("tenant_b"):
            Job.objects.filter(pk=job.pk).update(end_date=TODAY())
        assert staff.post(f"/api/farmconnect/staff/jobs/{job.pk}/publish/", **J).json()["status"] == "published"  # ends today: fine

    @pytest.mark.parametrize("data, field", [
        ({"title": ""}, "title"), ({"description": ""}, "description"), ({"work_type": "sleeping"}, "work_type"),
        ({"workers_required": 0}, "workers_required"), ({"workers_required": 501}, "workers_required"),
        ({"workers_required": "many"}, "workers_required"), ({"workers_required": True}, "workers_required"),
        ({"start_date": ""}, "start_date"), ({"end_date": "soon"}, "end_date"), ({"end_date": "2020-01-01"}, "end_date"),
        ({"application_deadline": "2099-01-01"}, "application_deadline"), ({"verified_only": "no"}, "verified_only"),
        ({"farm": "not-a-uuid"}, "farm"), ({"pay_text": "x" * 121}, "pay_text"), ({"description": "x" * 3001}, "description"),
    ])
    def test_bad_jobs(self, region, staff, data, field):
        farm = make_farm(region)
        body = {"farm": str(farm.pk), "title": "Picking", "description": "Pick", "work_type": "picking", "start_date": day(3),
                "end_date": day(30), **data}
        response = staff.post("/api/farmconnect/staff/jobs/", body, **J)
        assert response.status_code == 400 and field in response.json()["fields"]

    def test_edge_values_are_allowed(self, region, staff):
        farm = make_farm(region)
        body = {"farm": str(farm.pk), "title": "x" * 120, "description": "Pick", "work_type": "picking", "start_date": day(3),
                "end_date": day(3), "application_deadline": day(3), "workers_required": 500, "verified_only": False}
        made = staff.post("/api/farmconnect/staff/jobs/", body, **J)
        assert made.status_code == 201 and made.json()["verified_only"] is False and made.json()["workers_required"] == 500

    def test_an_archived_farm_cannot_get_jobs(self, region, staff):
        farm = make_farm(region, status="archived")
        response = staff.post("/api/farmconnect/staff/jobs/", {"farm": str(farm.pk), "title": "P", "description": "P", "work_type": "picking",
                                                                "start_date": day(3), "end_date": day(30)}, **J)
        assert response.status_code == 400 and "farm" in response.json()["fields"]

    def test_list_filters_and_counts(self, region, staff, verified):
        farm = make_farm(region)
        other = make_farm(region, name="Other")
        job = make_job(farm)
        make_job(other, publish=False, title="Draft one")
        apply(verified[1], job)
        rows = staff.get("/api/farmconnect/staff/jobs/?status=published").json()
        assert [r["title"] for r in rows] == ["Kiwifruit thinning"] and rows[0]["application_counts"] == {"applied": 1}
        assert [r["title"] for r in staff.get(f"/api/farmconnect/staff/jobs/?farm={other.pk}").json()] == ["Draft one"]
        assert [r["title"] for r in staff.get("/api/farmconnect/staff/jobs/?q=draft").json()] == ["Draft one"]
        assert staff.get("/api/farmconnect/staff/jobs/?status=nope").status_code == 400

    def test_view_only_staff_cannot_change_jobs(self, region, viewer):
        job = make_job(make_farm(region), publish=False)
        assert viewer.get(f"/api/farmconnect/staff/jobs/{job.pk}/").status_code == 200
        assert viewer.patch(f"/api/farmconnect/staff/jobs/{job.pk}/", {"title": "x"}, **J).status_code == 403
        assert viewer.post(f"/api/farmconnect/staff/jobs/{job.pk}/publish/", **J).status_code == 403
        assert viewer.post(f"/api/farmconnect/staff/jobs/{job.pk}/close/", **J).status_code == 403
        assert viewer.post("/api/farmconnect/staff/jobs/", {}, **J).status_code == 403


# ---------------------------------------------------------------------------
# Job search (students)
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestJobSearch:
    def test_only_open_jobs_of_published_farms(self, region, verified):
        farm = make_farm(region)
        hidden_farm = make_farm(region, name="Hidden", status="draft")
        open_job = make_job(farm)
        make_job(farm, publish=False, title="Draft")
        closed = make_job(farm, title="Closed")
        ended = make_job(farm, title="Ended")
        late = make_job(farm, title="Deadline passed")
        on_hidden = make_job(farm, title="On a hidden farm")
        with schema_context("tenant_b"):
            jb.close_job(closed)
            Job.objects.filter(pk=ended.pk).update(start_date=TODAY() - timedelta(days=5), end_date=TODAY() - timedelta(days=1))
            Job.objects.filter(pk=late.pk).update(application_deadline=TODAY() - timedelta(days=1))
            Job.objects.filter(pk=on_hidden.pk).update(farm=hidden_farm)
            Job.objects.create(farm=farm, title="Due today", description="d", work_type="picking", start_date=TODAY(), end_date=TODAY(),
                               application_deadline=TODAY(), status="published")
        _, me = verified
        found = me.get("/api/farmconnect/jobs/").json()
        assert found["count"] == 2 and {r["title"] for r in found["results"]} == {"Kiwifruit thinning", "Due today"}
        for job in (closed, ended, late, on_hidden):
            assert me.get(f"/api/farmconnect/jobs/{job.pk}/").status_code == 404
        detail = me.get(f"/api/farmconnect/jobs/{open_job.pk}/").json()
        assert detail["can_apply"] is True and detail["why_not"] == "" and detail["my_application"] is None and detail["version"] == 1

    def test_farm_contact_details_never_reach_students(self, setup, verified):
        _, job = setup
        _, me = verified
        text = me.get(f"/api/farmconnect/jobs/{job.pk}/").content.decode() + me.get("/api/farmconnect/jobs/").content.decode()
        for secret in ("boss@farm.example.com", "07 000 0000", "contact_person", "contact_email", "contact_phone", "nzbn", "Ram"):
            assert secret not in text
        assert "Kiwifruit orchard" in text  # the public "about" is shown

    def test_jobs_are_never_public(self, setup, fc, client_for):
        _, job = setup
        anonymous = client_for(fc)
        for path in ("/api/farmconnect/jobs/", f"/api/farmconnect/jobs/{job.pk}/"):
            assert anonymous.get(path).status_code in (401, 403)

    def test_email_must_be_checked_first(self, setup, fc, client_for):
        _, job = setup
        student_in(S.PENDING_EMAIL, "new@example.com")
        me = api_client(client_for, fc, "new@example.com")
        response = me.get("/api/farmconnect/jobs/")
        assert response.status_code == 403 and response.json()["detail"] == "Check your email first."
        assert apply(me, job).status_code == 403

    def test_staff_without_a_student_account_use_staff_routes(self, setup, staff):
        assert staff.get("/api/farmconnect/jobs/").status_code == 403
        assert staff.get("/api/farmconnect/me/applications/").status_code == 403

    def test_filters_and_search(self, region, verified):
        farm = make_farm(region)
        with schema_context("tenant_b"):
            katikati = Region.objects.create(name="Katikati", sort_order=2)
        avocado = make_farm(katikati, name="Bay Avocado", category="avocado")
        make_job(farm, title="Thinning", start_date=day(2))
        make_job(avocado, title="Picking", work_type="picking", start_date=day(20), location="Katikati block 4")
        _, me = verified

        def titles(query):
            return [r["title"] for r in me.get("/api/farmconnect/jobs/" + query).json()["results"]]

        assert titles("") == ["Thinning", "Picking"]
        assert titles(f"?region={katikati.pk}") == ["Picking"]
        assert titles("?work_type=thinning") == ["Thinning"]
        assert titles(f"?starts_after={day(10)}") == ["Picking"]
        assert titles(f"?starts_before={day(10)}") == ["Thinning"]
        assert titles(f"?starts_after={day(20)}&starts_before={day(20)}") == ["Picking"]
        assert titles("?q=bay avo") == ["Picking"]
        assert titles("?q=block 4") == ["Picking"]
        assert titles("?q=THINNING") == ["Thinning"]
        for bad in ("?region=x", "?work_type=sleeping", "?starts_after=tomorrow", "?starts_before=2026-13-01"):
            assert me.get("/api/farmconnect/jobs/" + bad).status_code == 400

    def test_pages_of_twenty(self, region, verified):
        farm = make_farm(region)
        with schema_context("tenant_b"):
            for n in range(23):
                Job.objects.create(farm=farm, title=f"Job {n:02d}", description="d", work_type="picking", start_date=TODAY(),
                                   end_date=TODAY() + timedelta(days=5), status="published")
        _, me = verified
        first = me.get("/api/farmconnect/jobs/").json()
        assert (first["count"], first["page"], first["pages"], len(first["results"])) == (23, 1, 2, 20)
        second = me.get("/api/farmconnect/jobs/?page=2").json()
        assert [r["title"] for r in second["results"]] == ["Job 20", "Job 21", "Job 22"]
        assert me.get("/api/farmconnect/jobs/?page=99").json()["page"] == 2
        assert me.get("/api/farmconnect/jobs/?page=abc").json()["page"] == 1
        assert me.get("/api/farmconnect/jobs/?page=-3").json()["page"] == 1

    def test_another_business_cannot_see_these_jobs(self, setup, tenant_a, client_for):
        _, job = setup
        licensing.set_entitlements(tenant_a, licensing.active_modules(tenant_a) - licensing.CORE_MODULES | {"farmconnect"})
        licensing.set_module_enabled(tenant_a, "farmconnect", True)
        with schema_context("tenant_a"):
            from apps.farmconnect.models import College

            College.objects.create(name="Other college")
            profile = services.register({"email": "a-student@example.com", "password": PASSWORD, "first_name": "A",
                                         "last_name": "B", "nz_mobile": "021 555 0199", "college": College.objects.get().pk,
                                         "declared_nepali_student": True, "accept_terms": True})
            services.verify_email(services.verify_token(profile))
        other = api_client(client_for, tenant_a, "a-student@example.com")
        assert other.get("/api/farmconnect/jobs/").json()["count"] == 0
        assert other.get(f"/api/farmconnect/jobs/{job.pk}/").status_code == 404
        assert apply(other, job).status_code == 404


# ---------------------------------------------------------------------------
# Applying (students)
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestApplying:
    def test_apply_and_see_it(self, setup, verified, job_emails):
        _, job = setup
        profile, me = verified
        made = apply(me, job, "  I can start Monday.  ")
        assert made.status_code == 201
        body = made.json()
        assert body["status"] == "applied" and body["job_title"] == "Kiwifruit thinning" and body["can_withdraw"] is True
        assert body["farm_name"] == "Kaimai Kiwifruit"
        with schema_context("tenant_b"):
            application = JobApplication.objects.get()
            assert application.cover_note == "I can start Monday." and application.job_version == 1 and application.student_was_verified
            assert list(application.events.values_list("from_status", "to_status")) == [("", "applied")]
            event = AuditEvent.objects.get(action="farmconnect.application_status")
            assert event.metadata == {"from": "", "to": "applied"}
        assert job_emails == [("tenant_b", body["id"], "applied")]
        assert [a["id"] for a in me.get("/api/farmconnect/me/applications/").json()] == [body["id"]]
        detail = me.get(f"/api/farmconnect/jobs/{job.pk}/").json()
        assert detail["my_application"] == {"id": body["id"], "status": "applied", "status_label": "Applied"}
        assert detail["can_apply"] is False and detail["why_not"] == "You have already applied for this job."

    def test_the_cover_note_is_never_in_the_audit_log(self, setup, verified):
        _, job = setup
        apply(verified[1], job, "my secret plan")
        with schema_context("tenant_b"):
            assert not any("my secret plan" in str(e.metadata) + str(e.changes) for e in AuditEvent.objects.all())

    def test_a_long_note_is_refused(self, setup, verified):
        _, job = setup
        response = apply(verified[1], job, "x" * 1001)
        assert response.status_code == 400 and "cover_note" in response.json()["fields"]
        assert apply(verified[1], job, "x" * 1000).status_code == 201

    @pytest.mark.parametrize("status, verified_only, code", [
        (S.PENDING_DOCUMENTS, False, 201), (S.UNDER_REVIEW, False, 201), (S.APPROVED, False, 201), (S.APPROVED, True, 201),
        (S.PENDING_DOCUMENTS, True, 400), (S.UNDER_REVIEW, True, 400),
        (S.REJECTED, False, 403), (S.SUSPENDED, False, 403), (S.EXPIRED, False, 403),
    ])
    def test_who_may_apply(self, region, fc, client_for, status, verified_only, code):
        job = make_job(make_farm(region), verified_only=verified_only)
        student_in(status, "who@example.com")
        response = apply(api_client(client_for, fc, "who@example.com"), job)
        assert response.status_code == code
        if code == 400:
            assert response.json()["detail"] == jb.VERIFIED_ONLY
        if code == 201:
            with schema_context("tenant_b"):
                assert JobApplication.objects.get().student_was_verified is (status == S.APPROVED)

    def test_why_not_for_each_kind_of_student(self, region, fc, client_for):
        job = make_job(make_farm(region))
        for status, email, reason in [(S.UNDER_REVIEW, "u@example.com", jb.VERIFIED_ONLY),
                                      (S.EXPIRED, "e@example.com", "Upload your new student ID first."),
                                      (S.SUSPENDED, "s@example.com", "Your account cannot apply for jobs now.")]:
            student_in(status, email)
            detail = api_client(client_for, fc, email).get(f"/api/farmconnect/jobs/{job.pk}/").json()
            assert (detail["can_apply"], detail["why_not"]) == (False, reason)

    def test_not_open_jobs_take_no_applications(self, region, verified):
        farm = make_farm(region)
        closed, late, draft = make_job(farm, title="C"), make_job(farm, title="L"), make_job(farm, title="D", publish=False)
        with schema_context("tenant_b"):
            jb.close_job(closed)
            Job.objects.filter(pk=late.pk).update(application_deadline=TODAY() - timedelta(days=1))
        _, me = verified
        assert apply(me, closed).status_code == 404
        assert apply(me, draft).status_code == 404
        refused = apply(me, late)
        assert refused.status_code == 400 and refused.json()["detail"] == jb.NOT_OPEN
        with schema_context("tenant_b"):
            Job.objects.filter(pk=late.pk).update(application_deadline=TODAY())
        assert apply(me, late).status_code == 201  # the deadline day still counts

    def test_one_active_application_per_job(self, setup, verified):
        _, job = setup
        _, me = verified
        first = apply(me, job).json()
        again = apply(me, job)
        assert again.status_code == 409 and again.json()["detail"] == "You have already applied for this job."
        assert me.post(f"/api/farmconnect/me/applications/{first['id']}/withdraw/", **J).json()["status"] == "withdrawn"
        assert apply(me, job).status_code == 201  # may apply again after withdrawing
        with schema_context("tenant_b"):
            assert JobApplication.objects.count() == 2

    def test_apply_again_after_not_successful(self, setup, verified, staff):
        _, job = setup
        first = apply(verified[1], job).json()
        assert move(staff, first["id"], "rejected", "No places left").status_code == 200
        assert apply(verified[1], job).status_code == 201

    def test_accepted_or_completed_still_counts_as_applied(self, setup, verified, staff):
        _, job = setup
        first = apply(verified[1], job).json()
        for status in ("under_review", "shortlisted", "accepted", "completed"):
            move(staff, first["id"], status)
            assert apply(verified[1], job).status_code == 409
            detail = verified[1].get(f"/api/farmconnect/jobs/{job.pk}/").json()
            assert (detail["can_apply"], detail["why_not"]) == (False, "You have already applied for this job."), status

    @pytest.mark.parametrize("end", ["rejected", "withdrawn"])
    def test_an_ended_application_does_not_block_the_job_page(self, setup, verified, staff, end):
        _, job = setup
        first = apply(verified[1], job).json()
        if end == "rejected":
            move(staff, first["id"], "rejected", "No places left")
        else:
            verified[1].post(f"/api/farmconnect/me/applications/{first['id']}/withdraw/", **J)
        detail = verified[1].get(f"/api/farmconnect/jobs/{job.pk}/").json()
        assert (detail["can_apply"], detail["why_not"]) == (True, "")
        assert detail["my_application"]["status"] == end

    def test_the_database_keeps_one_active_application(self, setup, verified):
        from django.db import IntegrityError, transaction

        _, job = setup
        profile, me = verified
        apply(me, job)
        with schema_context("tenant_b"), pytest.raises(IntegrityError), transaction.atomic():
            JobApplication.objects.create(job=job, student=profile, job_version=1, job_title="x")

    def test_a_race_past_the_check_still_makes_one_application(self, setup, verified, monkeypatch):
        """If two requests both pass the "already applied?" check, the database refuses the second: 409, not an error."""
        _, job = setup
        _, me = verified
        assert apply(me, job).status_code == 201
        monkeypatch.setattr(jb, "ACTIVE", [])  # the check sees nothing, as a request racing the first one would
        second = apply(me, job)
        assert second.status_code == 409 and second.json()["detail"] == "You have already applied for this job."
        with schema_context("tenant_b"):
            assert JobApplication.objects.count() == 1 and ApplicationEvent.objects.count() == 1

    def test_twenty_a_day(self, region, verified, monkeypatch):
        farm = make_farm(region)
        jobs = [make_job(farm, title=f"J{n}", verified_only=False) for n in range(3)]
        monkeypatch.setattr(jb, "MAX_PER_DAY", 2)
        _, me = verified
        assert apply(me, jobs[0]).status_code == 201 and apply(me, jobs[1]).status_code == 201
        refused = apply(me, jobs[2])
        assert refused.status_code == 429 and "2 jobs a day" in refused.json()["detail"]
        with schema_context("tenant_b"):
            JobApplication.objects.update(applied_at=timezone.now() - timedelta(days=1))
        assert apply(me, jobs[2]).status_code == 201

    def test_the_application_keeps_the_version_and_title_seen(self, setup, verified, staff):
        _, job = setup
        staff.patch(f"/api/farmconnect/staff/jobs/{job.pk}/", {"title": "Thinning (new)"}, **J)
        apply(verified[1], job)
        staff.patch(f"/api/farmconnect/staff/jobs/{job.pk}/", {"title": "Thinning (newer)"}, **J)
        with schema_context("tenant_b"):
            application = JobApplication.objects.get()
            assert (application.job_version, application.job_title) == (2, "Thinning (new)")

    def test_withdrawing(self, setup, verified, unverified, staff, job_emails):
        _, job = setup
        with schema_context("tenant_b"):
            Job.objects.filter(pk=job.pk).update(verified_only=False)
        mine = apply(verified[1], job).json()
        theirs = apply(unverified[1], job).json()
        assert verified[1].post(f"/api/farmconnect/me/applications/{theirs['id']}/withdraw/", **J).status_code == 404  # not mine
        move(staff, mine["id"], "shortlisted")
        job_emails.clear()
        done = verified[1].post(f"/api/farmconnect/me/applications/{mine['id']}/withdraw/", **J).json()
        assert done["status"] == "withdrawn" and done["can_withdraw"] is False and job_emails == []  # no email when withdrawing
        again = verified[1].post(f"/api/farmconnect/me/applications/{mine['id']}/withdraw/", **J)
        assert again.status_code == 400
        move(staff, theirs["id"], "under_review")
        move(staff, theirs["id"], "accepted")
        assert unverified[1].post(f"/api/farmconnect/me/applications/{theirs['id']}/withdraw/", **J).status_code == 400
        with schema_context("tenant_b"):
            assert JobApplication.objects.get(pk=mine["id"]).withdrawn_at is not None


# ---------------------------------------------------------------------------
# Staff handle applications
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestStaffApplications:
    def test_the_steps(self, setup, verified, staff, boss, job_emails):
        _, job = setup
        app_id = apply(verified[1], job).json()["id"]
        job_emails.clear()
        assert move(staff, app_id, "under_review").status_code == 200
        assert move(staff, app_id, "shortlisted").status_code == 200
        accepted = move(staff, app_id, "accepted", "See you Monday").json()
        assert accepted["status"] == "accepted" and accepted["reason"] == "See you Monday" and "warning" not in accepted
        assert accepted["decided_by_name"] and accepted["decided_at"]
        assert move(staff, app_id, "completed").json()["status"] == "completed"
        assert [k for _, _, k in job_emails] == ["shortlisted", "accepted"]  # under review and completed are not emailed
        detail = staff.get(f"/api/farmconnect/staff/applications/{app_id}/").json()
        assert [(e["from_status"], e["to_status"]) for e in detail["events"]] == [
            ("", "applied"), ("applied", "under_review"), ("under_review", "shortlisted"), ("shortlisted", "accepted"),
            ("accepted", "completed")]
        assert detail["events"][3]["note"] == "See you Monday" and detail["events"][1]["actor_name"]
        assert detail["student"]["public_username"] == verified[0].public_username and detail["student_was_verified"] is True
        assert detail["cover_note"] == "I can start Monday."
        with schema_context("tenant_b"):
            metas = [e.metadata for e in AuditEvent.objects.filter(action="farmconnect.application_status").order_by("id")]
        assert metas[-1] == {"from": "accepted", "to": "completed"} and len(metas) == 5

    @pytest.mark.parametrize("path, refused", [
        (["under_review"], ["applied", "completed", "withdrawn", "under_review"]),
        (["shortlisted"], ["applied", "under_review", "completed", "withdrawn"]),
        (["under_review", "accepted"], ["applied", "under_review", "shortlisted", "withdrawn", "accepted"]),
        (["under_review", "accepted", "completed"], ["accepted", "rejected", "applied"]),
        (["rejected"], ["applied", "under_review", "accepted"]),
    ])
    def test_moves_that_are_refused(self, setup, verified, staff, path, refused):
        _, job = setup
        app_id = apply(verified[1], job).json()["id"]
        for status in path:
            assert move(staff, app_id, status, "Reason text").status_code == 200
        for status in refused:
            response = move(staff, app_id, status, "Reason text")
            assert response.status_code == 400 and "status" in response.json()["fields"], status

    def test_applied_cannot_jump_to_accepted_and_unknown_is_refused(self, setup, verified, staff):
        _, job = setup
        app_id = apply(verified[1], job).json()["id"]
        assert move(staff, app_id, "accepted").status_code == 400
        assert move(staff, app_id, "hired").status_code == 400
        assert move(staff, app_id, "").status_code == 400

    def test_not_successful_needs_a_reason_the_student_sees(self, setup, verified, staff, job_emails):
        _, job = setup
        app_id = apply(verified[1], job).json()["id"]
        for bad in (None, "", "no", "x" * 301):
            response = move(staff, app_id, "rejected", bad)
            assert response.status_code == 400 and "reason" in response.json()["fields"]
        done = move(staff, app_id, "rejected", "  All places are taken  ").json()
        assert done["status"] == "rejected" and done["reason"] == "All places are taken"
        mine = verified[1].get("/api/farmconnect/me/applications/").json()[0]
        assert mine["reason"] == "All places are taken" and mine["status_label"] == "Not successful"
        assert job_emails[-1][2] == "rejected"
        with schema_context("tenant_b"):
            assert not any("All places" in str(e.metadata) for e in AuditEvent.objects.all())

    def test_a_long_reason_is_refused_for_other_moves_too(self, setup, verified, staff):
        _, job = setup
        app_id = apply(verified[1], job).json()["id"]
        assert move(staff, app_id, "shortlisted", "x" * 301).status_code == 400
        assert move(staff, app_id, "shortlisted", "x" * 300).status_code == 200

    def test_warning_when_more_accepted_than_needed(self, region, fc, client_for, staff):
        job = make_job(make_farm(region), workers_required=1, verified_only=False)
        ids = []
        for email in ("one@example.com", "two@example.com"):
            student_in(S.UNDER_REVIEW, email)
            ids.append(apply(api_client(client_for, fc, email), job).json()["id"])
        for app_id in ids:
            move(staff, app_id, "under_review")
        assert "warning" not in move(staff, ids[0], "accepted").json()
        second = move(staff, ids[1], "accepted").json()
        assert second["status"] == "accepted" and second["warning"] == "More students accepted than workers needed."
        assert staff.get(f"/api/farmconnect/staff/jobs/{job.pk}/").json()["accepted_count"] == 2

    def test_lists_and_filters(self, setup, verified, unverified, staff):
        farm, job = setup
        other = make_job(farm, title="Other", verified_only=False)
        a = apply(verified[1], job).json()["id"]
        b = apply(unverified[1], other).json()["id"]
        move(staff, a, "shortlisted")
        assert {r["id"] for r in staff.get("/api/farmconnect/staff/applications/").json()} == {a, b}
        assert [r["id"] for r in staff.get(f"/api/farmconnect/staff/applications/?job={job.pk}").json()] == [a]
        assert [r["id"] for r in staff.get("/api/farmconnect/staff/applications/?status=applied").json()] == [b]
        row = staff.get(f"/api/farmconnect/staff/applications/?job={other.pk}").json()[0]
        assert row["student_was_verified"] is False and row["student"]["status"] == "under_review"
        assert staff.get("/api/farmconnect/staff/applications/?status=nope").status_code == 400

    def test_permissions(self, setup, verified, viewer, fc, client_for):
        _, job = setup
        app_id = apply(verified[1], job).json()["id"]
        assert viewer.get(f"/api/farmconnect/staff/applications/{app_id}/").status_code == 200
        assert move(viewer, app_id, "shortlisted").status_code == 403
        _, me = verified
        for path in ("/api/farmconnect/staff/applications/", f"/api/farmconnect/staff/applications/{app_id}/",
                     "/api/farmconnect/staff/jobs/", "/api/farmconnect/staff/farms/"):
            assert me.get(path).status_code == 403
        assert move(me, app_id, "accepted").status_code == 403
        make_user("tenant_b", "plain@b.test")
        assert api_client(client_for, fc, "plain@b.test").get("/api/farmconnect/staff/jobs/").status_code == 403


# ---------------------------------------------------------------------------
# Emails, hours and closing an account
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestEmailsHoursAndClosing:
    def test_email_text(self, setup, verified, staff, mailoutbox):
        _, job = setup
        app_id = apply(verified[1], job).json()["id"]
        move(staff, app_id, "rejected", "All places are taken")
        with schema_context("tenant_b"):
            application = JobApplication.objects.select_related("student__user", "job__farm").get()
            assert jb.send_email(application, "applied") is True
            assert jb.send_email(application, "rejected") is True
            assert AuditEvent.objects.filter(action="farmconnect.email_sent").count() >= 2
        first, second = mailoutbox[-2], mailoutbox[-1]
        assert first.subject == "We got your application" and first.to == ["sita@example.com"]
        assert "Kiwifruit thinning (Kaimai Kiwifruit)" in first.body and "does not promise" in first.body
        assert second.subject == "Your application was not successful" and "Reason: All places are taken" in second.body

    def test_no_email_to_a_closed_account(self, setup, verified, mailoutbox):
        _, job = setup
        apply(verified[1], job)
        with schema_context("tenant_b"):
            services.close_account(StudentProfile.objects.get(pk=verified[0].pk))
            application = JobApplication.objects.select_related("student__user", "job__farm").get()
            assert jb.send_email(application, "accepted") is False

    def test_the_task_sends_for_the_right_business(self, setup, verified, mailoutbox):
        _, job = setup
        app_id = apply(verified[1], job).json()["id"]
        tasks.application_email_task.run("tenant_b", app_id, "shortlisted")
        assert mailoutbox[-1].subject == "You are shortlisted"
        tasks.application_email_task.run("tenant_b", "00000000-0000-0000-0000-000000000000", "shortlisted")  # gone: nothing happens

    def test_no_emails_for_test_data(self, setup, verified, job_emails):
        _, job = setup
        with schema_context("tenant_b"), services.no_emails():
            jb.apply(StudentProfile.objects.get(pk=verified[0].pk), Job.objects.get(pk=job.pk), "")
        assert job_emails == []

    def test_closing_an_account_withdraws_open_applications(self, region, verified, staff):
        farm = make_farm(region)
        jobs = [make_job(farm, title=f"J{n}") for n in range(4)]
        profile, me = verified
        ids = [apply(me, j).json()["id"] for j in jobs]
        move(staff, ids[1], "under_review")
        move(staff, ids[1], "accepted")
        move(staff, ids[2], "rejected", "No places")
        move(staff, ids[3], "under_review")
        move(staff, ids[3], "accepted")
        move(staff, ids[3], "completed")
        with schema_context("tenant_b"):
            services.close_account(StudentProfile.objects.get(pk=profile.pk))
            statuses = {str(a.pk): a.status for a in JobApplication.objects.all()}
            assert statuses == {ids[0]: "withdrawn", ids[1]: "withdrawn", ids[2]: "rejected", ids[3]: "completed"}
            last = ApplicationEvent.objects.filter(application_id=ids[1]).last()
            assert (last.from_status, last.to_status, last.actor, last.note) == ("accepted", "withdrawn", None, "The account was closed.")

    def test_hours_can_name_a_job(self, setup, verified, staff):
        _, job = setup
        profile, me = verified
        path = f"/api/farmconnect/students/{profile.pk}/hours/"
        made = staff.post(path, {"date": day(-1), "actual_hours": "8", "job": str(job.pk)}, **J)
        assert made.status_code == 201 and made.json()["job"] == str(job.pk) and made.json()["job_title"] == "Kiwifruit thinning"
        plain = staff.post(path, {"date": day(-2), "actual_hours": "6"}, **J).json()
        assert plain["job"] is None and plain["job_title"] == ""
        assert me.get("/api/farmconnect/me/hours/").json()["records"][0]["job_title"] == "Kiwifruit thinning"
        cleared = staff.patch(f"/api/farmconnect/hours/{made.json()['id']}/", {"job": None}, **J).json()
        assert cleared["job"] is None
        set_again = staff.patch(f"/api/farmconnect/hours/{plain['id']}/", {"job": str(job.pk)}, **J).json()
        assert set_again["job"] == str(job.pk)
        kept = staff.patch(f"/api/farmconnect/hours/{plain['id']}/", {"note": "ok"}, **J).json()
        assert kept["job"] == str(job.pk)  # not sent: kept
        for bad in ("nope", "00000000-0000-0000-0000-000000000000"):
            response = staff.post(path, {"date": day(-1), "actual_hours": "8", "job": bad}, **J)
            assert response.status_code == 400 and "job" in response.json()["fields"]
        with schema_context("tenant_b"):
            assert WorkHoursRecord.objects.filter(job=job).count() == 1

    def test_accepting_adds_no_hours(self, setup, verified, staff):
        _, job = setup
        app_id = apply(verified[1], job).json()["id"]
        move(staff, app_id, "under_review")
        move(staff, app_id, "accepted")
        with schema_context("tenant_b"):
            assert WorkHoursRecord.objects.count() == 0

    def test_a_job_with_applications_cannot_be_deleted(self, setup, verified):
        from django.db.models import ProtectedError

        farm, job = setup
        apply(verified[1], job)
        with schema_context("tenant_b"):
            with pytest.raises(ProtectedError):
                Job.objects.get(pk=job.pk).delete()
            with pytest.raises(ProtectedError):
                Farm.objects.get(pk=farm.pk).delete()

