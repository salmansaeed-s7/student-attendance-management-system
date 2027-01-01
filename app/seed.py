"""Idempotent database auto-seed script for demo/presentation data."""

from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.auth import hash_password
from app.database import Base, SessionLocal, engine
from app.models.attendance import AttendanceStatus
from app.models.user import UserRole
from app.repositories import (
    attendance_repo,
    course_repo,
    enrollment_repo,
    review_request_repo,
    user_repo,
)


def _recent_weekdays(count: int = 10) -> list[str]:
    """Return the most recent `count` weekdays in ascending YYYY-MM-DD order."""
    days: list[date] = []
    cursor = date.today()
    while len(days) < count:
        if cursor.weekday() < 5:  # Monday=0 .. Friday=4
            days.append(cursor)
        cursor -= timedelta(days=1)
    days.reverse()
    return [d.isoformat() for d in days]


def seed_database(db: Session) -> bool:
    """Populate database with sample data if no users exist yet.

    Returns True if seed data was inserted, False if database was already populated.
    """
    if user_repo.count_all(db) > 0:
        return False

    # 1. Users (1 Admin, 2 Staff, 5 Students) using @sams.edu emails
    user_repo.create(
        db,
        full_name="Dr. Evelyn Carter",
        email="admin@sams.edu",
        password_hash=hash_password("Admin@123"),
        role=UserRole.ADMIN,
    )
    staff_marcus = user_repo.create(
        db,
        full_name="Prof. Marcus Hayes",
        email="staff1@sams.edu",
        password_hash=hash_password("Staff@123"),
        role=UserRole.STAFF,
    )
    staff_priya = user_repo.create(
        db,
        full_name="Prof. Priya Nair",
        email="staff2@sams.edu",
        password_hash=hash_password("Staff@123"),
        role=UserRole.STAFF,
    )

    alice = user_repo.create(
        db,
        full_name="Alice Morgan",
        email="alice@sams.edu",
        password_hash=hash_password("Student@123"),
        role=UserRole.STUDENT,
    )
    bob = user_repo.create(
        db,
        full_name="Bob Chen",
        email="bob@sams.edu",
        password_hash=hash_password("Student@123"),
        role=UserRole.STUDENT,
    )
    carol = user_repo.create(
        db,
        full_name="Carol Patel",
        email="carol@sams.edu",
        password_hash=hash_password("Student@123"),
        role=UserRole.STUDENT,
    )
    david = user_repo.create(
        db,
        full_name="David Kim",
        email="david@sams.edu",
        password_hash=hash_password("Student@123"),
        role=UserRole.STUDENT,
    )
    emma = user_repo.create(
        db,
        full_name="Emma Wilson",
        email="emma@sams.edu",
        password_hash=hash_password("Student@123"),
        role=UserRole.STUDENT,
    )

    # 2. Courses (3 Courses across 2 Staff)
    cs301 = course_repo.create(
        db,
        code="CS301",
        title="Software Engineering Principles",
        staff_id=staff_marcus.id,
    )
    cs302 = course_repo.create(
        db,
        code="CS302",
        title="Database Systems",
        staff_id=staff_marcus.id,
    )
    cs303 = course_repo.create(
        db,
        code="CS303",
        title="Operating Systems",
        staff_id=staff_priya.id,
    )

    # 3. Enrollments
    enroll_map = {
        cs301.id: [alice, bob, carol, david, emma],
        cs302.id: [alice, bob, carol, david],
        cs303.id: [carol, david, emma],
    }
    for course_id, students in enroll_map.items():
        for student in students:
            enrollment_repo.create(db, student_id=student.id, course_id=course_id)

    # 4. Two weeks (10 weekdays) of realistic attendance data
    P = AttendanceStatus.PRESENT
    A = AttendanceStatus.ABSENT
    L = AttendanceStatus.LATE
    E = AttendanceStatus.EXCUSED

    dates = _recent_weekdays(10)

    patterns = {
        # CS301 (Prof. Marcus Hayes)
        (cs301.id, alice.id): (staff_marcus.id, [P, P, P, L, P, P, A, P, P, P]),   # 90.0%
        (cs301.id, bob.id): (staff_marcus.id, [P, A, P, A, L, P, A, P, P, P]),     # 70.0% (<75%)
        (cs301.id, carol.id): (staff_marcus.id, [P, P, P, P, P, E, P, P, P, P]),   # 100.0%
        (cs301.id, david.id): (staff_marcus.id, [P, P, A, P, P, L, P, A, P, P]),   # 80.0%
        (cs301.id, emma.id): (staff_marcus.id, [P, P, P, P, L, P, P, P, A, P]),    # 90.0%
        # CS302 (Prof. Marcus Hayes)
        (cs302.id, alice.id): (staff_marcus.id, [P, A, A, P, A, L, P, A, P, P]),   # 60.0% (<75%)
        (cs302.id, bob.id): (staff_marcus.id, [P, P, L, P, P, P, A, P, P, P]),     # 90.0%
        (cs302.id, carol.id): (staff_marcus.id, [P, A, P, P, P, P, E, A, P, P]),   # 77.8%
        (cs302.id, david.id): (staff_marcus.id, [P, P, P, P, A, P, P, L, P, P]),   # 90.0%
        # CS303 (Prof. Priya Nair)
        (cs303.id, carol.id): (staff_priya.id, [A, P, P, A, L, P, A, P, P, P]),    # 70.0% (<75%)
        (cs303.id, david.id): (staff_priya.id, [P, P, P, E, P, P, P, A, P, P]),    # 88.9%
        (cs303.id, emma.id): (staff_priya.id, [P, P, P, P, P, P, L, P, P, P]),     # 100.0%
    }

    target_alice_absent = None
    target_bob_absent = None

    for day_idx, day_str in enumerate(dates):
        course_batches: dict[int, tuple[int, list[tuple[int, AttendanceStatus]]]] = {}
        for (course_id, student_id), (marker_id, seq) in patterns.items():
            course_batches.setdefault(course_id, (marker_id, []))[1].append(
                (student_id, seq[day_idx])
            )
        for course_id, (marker_id, entries) in course_batches.items():
            saved = attendance_repo.bulk_upsert(
                db,
                course_id=course_id,
                date=day_str,
                entries=entries,
                marked_by=marker_id,
            )
            for rec in saved:
                if (
                    rec.course_id == cs302.id
                    and rec.student_id == alice.id
                    and rec.status == A
                    and day_idx == 7
                ):
                    target_alice_absent = rec
                if (
                    rec.course_id == cs301.id
                    and rec.student_id == bob.id
                    and rec.status == A
                    and day_idx == 6
                ):
                    target_bob_absent = rec

    # 5. Two pending review requests
    if target_alice_absent is not None:
        review_request_repo.create(
            db,
            attendance_id=target_alice_absent.id,
            student_id=alice.id,
            message=(
                "I attended the CS302 lab session and submitted my normalization worksheet "
                "in person. Please verify the sign-in sheet and update my status."
            ),
        )
    if target_bob_absent is not None:
        review_request_repo.create(
            db,
            attendance_id=target_bob_absent.id,
            student_id=bob.id,
            message=(
                "I visited the campus clinic that morning and emailed my doctor's note to "
                "Prof. Hayes. Requesting this absence be marked as excused."
            ),
        )

    return True


def main() -> None:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        inserted = seed_database(db)
        if inserted:
            print("Seed data created successfully in attendance.db.")
        else:
            print("Database already contains users; skipping seed.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
