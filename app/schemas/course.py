"""Course schemas."""

from pydantic import BaseModel, Field


class CourseCreate(BaseModel):
    code: str = Field(min_length=2, max_length=30)
    title: str = Field(min_length=2, max_length=150)
    staff_id: int = Field(gt=0)


class CourseUpdate(BaseModel):
    code: str | None = Field(default=None, min_length=2, max_length=30)
    title: str | None = Field(default=None, min_length=2, max_length=150)
    staff_id: int | None = Field(default=None, gt=0)


class CourseOut(BaseModel):
    id: int
    code: str
    title: str
    staff_id: int
    staff_name: str
    enrolled_count: int = 0


class CourseSummaryOut(BaseModel):
    course_id: int
    code: str
    title: str
    staff_name: str
    enrolled_count: int
    total_records: int
    countable_records: int
    present_count: int
    absent_count: int
    late_count: int
    excused_count: int
    attendance_rate: float | None
    below_threshold: bool
