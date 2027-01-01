"""Authentication JSON API routes."""

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.auth import (
    clear_session_cookie,
    dashboard_path_for_role,
    get_current_user_api,
    set_session_cookie,
)
from app.database import get_db
from app.models.user import User
from app.routes import raise_http_error
from app.schemas.auth import LoginRequest, UserSessionOut
from app.services import auth_service
from app.services.exceptions import ServiceError

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login")
def login(payload: LoginRequest, response: Response, db: Session = Depends(get_db)) -> dict:
    try:
        user = auth_service.authenticate_user(db, email=payload.email, password=payload.password)
    except ServiceError as exc:
        raise_http_error(exc)

    set_session_cookie(response, user.id)
    return {
        "user": UserSessionOut.model_validate(user).model_dump(),
        "redirect_url": dashboard_path_for_role(user.role),
    }


@router.post("/logout")
def logout(response: Response) -> dict:
    clear_session_cookie(response)
    return {"message": "Logged out successfully."}


@router.get("/me", response_model=UserSessionOut)
def me(current_user: User = Depends(get_current_user_api)) -> UserSessionOut:
    return UserSessionOut.model_validate(current_user)
