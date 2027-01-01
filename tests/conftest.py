"""Shared pytest fixtures with isolated SQLite database per test."""

from pathlib import Path
from typing import Callable

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.auth import hash_password
from app.database import Base, get_db
from app.main import app
from app.models.attendance import AttendanceStatus
from app.models.user import User, UserRole
from app.repositories import attendance_repo, course_repo, enrollment_repo, user_repo


@pytest.fixture()
def db_session(tmp_path: Path):
    """Create an isolated SQLite database with foreign keys enabled for each test."""
    db_file = tmp_path / "test_attendance.db"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_conn, _):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=engine,
        expire_on_commit=False,
        future=True,
    )
    session = TestingSession()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def client(db_session: Session):
    """FastAPI TestClient wired to the isolated test DB session (skips prod lifespan)."""

    def _override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_get_db
    test_client = TestClient(app)
    try:
        yield test_client
    finally:
        app.dependency_overrides.clear()


@pytest.fixture()
def seeded_world(db_session: Session) -> dict:
    """Populate a minimal deterministic dataset for auth/RBAC/attendance/review tests."""
    admin = user_repo.create(
        db_session,
        full_name="Test Admin",
        email="admin@sams.edu",
        password_hash=hash_password("Admin@123"),
        role=UserRole.ADMIN,
    )
    staff1 = user_repo.create(
        db_session,
        full_name="Staff One",
        email="staff1@sams.edu",
        password_hash=hash_password("Staff@123"),
        role=UserRole.STAFF,
    )
    staff2 = user_repo.create(
        db_session,
        full_name="Staff Two",
        email="staff2@sams.edu",
        password_hash=hash_password("Staff@123"),
        role=UserRole.STAFF,
    )
    student1 = user_repo.create(
        db_session,
        full_name="Alice Student",
        email="alice@sams.edu",
        password_hash=hash_password("Student@123"),
        role=UserRole.STUDENT,
    )
    student2 = user_repo.create(
        db_session,
        full_name="Bob Student",
        email="bob@sams.edu",
        password_hash=hash_password("Student@123"),
        role=UserRole.STUDENT,
    )

    course1 = course_repo.create(
        db_session,
        code="CS101",
        title="Intro to CS",
        staff_id=staff1.id,
    )
    course2 = course_repo.create(
        db_session,
        code="CS202",
        title="Algorithms",
        staff_id=staff2.id,
    )

    # Enroll student1 in course1 only; student2 in course2 only
    enrollment_repo.create(db_session, student_id=student1.id, course_id=course1.id)
    enrollment_repo.create(db_session, student_id=student2.id, course_id=course2.id)

    rec1 = attendance_repo.bulk_upsert(
        db_session,
        course_id=course1.id,
        date="2026-10-01",
        entries=[(student1.id, AttendanceStatus.ABSENT)],
        marked_by=staff1.id,
    )[0]
    rec2 = attendance_repo.bulk_upsert(
        db_session,
        course_id=course2.id,
        date="2026-10-01",
        entries=[(student2.id, AttendanceStatus.ABSENT)],
        marked_by=staff2.id,
    )[0]

    return {
        "admin": admin,
        "staff1": staff1,
        "staff2": staff2,
        "student1": student1,
        "student2": student2,
        "course1": course1,
        "course2": course2,
        "rec1": rec1,
        "rec2": rec2,
    }


@pytest.fixture()
def login_as() -> Callable[[TestClient, str, str], dict]:
    """Helper to authenticate a TestClient via /api/auth/login."""

    def _login(client: TestClient, email: str, password: str) -> dict:
        resp = client.post("/api/auth/login", json={"email": email, "password": password})
        assert resp.status_code == 200, resp.text
        return resp.json()

    return _login
