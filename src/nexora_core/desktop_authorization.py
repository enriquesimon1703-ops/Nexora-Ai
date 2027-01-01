"""Desktop-side, one-shot authorization gate for future authenticated requests.

This module does not authenticate peers, perform cryptography, execute operations,
or expose an API. Only a trusted desktop UI may call approve(). A future reviewed
adapter must authenticate/decrypt a request before calling request_operation().
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal

from .relay_sessions import InMemoryRelaySessionRegistry, SessionError
from .storage import ConversationStore

_ALLOWED_PERMISSION = "chat:read_write"
_OPAQUE_ID = re.compile(r"^[A-Za-z0-9_-]{16,128}$")
MAX_PENDING_APPROVALS = 128
APPROVAL_TTL = timedelta(seconds=60)


class AuthorizationError(ValueError):
    """Raised when a desktop authorization request is invalid or denied."""


@dataclass
class PendingApproval:
    request_id: str
    device_id: str
    session_id: str
    permission: str
    expires_at: datetime
    status: Literal["pending", "approved", "rejected"] = "pending"


class DesktopAuthorizationGate:
    """Fail-closed, process-local approval gate; never executes the requested action."""

    def __init__(
        self,
        store: ConversationStore,
        sessions: InMemoryRelaySessionRegistry,
        *,
        max_pending: int = MAX_PENDING_APPROVALS,
        approval_ttl: timedelta = APPROVAL_TTL,
    ) -> None:
        if type(max_pending) is not int or not 1 <= max_pending <= MAX_PENDING_APPROVALS:
            raise ValueError("Invalid pending approval limit.")
        if not isinstance(approval_ttl, timedelta) or not timedelta(seconds=1) <= approval_ttl <= timedelta(seconds=60):
            raise ValueError("Approval lifetime must be between 1 and 60 seconds.")
        self._store = store
        self._sessions = sessions
        self._max_pending = max_pending
        self._approval_ttl = approval_ttl
        self._pending: dict[str, PendingApproval] = {}

    @staticmethod
    def _now(now: datetime | None) -> datetime:
        value = now or datetime.now(timezone.utc)
        if value.tzinfo is None or value.utcoffset() is None:
            raise AuthorizationError("Authorization clock must be timezone-aware.")
        return value.astimezone(timezone.utc)

    def _validate_context(self, device_id: str, session_id: str, permission: str,
                          now: datetime) -> None:
        if permission != _ALLOWED_PERMISSION:
            raise AuthorizationError("Permission is not available.")
        if not isinstance(device_id, str) or not isinstance(session_id, str) or not _OPAQUE_ID.fullmatch(session_id):
            raise AuthorizationError("Invalid device or session identity.")
        if not self._store.paired_device_allows(device_id, permission):
            raise AuthorizationError("Device is unknown, revoked, or lacks permission.")
        try:
            session = self._sessions.get_active(session_id, now=now)
        except SessionError:
            raise AuthorizationError("Session is unknown, expired, or revoked.") from None
        if device_id not in (session.device_a, session.device_b):
            raise AuthorizationError("Device is not part of this session.")

    def request_operation(self, *, device_id: str, session_id: str,
                          permission: str, now: datetime | None = None) -> dict:
        """Queue metadata for desktop approval after an adapter authenticates the peer."""
        current = self._now(now)
        self._validate_context(device_id, session_id, permission, current)
        self._expire(current)
        if len(self._pending) >= self._max_pending:
            raise AuthorizationError("Desktop approval queue is full.")
        request_id = str(uuid.uuid4())
        item = PendingApproval(
            request_id=request_id,
            device_id=device_id,
            session_id=session_id,
            permission=permission,
            expires_at=current + self._approval_ttl,
        )
        self._pending[request_id] = item
        return {
            "request_id": request_id,
            "device_id": device_id,
            "permission": permission,
            "status": item.status,
            "expires_at": item.expires_at.isoformat(),
        }

    def approve(self, request_id: str, *, approved: bool,
                now: datetime | None = None) -> bool:
        """Record a local user's explicit desktop decision; no remote approval path."""
        current = self._now(now)
        if not isinstance(request_id, str) or not isinstance(approved, bool):
            raise AuthorizationError("Invalid approval decision.")
        item = self._pending.get(request_id)
        if item is None or item.status != "pending":
            return False
        if item.expires_at <= current:
            del self._pending[request_id]
            return False
        item.status = "approved" if approved else "rejected"
        return True

    def consume_approval(self, request_id: str, *, device_id: str,
                         session_id: str, permission: str,
                         now: datetime | None = None) -> dict:
        """Re-check all authority and consume an approval exactly once.

        The caller must still enforce operation-specific input validation and
        must not treat this decision as proof of peer authentication.
        """
        current = self._now(now)
        item = self._pending.get(request_id) if isinstance(request_id, str) else None
        if item is None:
            raise AuthorizationError("Approval is unknown or already consumed.")
        if item.expires_at <= current:
            del self._pending[request_id]
            raise AuthorizationError("Approval has expired.")
        if item.status != "approved":
            raise AuthorizationError("Operation has not been approved on the desktop.")
        if (item.device_id, item.session_id, item.permission) != (device_id, session_id, permission):
            raise AuthorizationError("Approval context does not match the request.")
        self._validate_context(device_id, session_id, permission, current)
        del self._pending[request_id]
        return {"authorized": True, "device_id": device_id,
                "permission": permission, "single_use": True}

    def _expire(self, now: datetime) -> None:
        expired = [key for key, item in self._pending.items() if item.expires_at <= now]
        for key in expired:
            del self._pending[key]

    @property
    def pending_count(self) -> int:
        return sum(item.status == "pending" for item in self._pending.values())
