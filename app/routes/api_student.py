"""Student-only JSON REST API routes."""

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.auth import require_api_roles
from app.database import get_db
from app.models.user import User, UserRole
from app.routes import raise_http_error
from app.schemas.attendance import AttendanceOut
from app.schemas.review_request import ReviewRequestCreate, ReviewRequestOut
from app.services import attendance_service, review_service
from app.services.exceptions import ServiceError

router = APIRouter(prefix="/api/student", tags=["student"])
require_student = require_api_roles(UserRole.STUDENT)


@router.get("/dashboard")
def get_dashboard(
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
) -> dict:
    return attendance_service.get_student_dashboard(db, student)


@router.get("/attendance", response_model=list[AttendanceOut])
def list_attendance_history(
    course_id: int | None = Query(default=None),
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
) -> list[AttendanceOut]:
    try:
        return attendance_service.list_student_attendance(
            db,
            student_user=student,
            course_id=course_id,
        )
    except ServiceError as exc:
        raise_http_error(exc)


@router.get("/reviews", response_model=list[ReviewRequestOut])
def list_my_reviews(
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
) -> list[ReviewRequestOut]:
    return review_service.list_student_reviews(db, student)


@router.post("/reviews", response_model=ReviewRequestOut, status_code=status.HTTP_201_CREATED)
def submit_review(
    payload: ReviewRequestCreate,
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
) -> ReviewRequestOut:
    try:
        return review_service.submit_review_request(
            db,
            student_user=student,
            attendance_id=payload.attendance_id,
            message=payload.message,
        )
    except ServiceError as exc:
        raise_http_error(exc)
