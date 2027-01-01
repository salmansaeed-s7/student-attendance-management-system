"""Authentication business logic."""

from sqlalchemy.orm import Session

from app.auth import verify_password
from app.models.user import User
from app.repositories import user_repo
from app.services.exceptions import UnauthorizedError


def authenticate_user(db: Session, *, email: str, password: str) -> User:
    user = user_repo.get_by_email(db, email)
    if user is None or not verify_password(password, user.password_hash):
        raise UnauthorizedError("Invalid email or password.")
    return user
