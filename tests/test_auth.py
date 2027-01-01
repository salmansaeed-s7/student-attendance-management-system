"""Authentication and session cookie tests."""

from fastapi.testclient import TestClient


def test_login_success_and_role_redirects(client: TestClient, seeded_world: dict, login_as):
    admin_data = login_as(client, "admin@sams.edu", "Admin@123")
    assert admin_data["redirect_url"] == "/admin"
    assert admin_data["user"]["role"] == "admin"

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["email"] == "admin@sams.edu"

    # Logout clears session
    out = client.post("/api/auth/logout")
    assert out.status_code == 200
    assert client.get("/api/auth/me").status_code == 401

    staff_data = login_as(client, "staff1@sams.edu", "Staff@123")
    assert staff_data["redirect_url"] == "/staff"

    student_data = login_as(client, "alice@sams.edu", "Student@123")
    assert student_data["redirect_url"] == "/student"


def test_login_invalid_credentials(client: TestClient, seeded_world: dict):
    resp = client.post(
        "/api/auth/login",
        json={"email": "admin@sams.edu", "password": "WrongPassword!"},
    )
    assert resp.status_code == 401
    assert "Invalid email or password" in resp.json()["detail"]


def test_unauthenticated_api_returns_401_and_html_redirects(client: TestClient):
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/admin/stats").status_code == 401
    assert client.get("/api/staff/courses").status_code == 401
    assert client.get("/api/student/dashboard").status_code == 401

    html_resp = client.get("/admin", follow_redirects=False)
    assert html_resp.status_code == 303
    assert html_resp.headers["location"] == "/login"
