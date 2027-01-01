"""Attendance and dashboard summary schemas."""

from datetime import datetime
import re

from pydantic import BaseModel, Field, field_validator

from app.models.attendance import AttendanceStatus

DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class AttendanceBulkItem(BaseModel):
    student_id: int = Field(gt=0)
    status: AttendanceStatus


class AttendanceBulkSave(BaseModel):
    course_id: int = Field(gt=0)
    date: str
    entries: list[AttendanceBulkItem] = Field(min_length=1)

    @field_validator("date")
    @classmethod
    def validate_date(cls, value: str) -> str:
        if not DATE_PATTERN.match(value):
            raise ValueError("Date must be in YYYY-MM-DD format")
        # Validate calendar date
        datetime.strptime(value, "%Y-%m-%d")
        return value


class AttendanceUpdate(BaseModel):
    status: AttendanceStatus


class AttendanceOut(BaseModel):
    id: int
    course_id: int
    course_code: str
    course_title: str
    student_id: int
    student_name: str
    student_email: str
    date: str
    status: AttendanceStatus
    marked_by: int
    marked_by_name: str
    updated_at: datetime
    has_pending_review: bool = False
    latest_review_status: str | None = None


class RosterEntryOut(BaseModel):
    student_id: int
    student_name: str
    student_email: str
    attendance_id: int | None = None
    status: AttendanceStatus | None = None
    updated_at: datetime | None = None


class StudentCourseSummary(BaseModel):
    course_id: int
    code: str
    title: str
    staff_name: str
    total_records: int
    countable_records: int
    present_count: int
    absent_count: int
    late_count: int
    excused_count: int
    attendance_rate: float | None
    below_threshold: bool


class OverviewStats(BaseModel):
    total_users: int
    total_admins: int
    total_staff: int
    total_students: int
    total_courses: int
    overall_attendance_rate: float | None
    pending_review_requests: int
    total_attendance_records: int
