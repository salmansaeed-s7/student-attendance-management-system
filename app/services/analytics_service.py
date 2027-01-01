"""Deterministic attendance analytics and recovery calculations (no LLM math)."""

from sqlalchemy.orm import Session

from app.models.attendance import AttendanceRecord, AttendanceStatus
from app.models.course import Course
from app.models.user import User
from app.repositories import attendance_repo, course_repo, enrollment_repo

RISK_CONSECUTIVE_ABSENCES = 3


def compute_recovery_classes_needed(countable_total: int, attended: int) -> int:
    """Return minimum consecutive attended classes needed to reach >= 75% attendance.

    Exact integer inequality:
        (attended + k) / (countable_total + k) >= 3 / 4
        <=> 4 * attended + 4 * k >= 3 * countable_total + 3 * k
        <=> k >= 3 * countable_total - 4 * attended
    """
    if countable_total <= 0:
        return 0
    return max(0, 3 * countable_total - 4 * attended)


def compute_safe_to_miss(countable_total: int, attended: int) -> int:
    """Return maximum consecutive absences allowed while remaining >= 75% attendance.

    Exact integer inequality:
        attended / (countable_total + m) >= 3 / 4
        <=> 3 * m <= 4 * attended - 3 * countable_total
    """
    if countable_total <= 0:
        return 0
    surplus = 4 * attended - 3 * countable_total
    if surplus < 0:
        return 0
    return surplus // 3


def count_consecutive_absences(records_desc: list[AttendanceRecord]) -> int:
    """Count consecutive 'absent' records starting from the most recent date."""
    ordered = sorted(records_desc, key=lambda r: (r.date, r.id), reverse=True)
    streak = 0
    for record in ordered:
        status_val = (
            record.status
            if isinstance(record.status, AttendanceStatus)
            else AttendanceStatus(record.status)
        )
        if status_val == AttendanceStatus.ABSENT:
            streak += 1
        else:
            break
    return streak


def analyze_student_course(
    db: Session,
    *,
    student: User,
    course: Course,
) -> dict:
    """Compute exact attendance stats, risk flags, and recovery plan for a student-course pair."""
    records = attendance_repo.list_filtered(
        db,
        course_id=course.id,
        student_id=student.id,
    )
    records_desc = sorted(records, key=lambda r: (r.date, r.id), reverse=True)

    present = 0
    absent = 0
    late = 0
    excused = 0
    for rec in records_desc:
        st = rec.status.value if isinstance(rec.status, AttendanceStatus) else str(rec.status)
        if st == AttendanceStatus.PRESENT.value:
            present += 1
        elif st == AttendanceStatus.ABSENT.value:
            absent += 1
        elif st == AttendanceStatus.LATE.value:
            late += 1
        elif st == AttendanceStatus.EXCUSED.value:
            excused += 1

    total = present + absent + late + excused
    countable_total = present + absent + late
    attended = present + late

    if countable_total == 0:
        attendance_rate: float | None = None
        below_threshold = False
    else:
        attendance_rate = round((attended / countable_total) * 100.0, 1)
        below_threshold = (4 * attended) < (3 * countable_total)

    consecutive_absences = count_consecutive_absences(records_desc)
    classes_needed = compute_recovery_classes_needed(countable_total, attended)
    safe_to_miss = compute_safe_to_miss(countable_total, attended)

    reasons: list[str] = []
    if below_threshold and attendance_rate is not None:
        reasons.append(f"Attendance below 75% ({attendance_rate:.1f}%)")
    if consecutive_absences >= RISK_CONSECUTIVE_ABSENCES:
        reasons.append(f"{consecutive_absences} consecutive absences")

    is_at_risk = below_threshold or consecutive_absences >= RISK_CONSECUTIVE_ABSENCES

    recent_records = [
        {
            "date": r.date,
            "status": r.status.value if isinstance(r.status, AttendanceStatus) else str(r.status),
        }
        for r in records_desc[:6]
    ]

    return {
        "student_id": student.id,
        "student_name": student.full_name,
        "student_email": student.email,
        "course_id": course.id,
        "course_code": course.code,
        "course_title": course.title,
        "staff_name": course.staff.full_name if course.staff else "",
        "total_records": total,
        "countable_records": countable_total,
        "attended_records": attended,
        "present_count": present,
        "absent_count": absent,
        "late_count": late,
        "excused_count": excused,
        "attendance_rate": attendance_rate,
        "below_threshold": below_threshold,
        "consecutive_absences": consecutive_absences,
        "is_at_risk": is_at_risk,
        "risk_reasons": reasons,
        "classes_needed": classes_needed,
        "safe_to_miss": safe_to_miss,
        "recent_records": recent_records,
    }


def get_at_risk_students(
    db: Session,
    *,
    course_ids: list[int] | None = None,
) -> list[dict]:
    """Return all at-risk student-course records across the specified courses (or all)."""
    if course_ids is not None:
        courses = [c for cid in course_ids if (c := course_repo.get_by_id(db, cid)) is not None]
    else:
        courses = course_repo.list_all(db)

    flagged: list[dict] = []
    for course in courses:
        students = enrollment_repo.list_students_in_course(db, course.id)
        for student in students:
            metrics = analyze_student_course(db, student=student, course=course)
            if metrics["is_at_risk"]:
                flagged.append(metrics)

    flagged.sort(
        key=lambda item: (
            0 if item["below_threshold"] else 1,
            item["attendance_rate"] if item["attendance_rate"] is not None else 101.0,
            -item["consecutive_absences"],
            item["course_code"],
            item["student_name"],
        )
    )
    return flagged


def get_student_recovery_plans(
    db: Session,
    *,
    student: User,
    course_id: int | None = None,
) -> list[dict]:
    """Return exact recovery plans for every enrolled course (or one specific course)."""
    courses = enrollment_repo.list_courses_for_student(db, student.id)
    if course_id is not None:
        courses = [c for c in courses if c.id == course_id]
    return [analyze_student_course(db, student=student, course=course) for course in courses]
