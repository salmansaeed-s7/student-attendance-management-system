"""Review request schemas."""

from datetime import datetime

from pydantic import BaseModel, Field

from app.models.attendance import AttendanceStatus
from app.models.review_request import ReviewStatus


class ReviewRequestCreate(BaseModel):
    attendance_id: int = Field(gt=0)
    message: str = Field(min_length=5, max_length=1000)


class ReviewRequestApprove(BaseModel):
    corrected_status: AttendanceStatus
    admin_response: str = Field(min_length=2, max_length=1000)


class ReviewRequestReject(BaseModel):
    admin_response: str = Field(min_length=2, max_length=1000)


class ReviewRequestOut(BaseModel):
    id: int
    attendance_id: int
    student_id: int
    student_name: str
    student_email: str
    course_id: int
    course_code: str
    course_title: str
    attendance_date: str
    current_attendance_status: AttendanceStatus
    message: str
    status: ReviewStatus
    admin_response: str | None
    reviewed_by: int | None
    reviewed_by_name: str | None
    created_at: datetime
    resolved_at: datetime | None
