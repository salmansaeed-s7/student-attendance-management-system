"""Course and enrollment business logic."""

from sqlalchemy.orm import Session

from app.models.course import Course
from app.models.enrollment import Enrollment
from app.models.user import UserRole
from app.repositories import course_repo, enrollment_repo, user_repo
from app.schemas.course import CourseCreate, CourseOut, CourseUpdate
from app.schemas.enrollment import EnrollmentCreate, EnrollmentOut
from app.services.exceptions import ConflictError, NotFoundError, ValidationError


def _serialize_course(course: Course) -> CourseOut:
    return CourseOut(
        id=course.id,
        code=course.code,
        title=course.title,
        staff_id=course.staff_id,
        staff_name=course.staff.full_name,
        enrolled_count=len(course.enrollments),
    )


def _serialize_enrollment(enrollment: Enrollment) -> EnrollmentOut:
    return EnrollmentOut(
        id=enrollment.id,
        student_id=enrollment.student_id,
        student_name=enrollment.student.full_name,
        student_email=enrollment.student.email,
        course_id=enrollment.course_id,
        course_code=enrollment.course.code,
        course_title=enrollment.course.title,
    )


def _validate_staff_user(db: Session, staff_id: int) -> None:
    staff = user_repo.get_by_id(db, staff_id)
    if staff is None:
        raise NotFoundError(f"Staff user with id {staff_id} not found.")
    if staff.role != UserRole.STAFF:
        raise ValidationError("Courses can only be assigned to users with the staff role.")


def list_courses(db: Session) -> list[CourseOut]:
    return [_serialize_course(course) for course in course_repo.list_all(db)]


def list_staff_courses(db: Session, staff_id: int) -> list[CourseOut]:
    return [_serialize_course(course) for course in course_repo.list_by_staff(db, staff_id)]


def create_course(db: Session, payload: CourseCreate) -> CourseOut:
    if course_repo.get_by_code(db, payload.code) is not None:
        raise ConflictError(f"Course code '{payload.code.strip().upper()}' already exists.")
    _validate_staff_user(db, payload.staff_id)
    course = course_repo.create(
        db,
        code=payload.code,
        title=payload.title,
        staff_id=payload.staff_id,
    )
    return CourseOut(
        id=course.id,
        code=course.code,
        title=course.title,
        staff_id=course.staff_id,
        staff_name=course.staff.full_name,
        enrolled_count=0,
    )


def update_course(db: Session, *, course_id: int, payload: CourseUpdate) -> CourseOut:
    course = course_repo.get_by_id(db, course_id)
    if course is None:
        raise NotFoundError(f"Course with id {course_id} not found.")

    if payload.code is not None:
        existing = course_repo.get_by_code(db, payload.code)
        if existing is not None and existing.id != course.id:
            raise ConflictError(f"Course code '{payload.code.strip().upper()}' already exists.")

    if payload.staff_id is not None:
        _validate_staff_user(db, payload.staff_id)

    updated = course_repo.update(
        db,
        course,
        code=payload.code,
        title=payload.title,
        staff_id=payload.staff_id,
    )
    enrolled_count = len(enrollment_repo.list_students_in_course(db, updated.id))
    return CourseOut(
        id=updated.id,
        code=updated.code,
        title=updated.title,
        staff_id=updated.staff_id,
        staff_name=updated.staff.full_name,
        enrolled_count=enrolled_count,
    )


def delete_course(db: Session, course_id: int) -> None:
    course = course_repo.get_by_id(db, course_id)
    if course is None:
        raise NotFoundError(f"Course with id {course_id} not found.")
    course_repo.delete(db, course)


def list_enrollments(
    db: Session,
    *,
    course_id: int | None = None,
    student_id: int | None = None,
) -> list[EnrollmentOut]:
    enrollments = enrollment_repo.list_all(db, course_id=course_id, student_id=student_id)
    return [_serialize_enrollment(e) for e in enrollments]


def create_enrollment(db: Session, payload: EnrollmentCreate) -> EnrollmentOut:
    student = user_repo.get_by_id(db, payload.student_id)
    if student is None:
        raise NotFoundError(f"Student with id {payload.student_id} not found.")
    if student.role != UserRole.STUDENT:
        raise ValidationError("Only users with the student role can be enrolled in courses.")

    course = course_repo.get_by_id(db, payload.course_id)
    if course is None:
        raise NotFoundError(f"Course with id {payload.course_id} not found.")

    if enrollment_repo.get_by_student_and_course(db, payload.student_id, payload.course_id):
        raise ConflictError("Student is already enrolled in this course.")

    enrollment = enrollment_repo.create(
        db,
        student_id=payload.student_id,
        course_id=payload.course_id,
    )
    return _serialize_enrollment(enrollment)


def delete_enrollment(db: Session, enrollment_id: int) -> None:
    enrollment = enrollment_repo.get_by_id(db, enrollment_id)
    if enrollment is None:
        raise NotFoundError(f"Enrollment with id {enrollment_id} not found.")
    enrollment_repo.delete(db, enrollment)
