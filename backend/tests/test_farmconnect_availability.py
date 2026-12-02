"""
FarmConnect task F.2 (D-190 to D-193): work preferences, weekly availability,
date exceptions, and scheduled and actual hours kept apart (staff enter them,
the student sees them and can flag a wrong one).

tenant_b gets the farmconnect module (fixtures from test_farmconnect_accounts.py).
"""
from datetime import date, time, timedelta
from decimal import Decimal

import pytest
from django.utils import timezone
from django_tenants.utils import schema_context

from apps.audit.models import AuditEvent
from apps.farmconnect import availability as av
from apps.farmconnect import services
from apps.farmconnect.models import Availability, AvailabilityException, Region, StudentProfile, WorkHoursRecord
from tests.conftest import make_user
from tests.test_farmconnect_accounts import checker, emails, fc, new_student, private_media, upload  # noqa: F401 (fixtures)
from tests.test_rbac import api_client, make_role

S = StudentProfile.Status
TODAY = timezone.localdate
J = {"content_type": "application/json"}


def verified(email="sita@example.com") -> StudentProfile:
    doc = upload(new_student(email))
    boss = make_user("tenant_b", f"ok-{email}")
    with schema_context("tenant_b"):
        services.decide(doc, True, expires_on=TODAY() + timedelta(days=200), actor=boss)
        return StudentProfile.objects.get(pk=doc.student_id)


@pytest.fixture
def regions(fc):
    with schema_context("tenant_b"):
        return [Region.objects.create(name="Tauranga", sort_order=1), Region.objects.create(name="Te Puke", sort_order=2),
                Region.objects.create(name="Old area", sort_order=3, active=False)]


@pytest.fixture
def student(fc, client_for):
    profile = verified()
    return profile, api_client(client_for, fc, "sita@example.com")


@pytest.fixture
def staff(fc, client_for):
    user = make_user("tenant_b", "coordinator@b.test")
    role = make_role("tenant_b", "fc_coordinator", ["farmconnect.view", "farmconnect.edit"])
    with schema_context("tenant_b"):
        from apps.rbac.models import UserRole

        UserRole.objects.create(user=user, role=role)
    return user, api_client(client_for, fc, "coordinator@b.test")


def slot(client, weekday=0, start="08:00", end="12:00", **more):
    return client.post("/api/farmconnect/me/availability/", {"weekday": weekday, "start_time": start, "end_time": end, **more}, **J)


def future(days: int) -> str:
    return (TODAY() + timedelta(days=days)).isoformat()


