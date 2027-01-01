"""Data access repository for Enrollment entities."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models.course import Course
from app.models.enrollment import Enrollment
from app.models.user import User


def get_by_id(db: Session, enrollment_id: int) -> Enrollment | None:
    stmt = (
        select(Enrollment)
        .options(joinedload(Enrollment.student), joinedload(Enrollment.course))
        .where(Enrollment.id == enrollment_id)
    )
    return db.execute(stmt).unique().scalar_one_or_none()


def get_by_student_and_course(db: Session, student_id: int, course_id: int) -> Enrollment | None:
    stmt = select(Enrollment).where(
        Enrollment.student_id == student_id,
        Enrollment.course_id == course_id,
    )
    return db.execute(stmt).scalar_one_or_none()


def list_all(
    db: Session,
    *,
    course_id: int | None = None,
    student_id: int | None = None,
) -> list[Enrollment]:
    stmt = (
        select(Enrollment)
        .options(joinedload(Enrollment.student), joinedload(Enrollment.course))
        .join(Course, Enrollment.course_id == Course.id)
        .join(User, Enrollment.student_id == User.id)
    )
    if course_id is not None:
        stmt = stmt.where(Enrollment.course_id == course_id)
    if student_id is not None:
        stmt = stmt.where(Enrollment.student_id == student_id)
    stmt = stmt.order_by(Course.code, User.full_name)
    return list(db.execute(stmt).unique().scalars().all())


def list_students_in_course(db: Session, course_id: int) -> list[User]:
    stmt = (
        select(User)
        .join(Enrollment, Enrollment.student_id == User.id)
        .where(Enrollment.course_id == course_id)
        .order_by(User.full_name)
    )
    return list(db.execute(stmt).scalars().all())


def list_courses_for_student(db: Session, student_id: int) -> list[Course]:
    stmt = (
        select(Course)
        .options(joinedload(Course.staff))
        .join(Enrollment, Enrollment.course_id == Course.id)
        .where(Enrollment.student_id == student_id)
        .order_by(Course.code)
    )
    return list(db.execute(stmt).unique().scalars().all())


def get_enrolled_student_ids(db: Session, course_id: int) -> set[int]:
    stmt = select(Enrollment.student_id).where(Enrollment.course_id == course_id)
    return set(db.execute(stmt).scalars().all())


def count_by_student(db: Session, student_id: int) -> int:
    stmt = select(func.count(Enrollment.id)).where(Enrollment.student_id == student_id)
    return int(db.execute(stmt).scalar_one())


def create(db: Session, *, student_id: int, course_id: int) -> Enrollment:
    enrollment = Enrollment(student_id=student_id, course_id=course_id)
    db.add(enrollment)
    db.commit()
    return get_by_id(db, enrollment.id)  # type: ignore[return-value]


def delete(db: Session, enrollment: Enrollment) -> None:
    db.delete(enrollment)
    db.commit()
