"""Attendance tracking, statistics, and summary business logic."""

from sqlalchemy.orm import Session

from app.models.attendance import AttendanceRecord, AttendanceStatus
from app.models.review_request import ReviewStatus
from app.models.user import User, UserRole
from app.repositories import (
    attendance_repo,
    course_repo,
    enrollment_repo,
    review_request_repo,
    user_repo,
)
from app.schemas.attendance import (
    AttendanceBulkSave,
    AttendanceOut,
    OverviewStats,
    RosterEntryOut,
    StudentCourseSummary,
)
from app.schemas.course import CourseSummaryOut
from app.services.exceptions import ForbiddenError, NotFoundError, ValidationError

ATTENDANCE_THRESHOLD = 75.0


def compute_rate_from_counts(counts: dict[str, int]) -> dict[str, int | float | bool | None]:
    """Compute attendance percentage using (present + late) / (total - excused) * 100.

    Returns attendance_rate=None and below_threshold=False when there are zero
    countable records (either no records at all or all records are excused).
    """
    present = counts.get(AttendanceStatus.PRESENT.value, 0)
    absent = counts.get(AttendanceStatus.ABSENT.value, 0)
    late = counts.get(AttendanceStatus.LATE.value, 0)
    excused = counts.get(AttendanceStatus.EXCUSED.value, 0)
    total = present + absent + late + excused
    countable = present + absent + late

    if countable == 0:
        rate: float | None = None
        below_threshold = False
    else:
        rate = round(((present + late) / countable) * 100.0, 1)
        below_threshold = rate < ATTENDANCE_THRESHOLD

    return {
        "total_records": total,
        "countable_records": countable,
        "present_count": present,
        "absent_count": absent,
        "late_count": late,
        "excused_count": excused,
        "attendance_rate": rate,
        "below_threshold": below_threshold,
    }


def serialize_attendance(record: AttendanceRecord) -> AttendanceOut:
    pending_review = False
    latest_review_status: str | None = None
    if record.review_requests:
        sorted_reviews = sorted(
            record.review_requests,
            key=lambda r: (r.created_at, r.id),
            reverse=True,
        )
        latest = sorted_reviews[0]
        latest_review_status = (
            latest.status.value if isinstance(latest.status, ReviewStatus) else str(latest.status)
        )
        pending_review = any(r.status == ReviewStatus.PENDING for r in record.review_requests)

    return AttendanceOut(
        id=record.id,
        course_id=record.course_id,
        course_code=record.course.code,
        course_title=record.course.title,
        student_id=record.student_id,
        student_name=record.student.full_name,
        student_email=record.student.email,
        date=record.date,
        status=record.status,
        marked_by=record.marked_by,
        marked_by_name=record.marker.full_name,
        updated_at=record.updated_at,
        has_pending_review=pending_review,
        latest_review_status=latest_review_status,
    )


def get_overview_stats(db: Session) -> OverviewStats:
    role_counts = user_repo.count_by_role(db)
    status_counts = attendance_repo.get_status_counts(db)
    rate_info = compute_rate_from_counts(status_counts)
    return OverviewStats(
        total_users=user_repo.count_all(db),
        total_admins=role_counts.get(UserRole.ADMIN.value, 0),
        total_staff=role_counts.get(UserRole.STAFF.value, 0),
        total_students=role_counts.get(UserRole.STUDENT.value, 0),
        total_courses=course_repo.count_all(db),
        overall_attendance_rate=rate_info["attendance_rate"],  # type: ignore[arg-type]
        pending_review_requests=review_request_repo.count_pending(db),
        total_attendance_records=int(rate_info["total_records"]),  # type: ignore[arg-type]
    )


def get_all_course_summaries(db: Session) -> list[CourseSummaryOut]:
    courses = course_repo.list_all(db)
    summaries: list[CourseSummaryOut] = []
    for course in courses:
        counts = attendance_repo.get_status_counts(db, course_id=course.id)
        rate_info = compute_rate_from_counts(counts)
        summaries.append(
            CourseSummaryOut(
                course_id=course.id,
                code=course.code,
                title=course.title,
                staff_name=course.staff.full_name,
                enrolled_count=len(course.enrollments),
                **rate_info,  # type: ignore[arg-type]
            )
        )
    return summaries


