"""Data access repository for Course entities."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models.course import Course


def get_by_id(db: Session, course_id: int) -> Course | None:
    stmt = (
        select(Course)
        .options(joinedload(Course.staff))
        .where(Course.id == course_id)
    )
    return db.execute(stmt).unique().scalar_one_or_none()


def get_by_code(db: Session, code: str) -> Course | None:
    stmt = select(Course).where(func.upper(Course.code) == code.strip().upper())
    return db.execute(stmt).scalar_one_or_none()


def list_all(db: Session) -> list[Course]:
    stmt = (
        select(Course)
        .options(joinedload(Course.staff), joinedload(Course.enrollments))
        .order_by(Course.code)
    )
    return list(db.execute(stmt).unique().scalars().all())


def list_by_staff(db: Session, staff_id: int) -> list[Course]:
    stmt = (
        select(Course)
        .options(joinedload(Course.staff), joinedload(Course.enrollments))
        .where(Course.staff_id == staff_id)
        .order_by(Course.code)
    )
    return list(db.execute(stmt).unique().scalars().all())


def count_all(db: Session) -> int:
    stmt = select(func.count(Course.id))
    return int(db.execute(stmt).scalar_one())


def count_by_staff(db: Session, staff_id: int) -> int:
    stmt = select(func.count(Course.id)).where(Course.staff_id == staff_id)
    return int(db.execute(stmt).scalar_one())


def create(db: Session, *, code: str, title: str, staff_id: int) -> Course:
    course = Course(
        code=code.strip().upper(),
        title=title.strip(),
        staff_id=staff_id,
    )
    db.add(course)
    db.commit()
    return get_by_id(db, course.id)  # type: ignore[return-value]


def update(
    db: Session,
    course: Course,
    *,
    code: str | None = None,
    title: str | None = None,
    staff_id: int | None = None,
) -> Course:
    if code is not None:
        course.code = code.strip().upper()
    if title is not None:
        course.title = title.strip()
    if staff_id is not None:
        course.staff_id = staff_id
    db.commit()
    return get_by_id(db, course.id)  # type: ignore[return-value]


def delete(db: Session, course: Course) -> None:
    db.delete(course)
    db.commit()
