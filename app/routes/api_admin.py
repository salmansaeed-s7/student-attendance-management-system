"""Admin-only JSON REST API routes."""

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.auth import require_api_roles
from app.database import get_db
from app.models.review_request import ReviewStatus
from app.models.user import User, UserRole
from app.routes import raise_http_error
from app.schemas.attendance import AttendanceOut, AttendanceUpdate, OverviewStats
from app.schemas.course import CourseCreate, CourseOut, CourseSummaryOut, CourseUpdate
from app.schemas.enrollment import EnrollmentCreate, EnrollmentOut
from app.schemas.review_request import (
    ReviewRequestApprove,
    ReviewRequestOut,
    ReviewRequestReject,
)
from app.schemas.user import UserCreate, UserOut, UserUpdate
from app.services import attendance_service, course_service, review_service, user_service
from app.services.exceptions import ServiceError

router = APIRouter(prefix="/api/admin", tags=["admin"])
require_admin = require_api_roles(UserRole.ADMIN)


@router.get("/stats", response_model=OverviewStats)
def get_stats(
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> OverviewStats:
    return attendance_service.get_overview_stats(db)


@router.get("/course-summaries", response_model=list[CourseSummaryOut])
def get_course_summaries(
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[CourseSummaryOut]:
    return attendance_service.get_all_course_summaries(db)


# --- Users ---


@router.get("/users", response_model=list[UserOut])
def list_users(
    role: UserRole | None = Query(default=None),
    search: str | None = Query(default=None),
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[UserOut]:
    users = user_service.list_users(db, role=role, search=search)
    return [UserOut.model_validate(u) for u in users]


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> UserOut:
    try:
        user = user_service.create_user(db, payload)
        return UserOut.model_validate(user)
    except ServiceError as exc:
        raise_http_error(exc)


@router.put("/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: int,
    payload: UserUpdate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> UserOut:
    try:
        user = user_service.update_user(
            db,
            user_id=user_id,
            payload=payload,
            acting_admin_id=admin.id,
        )
        return UserOut.model_validate(user)
    except ServiceError as exc:
        raise_http_error(exc)


@router.delete("/users/{user_id}")
def delete_user(
    user_id: int,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    try:
        user_service.delete_user(db, user_id=user_id, acting_admin_id=admin.id)
        return {"message": "User deleted successfully."}
    except ServiceError as exc:
        raise_http_error(exc)


# --- Courses ---


@router.get("/courses", response_model=list[CourseOut])
def list_courses(
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[CourseOut]:
    return course_service.list_courses(db)


@router.post("/courses", response_model=CourseOut, status_code=status.HTTP_201_CREATED)
def create_course(
    payload: CourseCreate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> CourseOut:
    try:
        return course_service.create_course(db, payload)
    except ServiceError as exc:
        raise_http_error(exc)


@router.put("/courses/{course_id}", response_model=CourseOut)
def update_course(
    course_id: int,
    payload: CourseUpdate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> CourseOut:
    try:
        return course_service.update_course(db, course_id=course_id, payload=payload)
    except ServiceError as exc:
        raise_http_error(exc)


@router.delete("/courses/{course_id}")
def delete_course(
    course_id: int,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    try:
        course_service.delete_course(db, course_id)
        return {"message": "Course deleted successfully."}
    except ServiceError as exc:
        raise_http_error(exc)


# --- Enrollments ---


@router.get("/enrollments", response_model=list[EnrollmentOut])
def list_enrollments(
    course_id: int | None = Query(default=None),
    student_id: int | None = Query(default=None),
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[EnrollmentOut]:
    return course_service.list_enrollments(db, course_id=course_id, student_id=student_id)


@router.post("/enrollments", response_model=EnrollmentOut, status_code=status.HTTP_201_CREATED)
def create_enrollment(
    payload: EnrollmentCreate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> EnrollmentOut:
    try:
        return course_service.create_enrollment(db, payload)
    except ServiceError as exc:
        raise_http_error(exc)


@router.delete("/enrollments/{enrollment_id}")
def delete_enrollment(
    enrollment_id: int,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    try:
        course_service.delete_enrollment(db, enrollment_id)
        return {"message": "Enrollment removed successfully."}
    except ServiceError as exc:
        raise_http_error(exc)


# --- Attendance ---


@router.get("/attendance", response_model=list[AttendanceOut])
def list_attendance(
    course_id: int | None = Query(default=None),
    student_id: int | None = Query(default=None),
    date: str | None = Query(default=None),
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[AttendanceOut]:
    return attendance_service.list_admin_attendance(
        db,
        course_id=course_id,
        student_id=student_id,
        date=date,
    )


@router.put("/attendance/{record_id}", response_model=AttendanceOut)
def update_attendance(
    record_id: int,
    payload: AttendanceUpdate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AttendanceOut:
    try:
        return attendance_service.admin_update_attendance(
            db,
            record_id=record_id,
            status=payload.status,
            admin_user=admin,
        )
    except ServiceError as exc:
        raise_http_error(exc)


# --- Review Requests ---


@router.get("/reviews", response_model=list[ReviewRequestOut])
def list_reviews(
    review_status: ReviewStatus | None = Query(default=None, alias="status"),
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[ReviewRequestOut]:
    return review_service.list_admin_reviews(db, status=review_status)


@router.post("/reviews/{review_id}/approve", response_model=ReviewRequestOut)
def approve_review(
    review_id: int,
    payload: ReviewRequestApprove,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ReviewRequestOut:
    try:
        return review_service.approve_review_request(
            db,
            admin_user=admin,
            review_id=review_id,
            corrected_status=payload.corrected_status,
            admin_response=payload.admin_response,
        )
    except ServiceError as exc:
        raise_http_error(exc)


@router.post("/reviews/{review_id}/reject", response_model=ReviewRequestOut)
def reject_review(
    review_id: int,
    payload: ReviewRequestReject,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ReviewRequestOut:
    try:
        return review_service.reject_review_request(
            db,
            admin_user=admin,
            review_id=review_id,
            admin_response=payload.admin_response,
        )
    except ServiceError as exc:
        raise_http_error(exc)
