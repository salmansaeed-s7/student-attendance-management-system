"""Enrollment schemas."""

from pydantic import BaseModel, Field


class EnrollmentCreate(BaseModel):
    student_id: int = Field(gt=0)
    course_id: int = Field(gt=0)


class EnrollmentOut(BaseModel):
    id: int
    student_id: int
    student_name: str
    student_email: str
    course_id: int
    course_code: str
    course_title: str
