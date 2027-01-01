"""Staff-only JSON REST API routes."""

from datetime import datetime
import re

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.auth import require_api_roles
from app.database import get_db
from app.models.user import User, UserRole
from app.routes import raise_http_error
from app.schemas.attendance import AttendanceBulkSave, RosterEntryOut
from app.schemas.course import CourseSummaryOut
from app.services import attendance_service
from app.services.exceptions import ServiceError

router = APIRouter(prefix="/api/staff", tags=["staff"])
require_staff = require_api_roles(UserRole.STAFF)
DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@router.get("/courses", response_model=list[CourseSummaryOut])
def list_assigned_courses(
    staff: User = Depends(require_staff),
    db: Session = Depends(get_db),
) -> list[CourseSummaryOut]:
    return attendance_service.get_staff_course_summaries(db, staff)


@router.get("/courses/{course_id}/summary")
def get_course_summary(
    course_id: int,
    staff: User = Depends(require_staff),
    db: Session = Depends(get_db),
) -> dict:
    try:
        return attendance_service.get_staff_course_student_summary(
            db,
            staff_user=staff,
            course_id=course_id,
        )
    except ServiceError as exc:
        raise_http_error(exc)


@router.get("/courses/{course_id}/roster", response_model=list[RosterEntryOut])
def get_course_roster(
    course_id: int,
    date: str = Query(..., description="Date in YYYY-MM-DD format"),
    staff: User = Depends(require_staff),
    db: Session = Depends(get_db),
) -> list[RosterEntryOut]:
    if not DATE_PATTERN.match(date):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Date must be in YYYY-MM-DD format.",
        )
    try:
        datetime.strptime(date, "%Y-%m-%d")
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid calendar date.",
        ) from exc

    try:
        return attendance_service.get_staff_course_roster(
            db,
            staff_user=staff,
            course_id=course_id,
            date=date,
        )
    except ServiceError as exc:
        raise_http_error(exc)


@router.post("/attendance/bulk", response_model=list[RosterEntryOut])
def save_bulk_attendance(
    payload: AttendanceBulkSave,
    staff: User = Depends(require_staff),
    db: Session = Depends(get_db),
) -> list[RosterEntryOut]:
    try:
        return attendance_service.save_staff_bulk_attendance(
            db,
            staff_user=staff,
            payload=payload,
        )
    except ServiceError as exc:
        raise_http_error(exc)