def list_admin_attendance(
    db: Session,
    *,
    course_id: int | None = None,
    student_id: int | None = None,
    date: str | None = None,
) -> list[AttendanceOut]:
    records = attendance_repo.list_filtered(
        db,
        course_id=course_id,
        student_id=student_id,
        date=date,
    )
    return [serialize_attendance(r) for r in records]


def admin_update_attendance(
    db: Session,
    *,
    record_id: int,
    status: AttendanceStatus,
    admin_user: User,
) -> AttendanceOut:
    record = attendance_repo.get_by_id(db, record_id)
    if record is None:
        raise NotFoundError(f"Attendance record with id {record_id} not found.")
    updated = attendance_repo.update_status(
        db,
        record,
        status=status,
        marked_by=admin_user.id,
        commit=True,
    )
    return serialize_attendance(updated)


def admin_bulk_upsert_attendance(
    db: Session,
    *,
    admin_user: User,
    course_id: int,
    date: str,
    entries: list[tuple[int, AttendanceStatus]],
) -> list[AttendanceOut]:
    """Atomically insert or update multiple attendance records on behalf of an Admin."""
    course = course_repo.get_by_id(db, course_id)
    if course is None:
        raise NotFoundError(f"Course with id {course_id} not found.")

    seen_ids: set[int] = set()
    duplicate_ids: list[int] = []
    for student_id, _ in entries:
        if student_id in seen_ids:
            duplicate_ids.append(student_id)
        seen_ids.add(student_id)

    if duplicate_ids:
        raise ValidationError(
            f"Duplicate student entries provided for IDs: {sorted(set(duplicate_ids))}."
        )

    enrolled_ids = enrollment_repo.get_enrolled_student_ids(db, course_id)
    unenrolled_ids = sorted(sid for sid in seen_ids if sid not in enrolled_ids)
    if unenrolled_ids:
        raise ValidationError(
            f"Cannot mark attendance for students not enrolled in this course: {unenrolled_ids}."
        )

    saved = attendance_repo.bulk_upsert(
        db,
        course_id=course_id,
        date=date,
        entries=entries,
        marked_by=admin_user.id,
    )
    return [serialize_attendance(attendance_repo.get_by_id(db, rec.id)) for rec in saved]  # type: ignore[arg-type]


def _assert_staff_owns_course(db: Session, staff_user: User, course_id: int):
    course = course_repo.get_by_id(db, course_id)
    if course is None:
        raise NotFoundError(f"Course with id {course_id} not found.")
    if course.staff_id != staff_user.id:
        raise ForbiddenError("You are not assigned to this course.")
    return course


def get_staff_course_summaries(db: Session, staff_user: User) -> list[CourseSummaryOut]:
    courses = course_repo.list_by_staff(db, staff_user.id)
    summaries: list[CourseSummaryOut] = []
    for course in courses:
        counts = attendance_repo.get_status_counts(db, course_id=course.id)
        rate_info = compute_rate_from_counts(counts)
        summaries.append(
            CourseSummaryOut(
                course_id=course.id,
                code=course.code,
                title=course.title,
                staff_name=course.staff.full_name,
                enrolled_count=len(course.enrollments),
                **rate_info,  # type: ignore[arg-type]
            )
        )
    return summaries


def get_staff_course_student_summary(
    db: Session,
    *,
    staff_user: User,
    course_id: int,
) -> dict:
    course = _assert_staff_owns_course(db, staff_user, course_id)
    counts = attendance_repo.get_status_counts(db, course_id=course.id)
    course_rate = compute_rate_from_counts(counts)
    students = enrollment_repo.list_students_in_course(db, course.id)

    student_summaries: list[dict] = []
    for student in students:
        s_counts = attendance_repo.get_status_counts(
            db,
            course_id=course.id,
            student_id=student.id,
        )
        s_rate = compute_rate_from_counts(s_counts)
        student_summaries.append(
            {
                "student_id": student.id,
                "student_name": student.full_name,
                "student_email": student.email,
                **s_rate,
            }
        )

    return {
        "course": {
            "course_id": course.id,
            "code": course.code,
            "title": course.title,
            "staff_name": course.staff.full_name,
            "enrolled_count": len(students),
            **course_rate,
        },
        "students": student_summaries,
    }


