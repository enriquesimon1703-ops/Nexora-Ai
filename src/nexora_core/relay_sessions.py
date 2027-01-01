"""Process-local session lifecycle registry for a future authenticated adapter.

This registry does not perform a handshake or authenticate devices. The method
register_verified_session must only be called by a separately reviewed adapter
after cryptographic peer authentication and desktop approval have succeeded.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone

from .relay_envelope import _OPAQUE_ID

@dataclass(frozen=True)
class RelaySession:
    session_id: str
    device_a: str
    device_b: str
    expires_at: datetime
    status: str = "active"

    def includes_pair(self, sender: str, recipient: str) -> bool:
        return (sender == self.device_a and recipient == self.device_b) or (
            sender == self.device_b and recipient == self.device_a
        )


class SessionError(ValueError):
    """Raised when a relay session is missing, expired, or revoked."""


class InMemoryRelaySessionRegistry:
    """Volatile registry; not durable and not an authentication mechanism."""

    def __init__(self) -> None:
        self._sessions: dict[str, RelaySession] = {}

    @staticmethod
    def _now(now: datetime | None) -> datetime:
        value = now or datetime.now(timezone.utc)
        if value.tzinfo is None or value.utcoffset() is None:
            raise SessionError("Session clock must be timezone-aware.")
        return value.astimezone(timezone.utc)

    def register_verified_session(
        self,
        *,
        session_id: str,
        device_a: str,
        device_b: str,
        expires_at: datetime,
        now: datetime | None = None,
    ) -> RelaySession:
        """Register only after an external reviewed handshake and approval."""
        current = self._now(now)
        if not isinstance(session_id, str) or not _OPAQUE_ID.fullmatch(session_id):
            raise SessionError("Invalid session ID.")
        if not isinstance(device_a, str) or not _OPAQUE_ID.fullmatch(device_a):
            raise SessionError("Invalid first device ID.")
        if not isinstance(device_b, str) or not _OPAQUE_ID.fullmatch(device_b):
            raise SessionError("Invalid second device ID.")
        if device_a == device_b:
            raise SessionError("A session requires two distinct devices.")
        if not isinstance(expires_at, datetime) or expires_at.tzinfo is None or expires_at.utcoffset() is None:
            raise SessionError("Session expiry must be timezone-aware.")
        expiry = expires_at.astimezone(timezone.utc)
        if expiry <= current:
            raise SessionError("Session expiry must be in the future.")
        if session_id in self._sessions:
            raise SessionError("Session IDs are single-use and cannot be re-registered.")
        session = RelaySession(session_id, device_a, device_b, expiry)
        self._sessions[session_id] = session
        return session

    def get_active(self, session_id: str, *, now: datetime | None = None) -> RelaySession:
        current = self._now(now)
        session = self._sessions.get(session_id)
        if session is None or session.status != "active":
            raise SessionError("Session is unknown or revoked.")
        if session.expires_at <= current:
            self._sessions[session_id] = RelaySession(
                session.session_id, session.device_a, session.device_b,
                session.expires_at, "expired"
            )
            raise SessionError("Session has expired.")
        return session

    def revoke(self, session_id: str) -> bool:
        session = self._sessions.get(session_id)
        if session is None or session.status != "active":
            return False
        self._sessions[session_id] = RelaySession(
            session.session_id, session.device_a, session.device_b,
            session.expires_at, "revoked"
        )
        return True

    def status(self, session_id: str) -> str:
        session = self._sessions.get(session_id)
        return session.status if session else "unknown"
