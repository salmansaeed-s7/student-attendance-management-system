"""Role-scoped AI agent tools enforcing strict defense-in-depth RBAC."""

from sqlalchemy.orm import Session

from app.models.attendance import AttendanceStatus
from app.models.course import Course
from app.models.user import User, UserRole
from app.repositories import course_repo, enrollment_repo, review_request_repo, user_repo
from app.services import analytics_service, attendance_service, review_service
from app.services.exceptions import ForbiddenError, NotFoundError, ValidationError


def _require_roles(current_user: User, *allowed: UserRole) -> None:
    if current_user.role not in allowed:
        raise ForbiddenError("You do not have permission to execute this agent tool.")


def _find_course_by_code(db: Session, course_code: str) -> Course:
    course = course_repo.get_by_code(db, course_code)
    if course is None:
        raise NotFoundError(f"Course '{course_code.strip().upper()}' not found.")
    return course


def _find_student_in_course_or_global(
    db: Session,
    *,
    student_query: str,
    course_id: int | None = None,
) -> list[User]:
    needle = student_query.strip().lower()
    if course_id is not None:
        candidates = enrollment_repo.list_students_in_course(db, course_id)
    else:
        candidates = user_repo.list_all(db, role=UserRole.STUDENT)

    exact = [
        u
        for u in candidates
        if u.full_name.lower() == needle or u.email.lower() == needle
    ]
    if exact:
        return exact
    return [
        u
        for u in candidates
        if needle in u.full_name.lower() or needle in u.email.lower()
    ]


# --- Admin Tools ---


def admin_get_review_context(db: Session, *, current_user: User, review_id: int) -> dict:
    _require_roles(current_user, UserRole.ADMIN)
    review = review_request_repo.get_by_id(db, review_id)
    if review is None:
        raise NotFoundError(f"Review request with id {review_id} not found.")

    serialized = review_service.serialize_review(review).model_dump(mode="json")
    metrics = analytics_service.analyze_student_course(
        db,
        student=review.student,
        course=review.attendance_record.course,
    )
    return {
        "review": serialized,
        "student_metrics": metrics,
    }


def admin_query_attendance(
    db: Session,
    *,
    current_user: User,
    course_code: str | None = None,
    student_name: str | None = None,
    date: str | None = None,
) -> list[dict]:
    _require_roles(current_user, UserRole.ADMIN)
    course_id = _find_course_by_code(db, course_code).id if course_code else None
    student_id: int | None = None
    if student_name:
        matches = _find_student_in_course_or_global(
            db,
            student_query=student_name,
            course_id=course_id,
        )
        if not matches:
            return []
        student_id = matches[0].id

    records = attendance_service.list_admin_attendance(
        db,
        course_id=course_id,
        student_id=student_id,
        date=date,
    )
    return [r.model_dump(mode="json") for r in records]


def admin_get_at_risk_students(
    db: Session,
    *,
    current_user: User,
    course_code: str | None = None,
) -> list[dict]:
    _require_roles(current_user, UserRole.ADMIN)
    course_ids = [_find_course_by_code(db, course_code).id] if course_code else None
    return analytics_service.get_at_risk_students(db, course_ids=course_ids)


# --- Staff Tools ---


def staff_query_own_course_attendance(
    db: Session,
    *,
    current_user: User,
    course_code: str | None = None,
    student_name: str | None = None,
    date: str | None = None,
) -> list[dict]:
    _require_roles(current_user, UserRole.STAFF)
    assigned_courses = course_repo.list_by_staff(db, current_user.id)
    if course_code:
        target = _find_course_by_code(db, course_code)
        if target.staff_id != current_user.id:
            raise ForbiddenError(f"You are not assigned to course {target.code}.")
        target_courses = [target]
    else:
        target_courses = assigned_courses

    results: list[dict] = []
    for course in target_courses:
        roster = enrollment_repo.list_students_in_course(db, course.id)
        allowed_student_ids = {s.id for s in roster}
        if student_name:
            needle = student_name.strip().lower()
            allowed_student_ids = {
                s.id for s in roster if needle in s.full_name.lower() or needle in s.email.lower()
            }
            if not allowed_student_ids:
                continue

        records = attendance_service.list_admin_attendance(
            db,
            course_id=course.id,
            date=date,
        )
        for rec in records:
            if rec.student_id in allowed_student_ids:
                results.append(rec.model_dump(mode="json"))
    return results


