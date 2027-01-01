"""Password hashing, signed HTTP-only session cookies, and RBAC dependencies."""

import os
from pathlib import Path
import secrets
from typing import Callable

import bcrypt
from fastapi import Depends, HTTPException, Request, Response, status
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy.orm import Session

from app.database import BASE_DIR, get_db
from app.models.user import User, UserRole
from app.repositories import user_repo

SESSION_COOKIE_NAME = "sams_session"
SESSION_MAX_AGE_SECONDS = 8 * 60 * 60  # 8 hours
SECRET_KEY_PATH = Path(BASE_DIR) / ".secret_key"


class WebRedirectToLogin(Exception):
    """Raised when an unauthenticated browser requests a protected HTML page."""


def _load_secret_key() -> str:
    env_secret = os.getenv("SAMS_SECRET_KEY")
    if env_secret:
        return env_secret
    if SECRET_KEY_PATH.exists():
        stored = SECRET_KEY_PATH.read_text(encoding="utf-8").strip()
        if stored:
            return stored
    generated = secrets.token_urlsafe(48)
    SECRET_KEY_PATH.write_text(generated, encoding="utf-8")
    return generated


_serializer = URLSafeTimedSerializer(_load_secret_key(), salt="sams-auth-session")


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using bcrypt."""
    salt = bcrypt.gensalt()
    hashed = bcrypt.hashpw(plain_password.encode("utf-8"), salt)
    return hashed.decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash."""
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"),
            password_hash.encode("utf-8"),
        )
    except (ValueError, TypeError):
        return False


def create_session_token(user_id: int) -> str:
    return _serializer.dumps({"uid": user_id})


def parse_session_token(token: str) -> int | None:
    try:
        data = _serializer.loads(token, max_age=SESSION_MAX_AGE_SECONDS)
    except (BadSignature, SignatureExpired):
        return None
    uid = data.get("uid")
    return uid if isinstance(uid, int) else None


def set_session_cookie(response: Response, user_id: int) -> None:
    token = create_session_token(user_id)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=SESSION_MAX_AGE_SECONDS,
        httponly=True,
        samesite="lax",
        secure=False,  # Localhost HTTP only
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/", samesite="lax")


def get_optional_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        return None
    user_id = parse_session_token(token)
    if user_id is None:
        return None
    return user_repo.get_by_id(db, user_id)


def get_current_user_api(
    user: User | None = Depends(get_optional_user),
) -> User:
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    return user


def require_api_roles(*allowed_roles: UserRole) -> Callable[..., User]:
    """Dependency enforcing strict RBAC on JSON API routes (HTTP 403)."""

    def _dependency(user: User = Depends(get_current_user_api)) -> User:
        if user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to access this resource.",
            )
        return user

    return _dependency


def require_web_roles(*allowed_roles: UserRole) -> Callable[..., User]:
    """Dependency enforcing strict RBAC on Jinja2 HTML routes (redirect/403)."""

    def _dependency(user: User | None = Depends(get_optional_user)) -> User:
        if user is None:
            raise WebRedirectToLogin()
        if user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to view this page.",
            )
        return user

    return _dependency


def dashboard_path_for_role(role: UserRole) -> str:
    if role == UserRole.ADMIN:
        return "/admin"
    if role == UserRole.STAFF:
        return "/staff"
    return "/student"
