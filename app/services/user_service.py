"""User management business logic."""

from sqlalchemy.orm import Session

from app.auth import hash_password
from app.models.user import User, UserRole
from app.repositories import (
    attendance_repo,
    course_repo,
    enrollment_repo,
    review_request_repo,
    user_repo,
)
from app.schemas.user import UserCreate, UserUpdate
from app.services.exceptions import ConflictError, NotFoundError, ValidationError


def list_users(
    db: Session,
    *,
    role: UserRole | None = None,
    search: str | None = None,
) -> list[User]:
    return user_repo.list_all(db, role=role, search=search)


def get_user(db: Session, user_id: int) -> User:
    user = user_repo.get_by_id(db, user_id)
    if user is None:
        raise NotFoundError(f"User with id {user_id} not found.")
    return user


def create_user(db: Session, payload: UserCreate) -> User:
    existing = user_repo.get_by_email(db, payload.email)
    if existing is not None:
        raise ConflictError("An account with this email address already exists.")
    return user_repo.create(
        db,
        full_name=payload.full_name,
        email=payload.email,
        password_hash=hash_password(payload.password),
        role=payload.role,
    )


def update_user(db: Session, *, user_id: int, payload: UserUpdate, acting_admin_id: int) -> User:
    user = get_user(db, user_id)

    if payload.email is not None:
        normalized = payload.email.strip().lower()
        existing = user_repo.get_by_email(db, normalized)
        if existing is not None and existing.id != user.id:
            raise ConflictError("Another account already uses this email address.")

    if payload.role is not None and user.id == acting_admin_id and payload.role != UserRole.ADMIN:
        raise ValidationError("You cannot remove the admin role from your own active account.")

    if payload.role is not None and payload.role != user.role:
        if user.role == UserRole.STAFF and course_repo.count_by_staff(db, user.id) > 0:
            raise ConflictError(
                "Cannot change role: this staff member is still assigned to one or more courses."
            )
        if user.role == UserRole.STUDENT and enrollment_repo.count_by_student(db, user.id) > 0:
            raise ConflictError(
                "Cannot change role: this student is still enrolled in one or more courses."
            )

    new_hash = hash_password(payload.password) if payload.password else None
    return user_repo.update(
        db,
        user,
        full_name=payload.full_name,
        email=payload.email,
        password_hash=new_hash,
        role=payload.role,
    )


def delete_user(db: Session, *, user_id: int, acting_admin_id: int) -> None:
    if user_id == acting_admin_id:
        raise ValidationError("You cannot delete your own active account.")

    user = get_user(db, user_id)

    if course_repo.count_by_staff(db, user.id) > 0:
        raise ConflictError(
            "Cannot delete user: they are assigned as instructor to one or more courses. Reassign those courses first."
        )
    if enrollment_repo.count_by_student(db, user.id) > 0:
        raise ConflictError(
            "Cannot delete user: they are enrolled in one or more courses. Remove enrollments first."
        )
    if attendance_repo.count_for_user_references(db, user.id) > 0:
        raise ConflictError(
            "Cannot delete user: they are referenced by existing attendance records."
        )
    if review_request_repo.count_for_user_references(db, user.id) > 0:
        raise ConflictError(
            "Cannot delete user: they are referenced by existing review requests."
        )

    user_repo.delete(db, user)
