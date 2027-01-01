"""Jinja2 HTML page routes."""

from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.auth import (
    clear_session_cookie,
    dashboard_path_for_role,
    get_optional_user,
    require_web_roles,
)
from app.models.user import User, UserRole

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

router = APIRouter(tags=["web"])


@router.get("/", response_class=HTMLResponse)
def root(user: User | None = Depends(get_optional_user)):
    if user is None:
        return RedirectResponse(url="/login", status_code=303)
    return RedirectResponse(url=dashboard_path_for_role(user.role), status_code=303)


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request, user: User | None = Depends(get_optional_user)):
    if user is not None:
        return RedirectResponse(url=dashboard_path_for_role(user.role), status_code=303)
    return templates.TemplateResponse(request, "login.html", {"current_user": None})


@router.post("/logout")
def logout_web():
    response = RedirectResponse(url="/login", status_code=303)
    clear_session_cookie(response)
    return response


@router.get("/admin", response_class=HTMLResponse)
def admin_dashboard(
    request: Request,
    user: User = Depends(require_web_roles(UserRole.ADMIN)),
):
    return templates.TemplateResponse(request, "admin_dashboard.html", {"current_user": user})


@router.get("/staff", response_class=HTMLResponse)
def staff_dashboard(
    request: Request,
    user: User = Depends(require_web_roles(UserRole.STAFF)),
):
    return templates.TemplateResponse(request, "staff_dashboard.html", {"current_user": user})


@router.get("/student", response_class=HTMLResponse)
def student_dashboard(
    request: Request,
    user: User = Depends(require_web_roles(UserRole.STUDENT)),
):
    return templates.TemplateResponse(request, "student_dashboard.html", {"current_user": user})
