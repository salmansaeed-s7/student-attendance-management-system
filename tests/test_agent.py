"""Automated tests for the offline AI Agent, deterministic analytics, RBAC, HITL, and triage."""

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session

from app.agent.pending_actions import pending_action_store
from app.models.attendance import AttendanceStatus
from app.repositories import attendance_repo, enrollment_repo, review_request_repo
from app.services import analytics_service


@pytest.fixture(autouse=True)
def force_fallback_provider(monkeypatch):
    """Ensure all agent tests run deterministically offline without requiring Ollama."""
    monkeypatch.setenv("SAMS_AGENT_PROVIDER", "fallback")
    pending_action_store.clear()
    yield
    pending_action_store.clear()


# --- 1. Pure Deterministic Analytics Math Tests ---


def test_recovery_classes_needed_exact_integer_math():
    # 0 countable -> 0 needed
    assert analytics_service.compute_recovery_classes_needed(0, 0) == 0
    # 3 attended / 4 countable = 75.0% -> 0 needed
    assert analytics_service.compute_recovery_classes_needed(4, 3) == 0
    # 6 attended / 10 countable = 60.0% -> 3*10 - 4*6 = 6 needed (12/16 = 75%)
    assert analytics_service.compute_recovery_classes_needed(10, 6) == 6
    # 7 attended / 10 countable = 70.0% -> 3*10 - 4*7 = 2 needed (9/12 = 75%)
    assert analytics_service.compute_recovery_classes_needed(10, 7) == 2
    # 9 attended / 10 countable = 90.0% -> 0 needed, safe_to_miss = floor((36-30)/3) = 2
    assert analytics_service.compute_recovery_classes_needed(10, 9) == 0
    assert analytics_service.compute_safe_to_miss(10, 9) == 2
    # 6 attended / 10 countable = 60.0% -> safe_to_miss = 0
    assert analytics_service.compute_safe_to_miss(10, 6) == 0


def test_at_risk_detection_rate_and_consecutive_absences(db_session: Session, seeded_world: dict):
    course1 = seeded_world["course1"]
    student1 = seeded_world["student1"]
    staff1 = seeded_world["staff1"]

    # Add 10 present + 3 most recent consecutive absent => 10/13 = 76.9% (>=75%), BUT streak == 3!
    # First overwrite Oct 1 record to present so we control exact history.
    attendance_repo.bulk_upsert(
        db_session,
        course_id=course1.id,
        date="2026-10-01",
        entries=[(student1.id, AttendanceStatus.PRESENT)],
        marked_by=staff1.id,
    )
    for day in range(2, 11):
        attendance_repo.bulk_upsert(
            db_session,
            course_id=course1.id,
            date=f"2026-10-{day:02d}",
            entries=[(student1.id, AttendanceStatus.PRESENT)],
            marked_by=staff1.id,
        )
    for day in (11, 12, 13):
        attendance_repo.bulk_upsert(
            db_session,
            course_id=course1.id,
            date=f"2026-10-{day:02d}",
            entries=[(student1.id, AttendanceStatus.ABSENT)],
            marked_by=staff1.id,
        )

    metrics = analytics_service.analyze_student_course(
        db_session,
        student=student1,
        course=course1,
    )
    assert metrics["countable_records"] == 13
    assert metrics["attended_records"] == 10
    assert metrics["below_threshold"] is False
    assert metrics["consecutive_absences"] == 3
    assert metrics["is_at_risk"] is True
    assert metrics["classes_needed"] == 0
    assert any("consecutive absences" in r for r in metrics["risk_reasons"])


def test_at_risk_ignores_zero_countable_records(db_session: Session, seeded_world: dict):
    course1 = seeded_world["course1"]
    student2 = seeded_world["student2"]

    # Enroll student2 into course1 with zero records
    enrollment_repo.create(db_session, student_id=student2.id, course_id=course1.id)
    metrics = analytics_service.analyze_student_course(
        db_session,
        student=student2,
        course=course1,
    )
    assert metrics["countable_records"] == 0
    assert metrics["attendance_rate"] is None
    assert metrics["below_threshold"] is False
    assert metrics["is_at_risk"] is False
    assert metrics["classes_needed"] == 0


# --- 2. Strict AI RBAC Tests ---


def test_agent_status_reports_fallback_mode(client: TestClient, seeded_world: dict, login_as):
    login_as(client, "admin@sams.edu", "Admin@123")
    resp = client.get("/api/agent/status")
    assert resp.status_code == 200
    data = resp.json()
    assert data["mode"] == "fallback"
    assert data["display_label"] == "Offline Rule Engine"
    assert len(data["capabilities"]) > 0


def test_student_rbac_boundaries_in_agent(
    client: TestClient,
    db_session: Session,
    seeded_world: dict,
    login_as,
):
    review = review_request_repo.create(
        db_session,
        attendance_id=seeded_world["rec1"].id,
        student_id=seeded_world["student1"].id,
        message="I attended the lab and signed the sheet.",
    )

    login_as(client, "alice@sams.edu", "Student@123")

    # 403 on admin review triage
    assert client.post(f"/api/agent/triage/review/{review.id}").status_code == 403

    # Cannot query another student's data via chat (no leak of Bob's records)
    cross_resp = client.post(
        "/api/agent/chat",
        json={"message": "Show Bob's attendance in CS202"},
    )
    assert cross_resp.status_code == 200
    assert cross_resp.json()["intent"] == "denied_cross_student"
    assert cross_resp.json()["pending_action"] is None
    assert "CS202" not in cross_resp.json()["reply"]

    # Cannot create write proposals via chat
    write_resp = client.post(
        "/api/agent/chat",
        json={"message": "Mark me present in CS101 on 2026-10-01"},
    )
    assert write_resp.status_code == 200
    assert write_resp.json()["intent"] == "denied_write"
    assert write_resp.json()["pending_action"] is None