# ---------------------------------------------------------------------------
# Preferences and regions
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestPreferences:
    def test_regions_list_only_active_in_order(self, regions, student):
        _, me = student
        assert me.get("/api/farmconnect/regions/").json() == [{"id": regions[0].pk, "name": "Tauranga"}, {"id": regions[1].pk, "name": "Te Puke"}]

    def test_regions_need_a_student_or_farmconnect_staff(self, regions, fc, client_for, staff):
        make_user("tenant_b", "plain@b.test")
        assert api_client(client_for, fc, "plain@b.test").get("/api/farmconnect/regions/").status_code == 403
        assert staff[1].get("/api/farmconnect/regions/").status_code == 200
        assert client_for(fc).get("/api/farmconnect/regions/").status_code in (401, 403)

    def test_set_and_read_preferences(self, regions, student):
        profile, me = student
        assert me.get("/api/farmconnect/me/preferences/").json() == {"preferred_region": None, "preferred_region_name": "",
                                                                       "desired_weekly_hours": None, "available_from": None}
        changed = me.patch("/api/farmconnect/me/preferences/", {"preferred_region": regions[1].pk, "desired_weekly_hours": "22.5",
                                                                 "available_from": future(3)}, **J)
        assert changed.status_code == 200
        assert changed.json() == {"preferred_region": regions[1].pk, "preferred_region_name": "Te Puke", "desired_weekly_hours": "22.50",
                                  "available_from": future(3)}
        with schema_context("tenant_b"):
            event = AuditEvent.objects.get(action="farmconnect.preferences_update")
            assert event.metadata == {"fields": ["available_from", "desired_weekly_hours", "preferred_region"]}
        cleared = me.patch("/api/farmconnect/me/preferences/", {"preferred_region": None, "desired_weekly_hours": ""}, **J).json()
        assert cleared["preferred_region"] is None and cleared["desired_weekly_hours"] is None and cleared["available_from"] == future(3)
        same = me.patch("/api/farmconnect/me/preferences/", {"available_from": future(3)}, **J)
        assert same.status_code == 200
        with schema_context("tenant_b"):
            assert AuditEvent.objects.filter(action="farmconnect.preferences_update").count() == 2  # nothing changed: no new row

    @pytest.mark.parametrize("data, field", [
        ({"preferred_region": "x"}, "preferred_region"),
        ({"desired_weekly_hours": "0"}, "desired_weekly_hours"),
        ({"desired_weekly_hours": "80.25"}, "desired_weekly_hours"),
        ({"desired_weekly_hours": "-1"}, "desired_weekly_hours"),
        ({"desired_weekly_hours": "20.1"}, "desired_weekly_hours"),
        ({"desired_weekly_hours": "lots"}, "desired_weekly_hours"),
        ({"desired_weekly_hours": "NaN"}, "desired_weekly_hours"),
        ({"available_from": "next week"}, "available_from"),
    ])
    def test_bad_preferences(self, regions, student, data, field):
        _, me = student
        response = me.patch("/api/farmconnect/me/preferences/", data, **J)
        assert response.status_code == 400 and field in response.json()["fields"]

    def test_the_most_hours_and_inactive_regions(self, regions, student):
        _, me = student
        assert me.patch("/api/farmconnect/me/preferences/", {"desired_weekly_hours": "80"}, **J).status_code == 200
        inactive = me.patch("/api/farmconnect/me/preferences/", {"preferred_region": regions[2].pk}, **J)
        assert inactive.status_code == 400 and "preferred_region" in inactive.json()["fields"]


# ---------------------------------------------------------------------------
# Who may change availability
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestOnlyVerifiedStudents:
    def test_unverified_student_can_read_but_not_change(self, fc, client_for):
        upload(new_student())  # under review
        me = api_client(client_for, fc, "sita@example.com")
        assert me.get("/api/farmconnect/me/availability/").json() == {"slots": [], "exceptions": [], "weekly_hours": "0.00"}
        assert me.get("/api/farmconnect/me/preferences/").status_code == 200
        assert me.get("/api/farmconnect/me/hours/").json() == {"records": [], "weeks": []}
        refused = slot(me)
        assert refused.status_code == 403 and refused.json()["detail"] == "Your account must be verified first."
        assert me.patch("/api/farmconnect/me/preferences/", {"desired_weekly_hours": "10"}, **J).status_code == 403
        assert me.post("/api/farmconnect/me/availability-exceptions/", {"start_date": future(1), "end_date": future(2), "kind": "unavailable",
                                                                       "reason": "exam"}, **J).status_code == 403
        with schema_context("tenant_b"):
            assert not Availability.objects.exists() and not AvailabilityException.objects.exists()

    def test_suspended_student_keeps_slots_but_cannot_change_them(self, student):
        profile, me = student
        made = slot(me).json()
        with schema_context("tenant_b"):
            services.set_account(StudentProfile.objects.get(pk=profile.pk), "suspend", reason="Test")
        assert me.patch(f"/api/farmconnect/me/availability/{made['id']}/", {"end_time": "13:00"}, **J).status_code == 403
        assert me.delete(f"/api/farmconnect/me/availability/{made['id']}/").status_code == 403
        assert len(me.get("/api/farmconnect/me/availability/").json()["slots"]) == 1

    def test_staff_without_a_student_account_get_403(self, staff):
        _, client = staff
        assert client.get("/api/farmconnect/me/availability/").status_code == 403
        assert client.get("/api/farmconnect/me/hours/").status_code == 403

    def test_closing_removes_the_pattern_but_keeps_hours(self, student, staff):
        profile, me = student
        slot(me)
        me.post("/api/farmconnect/me/availability-exceptions/", {"start_date": future(1), "end_date": future(1), "kind": "unavailable",
                                                                "reason": "exam"}, **J)
        me.patch("/api/farmconnect/me/preferences/", {"desired_weekly_hours": "10"}, **J)
        staff[1].post(f"/api/farmconnect/students/{profile.pk}/hours/", {"date": TODAY().isoformat(), "actual_hours": "4"}, **J)
        with schema_context("tenant_b"):
            services.close_account(StudentProfile.objects.get(pk=profile.pk))
            closed = StudentProfile.objects.get(pk=profile.pk)
            assert closed.desired_weekly_hours is None and closed.available_from is None and closed.preferred_region is None
            assert not Availability.objects.exists() and not AvailabilityException.objects.exists()
            assert WorkHoursRecord.objects.count() == 1
        refused = staff[1].post(f"/api/farmconnect/students/{profile.pk}/hours/", {"date": TODAY().isoformat(), "actual_hours": "4"}, **J)
        assert refused.status_code == 400


