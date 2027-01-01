"""FastAPI application entrypoint for the Student Attendance Management System."""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.auth import WebRedirectToLogin, dashboard_path_for_role, get_optional_user
from app.database import Base, SessionLocal, engine, get_db
from app.models import *  # noqa: F401, F403 — ensure all models are registered before create_all
from app.routes import api_admin, api_agent, api_auth, api_staff, api_student, web
from app.seed import seed_database

APP_DIR = Path(__file__).resolve().parent
STATIC_DIR = APP_DIR / "static"
TEMPLATES_DIR = APP_DIR / "templates"

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Initialize SQLite tables and run idempotent auto-seed on startup."""
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_database(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title="Student Attendance Management System (SAMS)",
    description="Offline-first layered FastAPI + SQLite attendance management application.",
    version="1.0.0",
    lifespan=lifespan,
)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

app.include_router(web.router)
app.include_router(api_auth.router)
app.include_router(api_admin.router)
app.include_router(api_staff.router)
app.include_router(api_student.router)
app.include_router(api_agent.router)


@app.exception_handler(WebRedirectToLogin)
async def handle_web_redirect_to_login(_: Request, __: WebRedirectToLogin):
    return RedirectResponse(url="/login", status_code=303)


@app.exception_handler(StarletteHTTPException)
async def handle_http_exception(request: Request, exc: StarletteHTTPException):
    if request.url.path.startswith("/api/"):
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    db_provider = app.dependency_overrides.get(get_db, get_db)
    db_gen = db_provider()
    db = next(db_gen)
    try:
        current_user = get_optional_user(request, db)
    finally:
        try:
            next(db_gen)
        except StopIteration:
            pass

    dashboard_url = (
        dashboard_path_for_role(current_user.role) if current_user is not None else "/login"
    )
    return templates.TemplateResponse(
        request,
        "error.html",
        {
            "current_user": current_user,
            "status_code": exc.status_code,
            "detail": exc.detail or "An unexpected error occurred.",
            "dashboard_url": dashboard_url,
        },
        status_code=exc.status_code,
    )
