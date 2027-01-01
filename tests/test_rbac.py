"""Strict RBAC boundary tests across web and API routes."""

from fastapi.testclient import TestClient


def test_student_blocked_from_staff_and_admin_endpoints(
    client: TestClient,
    seeded_world: dict,
    login_as,
):
    login_as(client, "alice@sams.edu", "Student@123")

    # Blocked from admin and staff web dashboards
    assert client.get("/admin").status_code == 403
    assert client.get("/staff").status_code == 403
    assert client.get("/student").status_code == 200

    # Blocked from admin APIs
    assert client.get("/api/admin/stats").status_code == 403
    assert client.get("/api/admin/users").status_code == 403
    assert client.post("/api/admin/reviews/1/approve", json={
        "corrected_status": "present",
        "admin_response": "Sneaky approval",
    }).status_code == 403

    # Blocked from marking attendance via staff endpoint
    bulk_resp = client.post(
        "/api/staff/attendance/bulk",
        json={
            "course_id": seeded_world["course1"].id,
            "date": "2026-10-02",
            "entries": [{"student_id": seeded_world["student1"].id, "status": "present"}],
        },
    )
    assert bulk_resp.status_code == 403

    # Blocked from viewing another student's unenrolled course attendance
    other_course_resp = client.get(
        f"/api/student/attendance?course_id={seeded_world['course2'].id}"
    )
    assert other_course_resp.status_code == 403

    # Blocked from submitting review for another student's attendance record
    other_review_resp = client.post(
        "/api/student/reviews",
        json={
            "attendance_id": seeded_world["rec2"].id,
            "message": "Trying to review another student's record.",
        },
    )
    assert other_review_resp.status_code == 403


def test_staff_blocked_from_admin_unassigned_courses_and_review_resolution(
    client: TestClient,
    seeded_world: dict,
    login_as,
):
    login_as(client, "staff1@sams.edu", "Staff@123")

    # Web routes
    assert client.get("/admin").status_code == 403
    assert client.get("/student").status_code == 403
    assert client.get("/staff").status_code == 200

    # Admin APIs
    assert client.get("/api/admin/users").status_code == 403
    assert client.get("/api/admin/reviews").status_code == 403
    assert client.post(
        "/api/admin/reviews/1/reject",
        json={"admin_response": "Unauthorized rejection attempt"},
    ).status_code == 403

    # Unassigned course (course2 belongs to staff2)
    assert client.get(
        f"/api/staff/courses/{seeded_world['course2'].id}/roster?date=2026-10-01"
    ).status_code == 403
    assert client.get(
        f"/api/staff/courses/{seeded_world['course2'].id}/summary"
    ).status_code == 403
    assert client.post(
        "/api/staff/attendance/bulk",
        json={
            "course_id": seeded_world["course2"].id,
            "date": "2026-10-02",
            "entries": [{"student_id": seeded_world["student2"].id, "status": "present"}],
        },
    ).status_code == 403
