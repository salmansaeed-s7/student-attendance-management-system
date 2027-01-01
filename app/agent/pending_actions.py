"""Thread-safe Human-in-the-Loop (HITL) store for proposed agent write actions."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
import threading
from typing import Any
import uuid

from app.models.user import User, UserRole, utc_now
from app.services.exceptions import ConflictError, ForbiddenError, NotFoundError

DEFAULT_TTL_MINUTES = 10


@dataclass
class PendingAction:
    action_id: str
    user_id: int
    user_role: UserRole
    action_type: str
    summary: str
    payload: dict[str, Any]
    created_at: datetime = field(default_factory=utc_now)
    expires_at: datetime = field(default_factory=lambda: utc_now() + timedelta(minutes=DEFAULT_TTL_MINUTES))
    status: str = "pending"

    def is_expired(self) -> bool:
        return utc_now() >= self.expires_at

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "action_id": self.action_id,
            "action_type": self.action_type,
            "summary": self.summary,
            "payload": self.payload,
            "status": self.status,
            "created_at": self.created_at.isoformat(),
            "expires_at": self.expires_at.isoformat(),
        }


class PendingActionStore:
    """In-memory store enforcing ownership, role match, expiry, and single-use confirmation."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._actions: dict[str, PendingAction] = {}

    def create(
        self,
        *,
        user: User,
        action_type: str,
        summary: str,
        payload: dict[str, Any],
        ttl_minutes: int = DEFAULT_TTL_MINUTES,
    ) -> PendingAction:
        now = utc_now()
        action = PendingAction(
            action_id=str(uuid.uuid4()),
            user_id=user.id,
            user_role=user.role,
            action_type=action_type,
            summary=summary,
            payload=payload,
            created_at=now,
            expires_at=now + timedelta(minutes=ttl_minutes),
            status="pending",
        )
        with self._lock:
            self._prune_old_locked(now)
            self._actions[action.action_id] = action
        return action

    def _get_owned_locked(self, action_id: str, user: User) -> PendingAction:
        action = self._actions.get(action_id)
        if action is None:
            raise NotFoundError("Pending action not found or has expired.")
        if action.user_id != user.id or action.user_role != user.role:
            raise ForbiddenError("You are not authorized to act on another user's pending action.")
        if action.status == "pending" and action.is_expired():
            action.status = "expired"
        return action

    def claim_for_confirmation(self, action_id: str, user: User) -> PendingAction:
        """Validate ownership and pending state, returning the action before DB execution."""
        with self._lock:
            action = self._get_owned_locked(action_id, user)
            if action.status == "expired":
                raise ConflictError("This pending action has expired. Please propose it again.")
            if action.status != "pending":
                raise ConflictError(f"This action has already been {action.status}.")
            return action

    def mark_confirmed(self, action_id: str, user: User) -> PendingAction:
        with self._lock:
            action = self._get_owned_locked(action_id, user)
            action.status = "confirmed"
            return action

    def mark_cancelled(self, action_id: str, user: User) -> PendingAction:
        with self._lock:
            action = self._get_owned_locked(action_id, user)
            if action.status == "expired":
                raise ConflictError("This pending action has already expired.")
            if action.status != "pending":
                raise ConflictError(f"This action has already been {action.status}.")
            action.status = "cancelled"
            return action

    def get_by_id(self, action_id: str) -> PendingAction | None:
        with self._lock:
            return self._actions.get(action_id)

    def clear(self) -> None:
        with self._lock:
            self._actions.clear()

    def _prune_old_locked(self, now: datetime) -> None:
        cutoff = now - timedelta(hours=1)
        expired_keys = [
            key
            for key, act in self._actions.items()
            if act.expires_at < cutoff
        ]
        for key in expired_keys:
            self._actions.pop(key, None)


pending_action_store = PendingActionStore()