def get_staff_course_roster(
    db: Session,
    *,
    staff_user: User,
    course_id: int,
    date: str,
) -> list[RosterEntryOut]:
    _assert_staff_owns_course(db, staff_user, course_id)
    students = enrollment_repo.list_students_in_course(db, course_id)
    existing = {
        rec.student_id: rec
        for rec in attendance_repo.list_for_course_and_date(db, course_id=course_id, date=date)
    }
    roster: list[RosterEntryOut] = []
    for student in students:
        rec = existing.get(student.id)
        roster.append(
            RosterEntryOut(
                student_id=student.id,
                student_name=student.full_name,
                student_email=student.email,
                attendance_id=rec.id if rec else None,
                status=rec.status if rec else None,
                updated_at=rec.updated_at if rec else None,
            )
        )
    return roster


def save_staff_bulk_attendance(
    db: Session,
    *,
    staff_user: User,
    payload: AttendanceBulkSave,
) -> list[RosterEntryOut]:
    _assert_staff_owns_course(db, staff_user, payload.course_id)

    seen_ids: set[int] = set()
    duplicate_ids: list[int] = []
    for item in payload.entries:
        if item.student_id in seen_ids:
            duplicate_ids.append(item.student_id)
        seen_ids.add(item.student_id)

    if duplicate_ids:
        raise ValidationError(
            f"Duplicate student entries provided for IDs: {sorted(set(duplicate_ids))}."
        )

    enrolled_ids = enrollment_repo.get_enrolled_student_ids(db, payload.course_id)
    unenrolled_ids = sorted(sid for sid in seen_ids if sid not in enrolled_ids)
    if unenrolled_ids:
        raise ValidationError(
            f"Cannot mark attendance for students not enrolled in this course: {unenrolled_ids}."
        )

    attendance_repo.bulk_upsert(
        db,
        course_id=payload.course_id,
        date=payload.date,
        entries=[(item.student_id, item.status) for item in payload.entries],
        marked_by=staff_user.id,
    )
    return get_staff_course_roster(
        db,
        staff_user=staff_user,
        course_id=payload.course_id,
        date=payload.date,
    )


def get_student_dashboard(db: Session, student_user: User) -> dict:
    courses = enrollment_repo.list_courses_for_student(db, student_user.id)
    course_summaries: list[StudentCourseSummary] = []
    for course in courses:
        counts = attendance_repo.get_status_counts(
            db,
            course_id=course.id,
            student_id=student_user.id,
        )
        rate_info = compute_rate_from_counts(counts)
        course_summaries.append(
            StudentCourseSummary(
                course_id=course.id,
                code=course.code,
                title=course.title,
                staff_name=course.staff.full_name,
                **rate_info,  # type: ignore[arg-type]
            )
        )

    overall_counts = attendance_repo.get_status_counts(db, student_id=student_user.id)
    overall_rate = compute_rate_from_counts(overall_counts)
    pending_reviews = sum(
        1
        for r in review_request_repo.list_by_student(db, student_user.id)
        if r.status == ReviewStatus.PENDING
    )

    return {
        "overall": overall_rate,
        "enrolled_courses_count": len(course_summaries),
        "pending_reviews_count": pending_reviews,
        "courses_below_threshold": sum(1 for c in course_summaries if c.below_threshold),
        "courses": [c.model_dump() for c in course_summaries],
    }


def list_student_attendance(
    db: Session,
    *,
    student_user: User,
    course_id: int | None = None,
) -> list[AttendanceOut]:
    if course_id is not None:
        enrollment = enrollment_repo.get_by_student_and_course(
            db,
            student_id=student_user.id,
            course_id=course_id,
        )
        if enrollment is None:
            raise ForbiddenError("You are not enrolled in this course.")

    records = attendance_repo.list_filtered(
        db,
        course_id=course_id,
        student_id=student_user.id,
    )
    return [serialize_attendance(r) for r in records]
