"""Tests for attendance CRUD, enrollment validation, and rate calculation."""

from fastapi.testclient import TestClient


def test_staff_bulk_attendance_create_and_update(
    client: TestClient,
    seeded_world: dict,
    login_as,
):
    login_as(client, "staff1@sams.edu", "Staff@123")
    course1_id = seeded_world["course1"].id
    student1_id = seeded_world["student1"].id

    # Create attendance for a new date
    resp = client.post(
        "/api/staff/attendance/bulk",
        json={
            "course_id": course1_id,
            "date": "2026-10-02",
            "entries": [{"student_id": student1_id, "status": "present"}],
        },
    )
    assert resp.status_code == 200
    assert resp.json()[0]["status"] == "present"

    # Update the same date
    resp_update = client.post(
        "/api/staff/attendance/bulk",
        json={
            "course_id": course1_id,
            "date": "2026-10-02",
            "entries": [{"student_id": student1_id, "status": "late"}],
        },
    )
    assert resp_update.status_code == 200
    assert resp_update.json()[0]["status"] == "late"

    # Verify summary calculation: 1 absent (Oct 1) + 1 late (Oct 2) => 50.0%, below_threshold=True
    summary = client.get(f"/api/staff/courses/{course1_id}/summary")
    assert summary.status_code == 200
    student_row = summary.json()["students"][0]
    assert student_row["attendance_rate"] == 50.0
    assert student_row["below_threshold"] is True


def test_staff_bulk_attendance_rejects_unenrolled_student_atomically(
    client: TestClient,
    seeded_world: dict,
    login_as,
):
    login_as(client, "staff1@sams.edu", "Staff@123")
    course1_id = seeded_world["course1"].id
    student1_id = seeded_world["student1"].id  # enrolled in course1
    student2_id = seeded_world["student2"].id  # NOT enrolled in course1

    resp = client.post(
        "/api/staff/attendance/bulk",
        json={
            "course_id": course1_id,
            "date": "2026-10-05",
            "entries": [
                {"student_id": student1_id, "status": "present"},
                {"student_id": student2_id, "status": "absent"},
            ],
        },
    )
    assert resp.status_code == 400
    assert "not enrolled" in resp.json()["detail"].lower()

    # Confirm atomic rollback: student1 was NOT saved for 2026-10-05 either
    roster = client.get(f"/api/staff/courses/{course1_id}/roster?date=2026-10-05")
    assert roster.status_code == 200
    assert roster.json()[0]["status"] is None


def test_null_attendance_rate_when_no_countable_records(
    client: TestClient,
    seeded_world: dict,
    login_as,
):
    login_as(client, "admin@sams.edu", "Admin@123")

    # Create a brand new course with zero attendance records
    course_resp = client.post(
        "/api/admin/courses",
        json={
            "code": "CS399",
            "title": "Capstone Seminar",
            "staff_id": seeded_world["staff1"].id,
        },
    )
    assert course_resp.status_code == 201
    new_course_id = course_resp.json()["id"]

    # Enroll student1
    enroll_resp = client.post(
        "/api/admin/enrollments",
        json={
            "student_id": seeded_world["student1"].id,
            "course_id": new_course_id,
        },
    )
    assert enroll_resp.status_code == 201

    # Duplicate enrollment rejected with 409
    dup_resp = client.post(
        "/api/admin/enrollments",
        json={
            "student_id": seeded_world["student1"].id,
            "course_id": new_course_id,
        },
    )
    assert dup_resp.status_code == 409

    # Mark one EXCUSED record -> still 0 countable records => rate is None and not below_threshold
    client.post("/api/auth/logout")
    login_as(client, "staff1@sams.edu", "Staff@123")
    bulk_resp = client.post(
        "/api/staff/attendance/bulk",
        json={
            "course_id": new_course_id,
            "date": "2026-10-10",
            "entries": [{"student_id": seeded_world["student1"].id, "status": "excused"}],
        },
    )
    assert bulk_resp.status_code == 200

    summary = client.get(f"/api/staff/courses/{new_course_id}/summary")
    assert summary.status_code == 200
    assert summary.json()["course"]["attendance_rate"] is None
    assert summary.json()["course"]["below_threshold"] is False
    assert summary.json()["students"][0]["attendance_rate"] is None
    assert summary.json()["students"][0]["below_threshold"] is False


def test_admin_crud_and_attendance_filter_edit(
    client: TestClient,
    seeded_world: dict,
    login_as,
):
    login_as(client, "admin@sams.edu", "Admin@123")

    # Create user
    u_resp = client.post(
        "/api/admin/users",
        json={
            "full_name": "New Student",
            "email": "newstudent@sams.edu",
            "password": "Password123",
            "role": "student",
        },
    )
    assert u_resp.status_code == 201
    new_uid = u_resp.json()["id"]

    # Duplicate email returns 409
    assert client.post(
        "/api/admin/users",
        json={
            "full_name": "Dup Student",
            "email": "newstudent@sams.edu",
            "password": "Password123",
            "role": "student",
        },
    ).status_code == 409

    # Admin cannot delete self
    assert client.delete(f"/api/admin/users/{seeded_world['admin'].id}").status_code == 400

    # Delete unused user succeeds
    assert client.delete(f"/api/admin/users/{new_uid}").status_code == 200

    # Filter & edit attendance record
    filtered = client.get(
        f"/api/admin/attendance?course_id={seeded_world['course1'].id}&student_id={seeded_world['student1'].id}&date=2026-10-01"
    )
    assert filtered.status_code == 200
    assert len(filtered.json()) == 1
    rec_id = filtered.json()[0]["id"]

    edited = client.put(f"/api/admin/attendance/{rec_id}", json={"status": "present"})
    assert edited.status_code == 200
    assert edited.json()["status"] == "present"
