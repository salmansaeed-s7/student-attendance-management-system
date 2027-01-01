"""Data access repository for AttendanceRecord entities."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models.attendance import AttendanceRecord, AttendanceStatus
from app.models.course import Course
from app.models.user import User, utc_now


def get_by_id(db: Session, record_id: int) -> AttendanceRecord | None:
    stmt = (
        select(AttendanceRecord)
        .options(
            joinedload(AttendanceRecord.course),
            joinedload(AttendanceRecord.student),
            joinedload(AttendanceRecord.marker),
            joinedload(AttendanceRecord.review_requests),
        )
        .where(AttendanceRecord.id == record_id)
    )
    return db.execute(stmt).unique().scalar_one_or_none()


def get_by_course_student_date(
    db: Session,
    *,
    course_id: int,
    student_id: int,
    date: str,
) -> AttendanceRecord | None:
    stmt = select(AttendanceRecord).where(
        AttendanceRecord.course_id == course_id,
        AttendanceRecord.student_id == student_id,
        AttendanceRecord.date == date,
    )
    return db.execute(stmt).scalar_one_or_none()


def list_filtered(
    db: Session,
    *,
    course_id: int | None = None,
    student_id: int | None = None,
    date: str | None = None,
) -> list[AttendanceRecord]:
    stmt = (
        select(AttendanceRecord)
        .options(
            joinedload(AttendanceRecord.course),
            joinedload(AttendanceRecord.student),
            joinedload(AttendanceRecord.marker),
            joinedload(AttendanceRecord.review_requests),
        )
        .join(Course, AttendanceRecord.course_id == Course.id)
        .join(User, AttendanceRecord.student_id == User.id)
    )
    if course_id is not None:
        stmt = stmt.where(AttendanceRecord.course_id == course_id)
    if student_id is not None:
        stmt = stmt.where(AttendanceRecord.student_id == student_id)
    if date is not None and date.strip():
        stmt = stmt.where(AttendanceRecord.date == date.strip())
    stmt = stmt.order_by(AttendanceRecord.date.desc(), Course.code, User.full_name)
    return list(db.execute(stmt).unique().scalars().all())


def list_for_course_and_date(
    db: Session,
    *,
    course_id: int,
    date: str,
) -> list[AttendanceRecord]:
    stmt = select(AttendanceRecord).where(
        AttendanceRecord.course_id == course_id,
        AttendanceRecord.date == date,
    )
    return list(db.execute(stmt).scalars().all())


def get_status_counts(
    db: Session,
    *,
    course_id: int | None = None,
    student_id: int | None = None,
) -> dict[str, int]:
    stmt = select(AttendanceRecord.status, func.count(AttendanceRecord.id))
    if course_id is not None:
        stmt = stmt.where(AttendanceRecord.course_id == course_id)
    if student_id is not None:
        stmt = stmt.where(AttendanceRecord.student_id == student_id)
    stmt = stmt.group_by(AttendanceRecord.status)

    counts = {status.value: 0 for status in AttendanceStatus}
    for status, total in db.execute(stmt).all():
        key = status.value if isinstance(status, AttendanceStatus) else str(status)
        counts[key] = int(total)
    return counts


def count_for_user_references(db: Session, user_id: int) -> int:
    stmt = select(func.count(AttendanceRecord.id)).where(
        (AttendanceRecord.student_id == user_id) | (AttendanceRecord.marked_by == user_id)
    )
    return int(db.execute(stmt).scalar_one())


def bulk_upsert(
    db: Session,
    *,
    course_id: int,
    date: str,
    entries: list[tuple[int, AttendanceStatus]],
    marked_by: int,
) -> list[AttendanceRecord]:
    """Atomically insert or update multiple attendance records for a course and date."""
    existing_map = {
        rec.student_id: rec
        for rec in list_for_course_and_date(db, course_id=course_id, date=date)
    }
    now = utc_now()
    touched: list[AttendanceRecord] = []

    for student_id, status in entries:
        record = existing_map.get(student_id)
        if record is not None:
            record.status = status
            record.marked_by = marked_by
            record.updated_at = now
        else:
            record = AttendanceRecord(
                course_id=course_id,
                student_id=student_id,
                date=date,
                status=status,
                marked_by=marked_by,
                updated_at=now,
            )
            db.add(record)
            existing_map[student_id] = record
        touched.append(record)

    db.commit()
    for record in touched:
        db.refresh(record)
    return touched


def update_status(
    db: Session,
    record: AttendanceRecord,
    *,
    status: AttendanceStatus,
    marked_by: int,
    commit: bool = True,
) -> AttendanceRecord:
    record.status = status
    record.marked_by = marked_by
    record.updated_at = utc_now()
    if commit:
        db.commit()
        return get_by_id(db, record.id)  # type: ignore[return-value]
    return record