# ---------------------------------------------------------------------------
# Weekly slots
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestSlots:
    def test_add_change_delete_and_weekly_total(self, student):
        _, me = student
        first = slot(me, 0, "08:00", "12:30")
        assert first.status_code == 201
        body = first.json()
        assert {k: body[k] for k in ("weekday", "weekday_name", "start_time", "end_time", "hours")} == {
            "weekday": 0, "weekday_name": "Monday", "start_time": "08:00", "end_time": "12:30", "hours": "4.50"}
        assert slot(me, 0, "13:00", "17:15").status_code == 201  # a second time on the same day
        assert slot(me, 6, "09:00", "10:00").json()["weekday_name"] == "Sunday"
        data = me.get("/api/farmconnect/me/availability/").json()
        assert [(s["weekday"], s["start_time"]) for s in data["slots"]] == [(0, "08:00"), (0, "13:00"), (6, "09:00")]
        assert data["weekly_hours"] == "9.75"
        changed = me.patch(f"/api/farmconnect/me/availability/{body['id']}/", {"start_time": "07:00"}, **J)
        assert changed.status_code == 200 and changed.json()["hours"] == "5.50" and changed.json()["end_time"] == "12:30"
        assert me.delete(f"/api/farmconnect/me/availability/{body['id']}/").status_code == 204
        assert me.get("/api/farmconnect/me/availability/").json()["weekly_hours"] == "5.25"

    @pytest.mark.parametrize("data, field", [
        ({"weekday": 7}, "weekday"), ({"weekday": -1}, "weekday"), ({"weekday": "monday"}, "weekday"), ({"weekday": True}, "weekday"),
        ({"weekday": None}, "weekday"),
        ({"start_time": "8am"}, "start_time"), ({"start_time": ""}, "start_time"), ({"end_time": "25:00"}, "end_time"),
        ({"end_time": "08:00"}, "end_time"), ({"end_time": "07:00"}, "end_time"),
        ({"effective_from": "soon"}, "effective_from"),
        ({"effective_from": "2027-02-01", "effective_until": "2027-01-31"}, "effective_until"),
    ])
    def test_bad_slots(self, student, data, field):
        _, me = student
        payload = {"weekday": 2, "start_time": "08:00", "end_time": "12:00", **data}
        response = me.post("/api/farmconnect/me/availability/", payload, **J)
        assert response.status_code == 400 and field in response.json()["fields"], response.json()

    def test_missing_times(self, student):
        _, me = student
        response = me.post("/api/farmconnect/me/availability/", {"weekday": 1}, **J)
        assert response.status_code == 400 and "start_time" in response.json()["fields"]
        response = me.post("/api/farmconnect/me/availability/", {"weekday": 1, "start_time": "08:00"}, **J)
        assert response.status_code == 400 and "end_time" in response.json()["fields"]

    @pytest.mark.parametrize("start, end, overlaps", [
        ("07:00", "08:00", False), ("12:00", "13:00", False),  # touching ends are fine
        ("07:00", "08:01", True), ("11:59", "13:00", True), ("09:00", "10:00", True), ("06:00", "14:00", True), ("08:00", "12:00", True),
    ])
    def test_overlapping_slots_are_refused(self, student, start, end, overlaps):
        _, me = student
        assert slot(me, 3, "08:00", "12:00").status_code == 201
        response = slot(me, 3, start, end)
        if overlaps:
            assert response.status_code == 400 and "overlaps your Thursday time 08:00 to 12:00" in response.json()["fields"]["start_time"]
        else:
            assert response.status_code == 201
        assert slot(me, 4, start, end).status_code == 201  # another day never overlaps

    def test_slots_in_different_date_ranges_may_share_times(self, student):
        _, me = student
        assert slot(me, 1, "08:00", "12:00", effective_until="2027-01-31").status_code == 201
        assert slot(me, 1, "09:00", "13:00", effective_from="2027-02-01").status_code == 201
        assert slot(me, 1, "10:00", "11:00", effective_from="2027-01-31", effective_until="2027-01-31").status_code == 400
        assert slot(me, 1, "10:00", "11:00").status_code == 400  # open ended: meets both

    def test_ranges_meet(self):
        d = date(2027, 1, 10)
        assert av._ranges_meet(None, None, None, None)
        assert av._ranges_meet(d, d, d, d)
        assert not av._ranges_meet(d, d, d + timedelta(days=1), None)
        assert not av._ranges_meet(d + timedelta(days=1), None, None, d)
        assert av._ranges_meet(None, d, d, None)

    def test_changing_a_slot_checks_overlap_but_not_with_itself(self, student):
        _, me = student
        a = slot(me, 2, "08:00", "10:00").json()
        slot(me, 2, "12:00", "14:00")
        assert me.patch(f"/api/farmconnect/me/availability/{a['id']}/", {"end_time": "11:00"}, **J).status_code == 200
        clash = me.patch(f"/api/farmconnect/me/availability/{a['id']}/", {"end_time": "12:30"}, **J)
        assert clash.status_code == 400
        moved = me.patch(f"/api/farmconnect/me/availability/{a['id']}/", {"weekday": 5}, **J)
        assert moved.status_code == 200 and moved.json()["weekday"] == 5 and moved.json()["start_time"] == "08:00"

    def test_at_most_21_slots(self, student):
        profile, me = student
        with schema_context("tenant_b"):
            for n in range(av.MAX_SLOTS):
                Availability.objects.create(student=profile, weekday=n % 7, start_time=time(n // 7 * 4), end_time=time(n // 7 * 4 + 3))
        response = slot(me, 6, "20:00", "21:00")
        assert response.status_code == 400 and "up to 21" in response.json()["detail"]

    def test_weekly_total_counts_only_slots_valid_today(self, student):
        profile, me = student
        slot(me, 0, "08:00", "10:00")
        slot(me, 1, "08:00", "10:00", effective_from=future(1))
        slot(me, 2, "08:00", "10:00", effective_until=future(-1))
        slot(me, 3, "08:00", "09:00", effective_from=future(0), effective_until=future(0))
        assert me.get("/api/farmconnect/me/availability/").json()["weekly_hours"] == "3.00"
        with schema_context("tenant_b"):
            assert av.weekly_hours(profile, TODAY() + timedelta(days=1)) == Decimal("4.00")

    def test_one_student_cannot_touch_another_students_slot(self, fc, client_for, student):
        _, me = student
        made = slot(me).json()
        verified("hari@example.com")
        other = api_client(client_for, fc, "hari@example.com")
        assert other.patch(f"/api/farmconnect/me/availability/{made['id']}/", {"end_time": "13:00"}, **J).status_code == 404
        assert other.delete(f"/api/farmconnect/me/availability/{made['id']}/").status_code == 404
        assert other.get("/api/farmconnect/me/availability/").json()["slots"] == []


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------
def exception(client, **data):
    payload = {"start_date": future(5), "end_date": future(9), "kind": "unavailable", "reason": "exam", **data}
    return client.post("/api/farmconnect/me/availability-exceptions/", payload, **J)


@pytest.mark.django_db
class TestExceptions:
    def test_add_whole_days_and_extra_time(self, student):
        _, me = student
        exam = exception(me, note="Final exams")
        assert exam.status_code == 201
        assert {k: exam.json()[k] for k in ("kind", "start_time", "end_time", "reason", "reason_label", "kind_label", "note")} == {
            "kind": "unavailable", "start_time": None, "end_time": None, "reason": "exam", "reason_label": "Exams",
            "kind_label": "Not available", "note": "Final exams"}
        extra = exception(me, kind="available", reason="holiday", start_date=future(20), end_date=future(20), start_time="07:00", end_time="15:00")
        assert extra.status_code == 201 and extra.json()["start_time"] == "07:00"
        part = exception(me, reason="timetable", start_date=future(30), end_date=future(30), start_time="13:00", end_time="17:00")
        assert part.status_code == 201 and part.json()["end_time"] == "17:00"
        listed = me.get("/api/farmconnect/me/availability/").json()["exceptions"]
        assert [e["reason"] for e in listed] == ["exam", "holiday", "timetable"]

    @pytest.mark.parametrize("data, field", [
        ({"start_date": ""}, "start_date"), ({"end_date": "x"}, "end_date"),
        ({"start_date": future(9), "end_date": future(8)}, "end_date"),
        ({"start_date": future(0), "end_date": future(120)}, "end_date"),  # 121 days: one too many
        ({"start_date": future(-5), "end_date": future(-1)}, "end_date"),
        ({"kind": "maybe"}, "kind"), ({"reason": "bored"}, "reason"),
        ({"start_time": "08:00"}, "end_time"), ({"end_time": "08:00"}, "end_time"),
        ({"start_time": "10:00", "end_time": "09:00"}, "end_time"), ({"start_time": "10:00", "end_time": "10:00"}, "end_time"),
        ({"start_time": "x", "end_time": "09:00"}, "start_time"),
        ({"kind": "available"}, "start_time"),
        ({"note": "n" * 201}, "note"),
    ])
    def test_bad_exceptions(self, student, data, field):
        _, me = student
        response = exception(me, **data)
        assert response.status_code == 400 and field in response.json()["fields"], response.json()

    def test_longest_range_and_today(self, student):
        _, me = student
        assert exception(me, start_date=future(1), end_date=future(120)).status_code == 201  # exactly 120 days
        assert exception(me, start_date=future(-3), end_date=future(0)).status_code == 201  # still running today

    def test_change_and_delete(self, student):
        _, me = student
        made = exception(me).json()
        changed = me.patch(f"/api/farmconnect/me/availability-exceptions/{made['id']}/", {"reason": "personal", "note": "Moving house"}, **J)
        assert changed.status_code == 200 and changed.json()["reason"] == "personal" and changed.json()["start_date"] == future(5)
        timed = me.patch(f"/api/farmconnect/me/availability-exceptions/{made['id']}/", {"start_time": "09:00", "end_time": "11:00"}, **J)
        assert timed.status_code == 200 and timed.json()["start_time"] == "09:00"
        whole = me.patch(f"/api/farmconnect/me/availability-exceptions/{made['id']}/", {"start_time": None, "end_time": None}, **J)
        assert whole.status_code == 200 and whole.json()["start_time"] is None
        assert me.delete(f"/api/farmconnect/me/availability-exceptions/{made['id']}/").status_code == 204
        assert me.get("/api/farmconnect/me/availability/").json()["exceptions"] == []

    def test_past_exceptions_are_kept_as_they_are(self, student):
        profile, me = student
        with schema_context("tenant_b"):
            old = AvailabilityException.objects.create(student=profile, start_date=TODAY() - timedelta(days=10),
                                                       end_date=TODAY() - timedelta(days=8), kind="unavailable", reason="exam")
        changed = me.patch(f"/api/farmconnect/me/availability-exceptions/{old.pk}/", {"note": "x"}, **J)
        assert changed.status_code == 400 and "in the past" in changed.json()["detail"]
        assert me.delete(f"/api/farmconnect/me/availability-exceptions/{old.pk}/").status_code == 400
        with schema_context("tenant_b"):
            assert AvailabilityException.objects.filter(pk=old.pk).exists()

    def test_another_student_cannot_change_mine(self, fc, client_for, student):
        _, me = student
        made = exception(me).json()
        verified("hari@example.com")
        other = api_client(client_for, fc, "hari@example.com")
        assert other.delete(f"/api/farmconnect/me/availability-exceptions/{made['id']}/").status_code == 404


# ---------------------------------------------------------------------------
# Hours
# ---------------------------------------------------------------------------
def add_hours(client, profile, **data):
    return client.post(f"/api/farmconnect/students/{profile.pk}/hours/", {"date": TODAY().isoformat(), **data}, **J)


@pytest.mark.django_db
class TestHours:
    def test_staff_add_student_sees_and_flags_staff_change_clears(self, student, staff):
        profile, me = student
        user, office = staff
        made = add_hours(office, profile, scheduled_hours="8", actual_hours="7.5", note="Kiwifruit packing")
        assert made.status_code == 201
        record = made.json()
        assert (record["scheduled_hours"], record["actual_hours"], record["flagged"], record["created_by_name"]) == ("8.00", "7.50", False,
                                                                                                                       "coordinator@b.test")
        mine = me.get("/api/farmconnect/me/hours/").json()
        assert [r["id"] for r in mine["records"]] == [record["id"]]
        assert mine["weeks"] == [{"week_start": av.week_start(TODAY()).isoformat(), "scheduled": "8.00", "actual": "7.50"}]
        flagged = me.post(f"/api/farmconnect/me/hours/{record['id']}/flag/", {"note": "I worked 8 hours"}, **J)
        assert flagged.status_code == 200 and flagged.json()["flagged"] is True and flagged.json()["flag_note"] == "I worked 8 hours"
        assert flagged.json()["flagged_at"]
        assert office.get(f"/api/farmconnect/students/{profile.pk}/hours/").json()["records"][0]["flagged"] is True
        fixed = office.patch(f"/api/farmconnect/hours/{record['id']}/", {"actual_hours": "8"}, **J)
        assert fixed.status_code == 200 and fixed.json()["flagged"] is False and fixed.json()["actual_hours"] == "8.00"
        assert fixed.json()["scheduled_hours"] == "8.00" and fixed.json()["note"] == "Kiwifruit packing"
        with schema_context("tenant_b"):
            actions = list(AuditEvent.objects.filter(action__startswith="farmconnect.hours").order_by("id").values_list("action", flat=True))
            assert actions == ["farmconnect.hours_add", "farmconnect.hours_flag", "farmconnect.hours_change"]
            change = AuditEvent.objects.get(action="farmconnect.hours_change")
            assert change.changes == {"actual": ["7.50", "8.00"]} and change.metadata == {"cleared_flag": True}
            assert AuditEvent.objects.get(action="farmconnect.hours_add").metadata == {"date": TODAY().isoformat(), "scheduled": "8.00",
                                                                                        "actual": "7.50"}
            assert "8 hours" not in str(AuditEvent.objects.get(action="farmconnect.hours_flag").metadata)
            row = WorkHoursRecord.objects.get()
            assert row.updated_by == user and row.created_by == user
        assert office.delete(f"/api/farmconnect/hours/{record['id']}/").status_code == 204
        with schema_context("tenant_b"):
            assert not WorkHoursRecord.objects.exists() and AuditEvent.objects.filter(action="farmconnect.hours_delete").count() == 1

    def test_unflagged_change_says_so(self, student, staff):
        profile, _ = student
        record = add_hours(staff[1], profile, scheduled_hours="4").json()
        staff[1].patch(f"/api/farmconnect/hours/{record['id']}/", {"note": "Rain"}, **J)
        with schema_context("tenant_b"):
            change = AuditEvent.objects.get(action="farmconnect.hours_change")
            assert change.metadata == {"cleared_flag": False} and change.changes == {}

    @pytest.mark.parametrize("data, field", [
        ({}, "scheduled_hours"), ({"scheduled_hours": "", "actual_hours": ""}, "scheduled_hours"),
        ({"scheduled_hours": "24.25"}, "scheduled_hours"), ({"actual_hours": "-1"}, "actual_hours"),
        ({"actual_hours": "7.3"}, "actual_hours"), ({"scheduled_hours": "eight"}, "scheduled_hours"),
        ({"date": "", "scheduled_hours": "8"}, "date"), ({"date": "tomorrow", "scheduled_hours": "8"}, "date"),
        ({"date": future(1), "actual_hours": "8"}, "actual_hours"),
        ({"scheduled_hours": "8", "note": "n" * 301}, "note"),
    ])
    def test_bad_hours(self, student, staff, data, field):
        profile, _ = student
        response = add_hours(staff[1], profile, **data)
        assert response.status_code == 400 and field in response.json()["fields"], response.json()

    def test_good_edges(self, student, staff):
        profile, _ = student
        assert add_hours(staff[1], profile, scheduled_hours="24", actual_hours="0").status_code == 201
        assert add_hours(staff[1], profile, date=future(7), scheduled_hours="6.25").status_code == 201  # planned ahead
        assert add_hours(staff[1], profile, actual_hours="0.75").json()["scheduled_hours"] is None

    def test_weeks_are_totalled_and_old_ones_dropped(self, student, staff):
        profile, me = student
        monday = av.week_start(TODAY())
        add_hours(staff[1], profile, date=monday.isoformat(), scheduled_hours="8", actual_hours="6")
        add_hours(staff[1], profile, date=(monday + timedelta(days=1)).isoformat(), scheduled_hours="4")
        add_hours(staff[1], profile, date=(monday - timedelta(days=1)).isoformat(), actual_hours="5")
        add_hours(staff[1], profile, date=(monday - timedelta(weeks=26)).isoformat(), actual_hours="9")  # too old to show
        add_hours(staff[1], profile, date=(monday - timedelta(weeks=25)).isoformat(), actual_hours="3")
        data = me.get("/api/farmconnect/me/hours/").json()
        assert data["weeks"] == [
            {"week_start": monday.isoformat(), "scheduled": "12.00", "actual": "6.00"},
            {"week_start": (monday - timedelta(weeks=1)).isoformat(), "scheduled": "0.00", "actual": "5.00"},
            {"week_start": (monday - timedelta(weeks=25)).isoformat(), "scheduled": "0.00", "actual": "3.00"},
        ]
        assert [r["date"] for r in data["records"]][0] == (monday + timedelta(days=1)).isoformat()
        assert len(data["records"]) == 4

    def test_week_start(self):
        assert av.week_start(date(2026, 12, 2)) == date(2026, 11, 30)
        assert av.week_start(date(2026, 11, 30)) == date(2026, 11, 30)
        assert av.week_start(date(2026, 12, 6)) == date(2026, 11, 30)

    @pytest.mark.parametrize("note", ["", "ab", "x" * 301, None])
    def test_a_flag_needs_a_short_reason(self, student, staff, note):
        profile, me = student
        record = add_hours(staff[1], profile, actual_hours="5").json()
        response = me.post(f"/api/farmconnect/me/hours/{record['id']}/flag/", {"note": note}, **J)
        assert response.status_code == 400 and "note" in response.json()["fields"]
        assert me.post(f"/api/farmconnect/me/hours/{record['id']}/flag/", {"note": "abc"}, **J).status_code == 200

    def test_students_cannot_add_or_change_hours_or_flag_others(self, fc, client_for, student, staff):
        profile, me = student
        record = add_hours(staff[1], profile, actual_hours="5").json()
        assert add_hours(me, profile, actual_hours="9").status_code == 403
        assert me.patch(f"/api/farmconnect/hours/{record['id']}/", {"actual_hours": "9"}, **J).status_code == 403
        assert me.delete(f"/api/farmconnect/hours/{record['id']}/").status_code == 403
        assert me.get(f"/api/farmconnect/students/{profile.pk}/hours/").status_code == 403
        verified("hari@example.com")
        other = api_client(client_for, fc, "hari@example.com")
        assert other.post(f"/api/farmconnect/me/hours/{record['id']}/flag/", {"note": "not mine"}, **J).status_code == 404
        assert other.get("/api/farmconnect/me/hours/").json()["records"] == []

    def test_view_only_staff_can_read_but_not_write(self, fc, client_for, student):
        profile, _ = student
        user = make_user("tenant_b", "viewer@b.test")
        role = make_role("tenant_b", "fc_view", ["farmconnect.view"])
        with schema_context("tenant_b"):
            from apps.rbac.models import UserRole

            UserRole.objects.create(user=user, role=role)
        viewer = api_client(client_for, fc, "viewer@b.test")
        assert viewer.get(f"/api/farmconnect/students/{profile.pk}/hours/").status_code == 200
        assert viewer.get(f"/api/farmconnect/students/{profile.pk}/availability/").status_code == 200
        assert add_hours(viewer, profile, actual_hours="5").status_code == 403
        with schema_context("tenant_b"):
            record = WorkHoursRecord.objects.create(student=profile, date=TODAY(), actual_hours=Decimal("3"))
        assert viewer.patch(f"/api/farmconnect/hours/{record.pk}/", {"actual_hours": "4"}, **J).status_code == 403
        assert viewer.delete(f"/api/farmconnect/hours/{record.pk}/").status_code == 403

    def test_verification_officer_cannot_enter_hours(self, student, checker, fc, client_for):
        profile, _ = student
        officer = api_client(client_for, fc, "checker@b.test")
        assert add_hours(officer, profile, actual_hours="5").status_code == 403


# ---------------------------------------------------------------------------
# Staff view and other businesses
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestStaffView:
    def test_staff_see_the_whole_picture(self, regions, student, staff):
        profile, me = student
        me.patch("/api/farmconnect/me/preferences/", {"preferred_region": regions[0].pk, "desired_weekly_hours": "20"}, **J)
        slot(me, 0, "08:00", "16:00")
        exception(me)
        data = staff[1].get(f"/api/farmconnect/students/{profile.pk}/availability/").json()
        assert data["preferences"]["preferred_region_name"] == "Tauranga" and data["preferences"]["desired_weekly_hours"] == "20.00"
        assert len(data["slots"]) == 1 and len(data["exceptions"]) == 1 and data["weekly_hours"] == "8.00"
        # staff never change a student's availability (no such route)
        assert staff[1].patch(f"/api/farmconnect/me/availability/{data['slots'][0]['id']}/", {"end_time": "17:00"}, **J).status_code == 403

    def test_unknown_student_is_404(self, staff):
        missing = "00000000-0000-0000-0000-000000000009"
        assert staff[1].get(f"/api/farmconnect/students/{missing}/availability/").status_code == 404
        assert staff[1].post(f"/api/farmconnect/students/{missing}/hours/", {"actual_hours": "1"}, **J).status_code == 404
        assert staff[1].patch(f"/api/farmconnect/hours/{missing}/", {"actual_hours": "1"}, **J).status_code == 404

    def test_other_businesses_see_nothing(self, student, staff, tenant_a, client_for):
        profile, _ = student
        record = add_hours(staff[1], profile, actual_hours="5").json()
        make_user("tenant_a", "boss@a.test", staff=True, superuser=True)
        boss_a = api_client(client_for, tenant_a, "boss@a.test")
        assert boss_a.get(f"/api/farmconnect/students/{profile.pk}/hours/").status_code in (403, 404)
        assert boss_a.get(f"/api/farmconnect/students/{profile.pk}/availability/").status_code in (403, 404)
        assert boss_a.patch(f"/api/farmconnect/hours/{record['id']}/", {"actual_hours": "1"}, **J).status_code in (403, 404)
        assert boss_a.get("/api/farmconnect/regions/").status_code in (403, 404)  # the module is off there
        with schema_context("tenant_b"):
            assert WorkHoursRecord.objects.get().actual_hours == Decimal("5.00")