def staff_get_course_at_risk_students(
    db: Session,
    *,
    current_user: User,
    course_code: str | None = None,
) -> list[dict]:
    _require_roles(current_user, UserRole.STAFF)
    if course_code:
        target = _find_course_by_code(db, course_code)
        if target.staff_id != current_user.id:
            raise ForbiddenError(f"You are not assigned to course {target.code}.")
        course_ids = [target.id]
    else:
        course_ids = [c.id for c in course_repo.list_by_staff(db, current_user.id)]
    return analytics_service.get_at_risk_students(db, course_ids=course_ids)


# --- Shared Admin/Staff Write Proposal Tool (NEVER mutates DB) ---


def propose_attendance_update(
    db: Session,
    *,
    current_user: User,
    course_code: str,
    date: str,
    updates: list[dict],
) -> dict:
    """Validate and build a HITL preview payload without modifying SQLite.

    `updates` is a list of {"student_id": int, "status": str}.
    """
    _require_roles(current_user, UserRole.ADMIN, UserRole.STAFF)

    course = _find_course_by_code(db, course_code)
    if current_user.role == UserRole.STAFF and course.staff_id != current_user.id:
        raise ForbiddenError(f"You are not assigned to course {course.code}.")

    enrolled_students = {s.id: s for s in enrollment_repo.list_students_in_course(db, course.id)}
    if not updates:
        raise ValidationError("No student attendance updates were specified.")

    existing_records = {
        rec.student_id: rec
        for rec in attendance_service.list_admin_attendance(
            db,
            course_id=course.id,
            date=date,
        )
    }

    changes: list[dict] = []
    seen_ids: set[int] = set()
    for item in updates:
        sid = int(item["student_id"])
        if sid in seen_ids:
            raise ValidationError(f"Duplicate student entry for ID {sid}.")
        seen_ids.add(sid)

        if sid not in enrolled_students:
            raise ValidationError(f"Student ID {sid} is not enrolled in {course.code}.")

        new_status = AttendanceStatus(str(item["status"]).strip().lower())
        student = enrolled_students[sid]
        prev_rec = existing_records.get(sid)
        prev_status = (
            prev_rec.status.value
            if prev_rec is not None and isinstance(prev_rec.status, AttendanceStatus)
            else (str(prev_rec.status) if prev_rec is not None else None)
        )
        changes.append(
            {
                "student_id": sid,
                "student_name": student.full_name,
                "previous_status": prev_status,
                "new_status": new_status.value,
            }
        )

    return {
        "course_id": course.id,
        "course_code": course.code,
        "course_title": course.title,
        "date": date,
        "changes": changes,
    }


# --- Student Tools (Strictly Read-Only, Locked to current_user.id) ---


def student_get_my_attendance_summary(
    db: Session,
    *,
    current_user: User,
    course_code: str | None = None,
) -> dict:
    _require_roles(current_user, UserRole.STUDENT)
    dashboard = attendance_service.get_student_dashboard(db, current_user)
    if course_code:
        upper_code = course_code.strip().upper()
        matched = [c for c in dashboard["courses"] if c["code"].upper() == upper_code]
        if not matched:
            raise ForbiddenError(f"You are not enrolled in course {upper_code}.")
        dashboard = {**dashboard, "courses": matched}
    return dashboard


def student_calculate_my_recovery_plan(
    db: Session,
    *,
    current_user: User,
    course_code: str | None = None,
) -> list[dict]:
    _require_roles(current_user, UserRole.STUDENT)
    course_id: int | None = None
    if course_code:
        course = _find_course_by_code(db, course_code)
        enrollment = enrollment_repo.get_by_student_and_course(
            db,
            student_id=current_user.id,
            course_id=course.id,
        )
        if enrollment is None:
            raise ForbiddenError(f"You are not enrolled in course {course.code}.")
        course_id = course.id
    return analytics_service.get_student_recovery_plans(
        db,
        student=current_user,
        course_id=course_id,
    )


def student_get_my_review_requests(db: Session, *, current_user: User) -> list[dict]:
    _require_roles(current_user, UserRole.STUDENT)
    reviews = review_service.list_student_reviews(db, current_user)
    return [r.model_dump(mode="json") for r in reviews]