def test_staff_rbac_boundaries_in_agent(
    client: TestClient,
    db_session: Session,
    seeded_world: dict,
    login_as,
):
    review = review_request_repo.create(
        db_session,
        attendance_id=seeded_world["rec1"].id,
        student_id=seeded_world["student1"].id,
        message="Please review my absence.",
    )

    login_as(client, "staff1@sams.edu", "Staff@123")

    # 403 on admin triage
    assert client.post(f"/api/agent/triage/review/{review.id}").status_code == 403

    # Cannot query unassigned course CS202
    query_resp = client.post(
        "/api/agent/chat",
        json={"message": "Who is below 75% in CS202?"},
    )
    assert query_resp.status_code == 200
    assert query_resp.json()["intent"] == "denied_course"

    # Cannot propose writes for unassigned course CS202
    write_resp = client.post(
        "/api/agent/chat",
        json={"message": "Mark everyone present in CS202 on 2026-10-05"},
    )
    assert write_resp.status_code == 200
    assert write_resp.json()["intent"] == "denied_course"
    assert write_resp.json()["pending_action"] is None


# --- 3. Human-in-the-Loop Write Safety Tests ---


def test_hitl_write_requires_owner_confirmation_and_supports_cancel(
    client: TestClient,
    db_session: Session,
    seeded_world: dict,
    login_as,
):
    course1 = seeded_world["course1"]
    student1 = seeded_world["student1"]

    # Staff1 proposes updating CS101 on 2026-10-08
    login_as(client, "staff1@sams.edu", "Staff@123")
    propose_resp = client.post(
        "/api/agent/chat",
        json={"message": "Mark everyone present in CS101 on 2026-10-08"},
    )
    assert propose_resp.status_code == 200
    pending = propose_resp.json()["pending_action"]
    assert pending is not None
    action_id = pending["action_id"]

    # DB MUST NOT be modified before confirmation
    assert (
        attendance_repo.get_by_course_student_date(
            db_session,
            course_id=course1.id,
            student_id=student1.id,
            date="2026-10-08",
        )
        is None
    )

    # Another user (admin AND staff2) attempting to confirm MUST get HTTP 403
    client.post("/api/auth/logout")
    login_as(client, "staff2@sams.edu", "Staff@123")
    assert client.post(f"/api/agent/confirm/{action_id}").status_code == 403
    assert client.post(f"/api/agent/cancel/{action_id}").status_code == 403

    client.post("/api/auth/logout")
    login_as(client, "admin@sams.edu", "Admin@123")
    assert client.post(f"/api/agent/confirm/{action_id}").status_code == 403

    # Owner (staff1) cancels -> DB still unchanged, later confirm blocked (409)
    client.post("/api/auth/logout")
    login_as(client, "staff1@sams.edu", "Staff@123")
    cancel_resp = client.post(f"/api/agent/cancel/{action_id}")
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["action"]["status"] == "cancelled"
    assert client.post(f"/api/agent/confirm/{action_id}").status_code == 409
    assert (
        attendance_repo.get_by_course_student_date(
            db_session,
            course_id=course1.id,
            student_id=student1.id,
            date="2026-10-08",
        )
        is None
    )

    # New proposal confirmed by owner -> DB updated, double confirm blocked (409)
    propose2 = client.post(
        "/api/agent/chat",
        json={"message": "Mark everyone present in CS101 on 2026-10-08"},
    )
    action_id_2 = propose2.json()["pending_action"]["action_id"]
    confirm_resp = client.post(f"/api/agent/confirm/{action_id_2}")
    assert confirm_resp.status_code == 200
    assert confirm_resp.json()["action"]["status"] == "confirmed"
    assert client.post(f"/api/agent/confirm/{action_id_2}").status_code == 409

    saved = attendance_repo.get_by_course_student_date(
        db_session,
        course_id=course1.id,
        student_id=student1.id,
        date="2026-10-08",
    )
    assert saved is not None
    assert saved.status == AttendanceStatus.PRESENT


# --- 4. Admin Review Triage Test ---


def test_admin_review_triage_returns_structured_recommendation_without_mutating(
    client: TestClient,
    db_session: Session,
    seeded_world: dict,
    login_as,
):
    review = review_request_repo.create(
        db_session,
        attendance_id=seeded_world["rec1"].id,
        student_id=seeded_world["student1"].id,
        message="I visited the campus clinic and have a doctor's note for that morning.",
    )

    login_as(client, "admin@sams.edu", "Admin@123")
    triage_resp = client.post(f"/api/agent/triage/review/{review.id}")
    assert triage_resp.status_code == 200
    data = triage_resp.json()

    assert data["review_id"] == review.id
    assert data["recommended_decision"] == "approve"
    assert data["recommended_status"] == "excused"
    assert 0.0 <= data["confidence"] <= 1.0
    assert isinstance(data["reasoning"], str) and len(data["reasoning"]) > 10
    assert isinstance(data["draft_response"], str) and len(data["draft_response"]) > 10

    # Verify triage NEVER auto-resolves review or modifies attendance record
    refreshed_review = review_request_repo.get_by_id(db_session, review.id)
    assert refreshed_review is not None
    assert refreshed_review.status.value == "pending"
    assert refreshed_review.attendance_record.status == AttendanceStatus.ABSENT
