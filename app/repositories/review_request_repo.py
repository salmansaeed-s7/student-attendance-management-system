"""Data access repository for ReviewRequest entities."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models.attendance import AttendanceRecord
from app.models.review_request import ReviewRequest, ReviewStatus
from app.models.user import utc_now


def _base_query():
    return select(ReviewRequest).options(
        joinedload(ReviewRequest.student),
        joinedload(ReviewRequest.reviewer),
        joinedload(ReviewRequest.attendance_record).joinedload(AttendanceRecord.course),
    )


def get_by_id(db: Session, review_id: int) -> ReviewRequest | None:
    stmt = _base_query().where(ReviewRequest.id == review_id)
    return db.execute(stmt).unique().scalar_one_or_none()


def get_pending_by_attendance_id(db: Session, attendance_id: int) -> ReviewRequest | None:
    stmt = select(ReviewRequest).where(
        ReviewRequest.attendance_id == attendance_id,
        ReviewRequest.status == ReviewStatus.PENDING,
    )
    return db.execute(stmt).scalar_one_or_none()


def list_all(db: Session, *, status: ReviewStatus | None = None) -> list[ReviewRequest]:
    stmt = _base_query()
    if status is not None:
        stmt = stmt.where(ReviewRequest.status == status)
    stmt = stmt.order_by(ReviewRequest.created_at.desc(), ReviewRequest.id.desc())
    return list(db.execute(stmt).unique().scalars().all())


def list_by_student(db: Session, student_id: int) -> list[ReviewRequest]:
    stmt = _base_query().where(ReviewRequest.student_id == student_id)
    stmt = stmt.order_by(ReviewRequest.created_at.desc(), ReviewRequest.id.desc())
    return list(db.execute(stmt).unique().scalars().all())


def count_pending(db: Session) -> int:
    stmt = select(func.count(ReviewRequest.id)).where(
        ReviewRequest.status == ReviewStatus.PENDING
    )
    return int(db.execute(stmt).scalar_one())


def count_for_user_references(db: Session, user_id: int) -> int:
    stmt = select(func.count(ReviewRequest.id)).where(
        (ReviewRequest.student_id == user_id) | (ReviewRequest.reviewed_by == user_id)
    )
    return int(db.execute(stmt).scalar_one())


def create(
    db: Session,
    *,
    attendance_id: int,
    student_id: int,
    message: str,
) -> ReviewRequest:
    review = ReviewRequest(
        attendance_id=attendance_id,
        student_id=student_id,
        message=message.strip(),
        status=ReviewStatus.PENDING,
    )
    db.add(review)
    db.commit()
    return get_by_id(db, review.id)  # type: ignore[return-value]


def resolve(
    db: Session,
    review: ReviewRequest,
    *,
    status: ReviewStatus,
    admin_response: str,
    reviewed_by: int,
    commit: bool = True,
) -> ReviewRequest:
    review.status = status
    review.admin_response = admin_response.strip()
    review.reviewed_by = reviewed_by
    review.resolved_at = utc_now()
    if commit:
        db.commit()
        return get_by_id(db, review.id)  # type: ignore[return-value]
    return review
