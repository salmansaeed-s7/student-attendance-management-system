"""User ORM model and role enumeration."""

from datetime import datetime, timezone
import enum

from sqlalchemy import DateTime, Enum as SAEnum, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utc_now() -> datetime:
    """Return current UTC timestamp (naive for consistent SQLite storage)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class UserRole(str, enum.Enum):
    ADMIN = "admin"
    STAFF = "staff"
    STUDENT = "student"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(
        SAEnum(
            UserRole,
            name="user_role_enum",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        ),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)

    taught_courses = relationship(
        "Course",
        back_populates="staff",
        foreign_keys="Course.staff_id",
    )
    enrollments = relationship(
        "Enrollment",
        back_populates="student",
        foreign_keys="Enrollment.student_id",
    )
    attendance_records = relationship(
        "AttendanceRecord",
        back_populates="student",
        foreign_keys="AttendanceRecord.student_id",
    )
    marked_attendance = relationship(
        "AttendanceRecord",
        back_populates="marker",
        foreign_keys="AttendanceRecord.marked_by",
    )
    submitted_reviews = relationship(
        "ReviewRequest",
        back_populates="student",
        foreign_keys="ReviewRequest.student_id",
    )
    resolved_reviews = relationship(
        "ReviewRequest",
        back_populates="reviewer",
        foreign_keys="ReviewRequest.reviewed_by",
    )
