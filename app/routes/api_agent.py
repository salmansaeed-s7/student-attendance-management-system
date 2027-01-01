"""AI Agent JSON REST API routes with strict RBAC and HITL confirmation."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agent.orchestrator import agent
from app.auth import get_current_user_api, require_api_roles
from app.database import get_db
from app.models.user import User, UserRole
from app.routes import raise_http_error
from app.services.exceptions import ServiceError

router = APIRouter(prefix="/api/agent", tags=["agent"])
require_admin = require_api_roles(UserRole.ADMIN)


class AgentChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1000)


@router.get("/status")
def get_agent_status(current_user: User = Depends(get_current_user_api)) -> dict:
    return agent.get_status(current_user)


@router.post("/chat")
def agent_chat(
    payload: AgentChatRequest,
    current_user: User = Depends(get_current_user_api),
    db: Session = Depends(get_db),
) -> dict:
    try:
        return agent.chat(db, user=current_user, message=payload.message)
    except ServiceError as exc:
        raise_http_error(exc)


@router.post("/confirm/{action_id}")
def confirm_pending_action(
    action_id: str,
    current_user: User = Depends(get_current_user_api),
    db: Session = Depends(get_db),
) -> dict:
    try:
        return agent.confirm_action(db, user=current_user, action_id=action_id)
    except ServiceError as exc:
        raise_http_error(exc)


@router.post("/cancel/{action_id}")
def cancel_pending_action(
    action_id: str,
    current_user: User = Depends(get_current_user_api),
) -> dict:
    try:
        return agent.cancel_action(user=current_user, action_id=action_id)
    except ServiceError as exc:
        raise_http_error(exc)


@router.post("/triage/review/{review_id}")
def triage_review_request(
    review_id: int,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    try:
        return agent.triage_review(db, admin_user=admin_user, review_id=review_id)
    except ServiceError as exc:
        raise_http_error(exc)


@router.get("/at-risk")
def get_at_risk_alerts(
    current_user: User = Depends(get_current_user_api),
    db: Session = Depends(get_db),
) -> dict:
    try:
        return agent.get_at_risk(db, user=current_user)
    except ServiceError as exc:
        raise_http_error(exc)
