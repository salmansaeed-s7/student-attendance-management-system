"""Attendance review request workflow business logic."""

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.attendance import AttendanceStatus
from app.models.review_request import ReviewRequest, ReviewStatus
from app.models.user import User
from app.repositories import attendance_repo, review_request_repo
from app.schemas.review_request import ReviewRequestOut
from app.services.exceptions import ConflictError, ForbiddenError, NotFoundError


def serialize_review(review: ReviewRequest) -> ReviewRequestOut:
    record = review.attendance_record
    course = record.course
    return ReviewRequestOut(
        id=review.id,
        attendance_id=review.attendance_id,
        student_id=review.student_id,
        student_name=review.student.full_name,
        student_email=review.student.email,
        course_id=course.id,
        course_code=course.code,
        course_title=course.title,
        attendance_date=record.date,
        current_attendance_status=record.status,
        message=review.message,
        status=review.status,
        admin_response=review.admin_response,
        reviewed_by=review.reviewed_by,
        reviewed_by_name=review.reviewer.full_name if review.reviewer else None,
        created_at=review.created_at,
        resolved_at=review.resolved_at,
    )


def list_student_reviews(db: Session, student_user: User) -> list[ReviewRequestOut]:
    reviews = review_request_repo.list_by_student(db, student_user.id)
    return [serialize_review(r) for r in reviews]


def submit_review_request(
    db: Session,
    *,
    student_user: User,
    attendance_id: int,
    message: str,
) -> ReviewRequestOut:
    record = attendance_repo.get_by_id(db, attendance_id)
    if record is None:
        raise NotFoundError(f"Attendance record with id {attendance_id} not found.")
    if record.student_id != student_user.id:
        raise ForbiddenError("You can only submit review requests for your own attendance records.")

    existing_pending = review_request_repo.get_pending_by_attendance_id(db, attendance_id)
    if existing_pending is not None:
        raise ConflictError(
            "A pending review request already exists for this attendance record."
        )

    try:
        review = review_request_repo.create(
            db,
            attendance_id=attendance_id,
            student_id=student_user.id,
            message=message,
        )
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError(
            "A pending review request already exists for this attendance record."
        ) from exc

    return serialize_review(review)


def list_admin_reviews(
    db: Session,
    *,
    status: ReviewStatus | None = None,
) -> list[ReviewRequestOut]:
    reviews = review_request_repo.list_all(db, status=status)
    return [serialize_review(r) for r in reviews]


def approve_review_request(
    db: Session,
    *,
    admin_user: User,
    review_id: int,
    corrected_status: AttendanceStatus,
    admin_response: str,
) -> ReviewRequestOut:
    review = review_request_repo.get_by_id(db, review_id)
    if review is None:
        raise NotFoundError(f"Review request with id {review_id} not found.")
    if review.status != ReviewStatus.PENDING:
        raise ConflictError("This review request has already been resolved.")

    # Atomically update linked attendance record and resolve review request
    attendance_repo.update_status(
        db,
        review.attendance_record,
        status=corrected_status,
        marked_by=admin_user.id,
        commit=False,
    )
    review_request_repo.resolve(
        db,
        review,
        status=ReviewStatus.APPROVED,
        admin_response=admin_response,
        reviewed_by=admin_user.id,
        commit=False,
    )
    db.commit()

    refreshed = review_request_repo.get_by_id(db, review.id)
    return serialize_review(refreshed)  # type: ignore[arg-type]


def reject_review_request(
    db: Session,
    *,
    admin_user: User,
    review_id: int,
    admin_response: str,
) -> ReviewRequestOut:
    review = review_request_repo.get_by_id(db, review_id)
    if review is None:
        raise NotFoundError(f"Review request with id {review_id} not found.")
    if review.status != ReviewStatus.PENDING:
        raise ConflictError("This review request has already been resolved.")

    resolved = review_request_repo.resolve(
        db,
        review,
        status=ReviewStatus.REJECTED,
        admin_response=admin_response,
        reviewed_by=admin_user.id,
        commit=True,
    )
    return serialize_review(resolved)
