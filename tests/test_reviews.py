"""End-to-end attendance review request workflow tests."""

from fastapi.testclient import TestClient


def test_review_request_approve_workflow_updates_attendance(
    client: TestClient,
    seeded_world: dict,
    login_as,
):
    rec1_id = seeded_world["rec1"].id

    # 1. Student submits a review request
    login_as(client, "alice@sams.edu", "Student@123")
    create_resp = client.post(
        "/api/student/reviews",
        json={
            "attendance_id": rec1_id,
            "message": "I was seated in the front row and signed the paper sheet.",
        },
    )
    assert create_resp.status_code == 201
    review = create_resp.json()
    review_id = review["id"]
    assert review["status"] == "pending"

    # 2. Duplicate pending request on the same record is blocked with 409
    dup_resp = client.post(
        "/api/student/reviews",
        json={
            "attendance_id": rec1_id,
            "message": "Submitting a duplicate pending review request.",
        },
    )
    assert dup_resp.status_code == 409

    # 3. Admin views pending queue and approves with corrected status 'present'
    client.post("/api/auth/logout")
    login_as(client, "admin@sams.edu", "Admin@123")

    pending_list = client.get("/api/admin/reviews?status=pending")
    assert pending_list.status_code == 200
    assert any(r["id"] == review_id for r in pending_list.json())

    approve_resp = client.post(
        f"/api/admin/reviews/{review_id}/approve",
        json={
            "corrected_status": "present",
            "admin_response": "Verified on paper sign-in sheet. Updated to present.",
        },
    )
    assert approve_resp.status_code == 200
    approved = approve_resp.json()
    assert approved["status"] == "approved"
    assert approved["current_attendance_status"] == "present"
    assert approved["resolved_at"] is not None

    # 4. Re-resolving an already resolved request returns 409
    assert client.post(
        f"/api/admin/reviews/{review_id}/reject",
        json={"admin_response": "Cannot reject after approval."},
    ).status_code == 409

    # 5. Student verifies updated attendance record and Admin's reply
    client.post("/api/auth/logout")
    login_as(client, "alice@sams.edu", "Student@123")

    history = client.get("/api/student/attendance")
    assert history.status_code == 200
    updated_rec = next(r for r in history.json() if r["id"] == rec1_id)
    assert updated_rec["status"] == "present"
    assert updated_rec["has_pending_review"] is False

    my_reviews = client.get("/api/student/reviews")
    assert my_reviews.status_code == 200
    my_rev = next(r for r in my_reviews.json() if r["id"] == review_id)
    assert my_rev["status"] == "approved"
    assert "Verified on paper sign-in sheet" in my_rev["admin_response"]


def test_review_request_reject_keeps_attendance_unchanged(
    client: TestClient,
    seeded_world: dict,
    login_as,
):
    rec2_id = seeded_world["rec2"].id

    login_as(client, "bob@sams.edu", "Student@123")
    create_resp = client.post(
        "/api/student/reviews",
        json={
            "attendance_id": rec2_id,
            "message": "I believe I was present for this lecture.",
        },
    )
    assert create_resp.status_code == 201
    review_id = create_resp.json()["id"]

    client.post("/api/auth/logout")
    login_as(client, "admin@sams.edu", "Admin@123")
    reject_resp = client.post(
        f"/api/admin/reviews/{review_id}/reject",
        json={"admin_response": "Instructor confirmed you did not attend."},
    )
    assert reject_resp.status_code == 200
    rejected = reject_resp.json()
    assert rejected["status"] == "rejected"
    assert rejected["current_attendance_status"] == "absent"
    assert "did not attend" in rejected["admin_response"]
