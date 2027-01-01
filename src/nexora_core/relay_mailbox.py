"""Bounded in-memory mailbox for opaque messages in verified sessions.

Not a network service. A reviewed adapter must authenticate devices and complete
desktop approval before registering a session or calling enqueue().
"""
from __future__ import annotations

import json
from collections import deque
from datetime import datetime, timezone
from typing import Any, Mapping

from .relay_envelope import EnvelopeValidationError, validate_opaque_envelope
from .relay_sessions import InMemoryRelaySessionRegistry, SessionError

MAX_QUEUED_MESSAGES = 1000
MAX_QUEUED_BYTES = 10 * 1024 * 1024
MAX_TRACKED_SEQUENCES = 4096
MAX_RECENT_MESSAGE_IDS = 4096


class MailboxError(ValueError):
    """Raised when a mailbox operation violates its bounded queue policy."""


class InMemoryRelayMailbox:
    """Volatile ciphertext queue; never expose without a reviewed auth adapter."""

    def __init__(self, sessions: InMemoryRelaySessionRegistry) -> None:
        self.sessions = sessions
        self._messages: deque[tuple[dict[str, Any], int]] = deque()
        self._queued_bytes = 0
        self._recent_ids: deque[str] = deque()
        self._recent_id_set: set[str] = set()
        self._last_sequence: dict[tuple[str, str], int] = {}

    @staticmethod
    def _now(now: datetime | None) -> datetime:
        value = now or datetime.now(timezone.utc)
        if value.tzinfo is None or value.utcoffset() is None:
            raise MailboxError("Mailbox clock must be timezone-aware.")
        return value.astimezone(timezone.utc)

    @staticmethod
    def _size(envelope: Mapping[str, Any]) -> int:
        return len(json.dumps(dict(envelope), separators=(",", ":"), ensure_ascii=True).encode("utf-8"))

    def _purge_expired(self, now: datetime) -> None:
        kept: deque[tuple[dict[str, Any], int]] = deque()
        for item, size in self._messages:
            expiry = datetime.fromisoformat(item["expires_at"].replace("Z", "+00:00"))
            try:
                self.sessions.get_active(item["session_id"], now=now)
                session_active = True
            except SessionError:
                session_active = False
            if expiry > now and session_active:
                kept.append((item, size))
            else:
                self._queued_bytes -= size
        self._messages = kept

    def revoke_session(self, session_id: str) -> bool:
        """Revoke a session and immediately purge its queued messages."""
        changed = self.sessions.revoke(session_id)
        if changed:
            kept: deque[tuple[dict[str, Any], int]] = deque()
            for item, size in self._messages:
                if item["session_id"] == session_id:
                    self._queued_bytes -= size
                else:
                    kept.append((item, size))
            self._messages = kept
        return changed

    def enqueue(
        self,
        envelope: Mapping[str, Any],
        *,
        authenticated_sender_device_id: str,
        now: datetime | None = None,
    ) -> None:
        current = self._now(now)
        try:
            item = validate_opaque_envelope(envelope, now=current)
            session = self.sessions.get_active(item["session_id"], now=current)
        except (EnvelopeValidationError, SessionError) as exc:
            raise MailboxError(str(exc)) from None
        if authenticated_sender_device_id != item["sender_device_id"]:
            raise MailboxError("Authenticated sender does not match envelope sender.")
        if not session.includes_pair(item["sender_device_id"], item["recipient_device_id"]):
            raise MailboxError("Envelope devices do not match the registered session.")
        self._purge_expired(current)
        message_id = item["message_id"]
        if message_id in self._recent_id_set:
            raise MailboxError("Duplicate message ID.")
        sequence_key = (item["session_id"], item["sender_device_id"])
        previous = self._last_sequence.get(sequence_key, 0)
        if item["sequence"] <= previous:
            raise MailboxError("Replayed or out-of-order sequence.")
        if sequence_key not in self._last_sequence and len(self._last_sequence) >= MAX_TRACKED_SEQUENCES:
            raise MailboxError("Sequence tracking capacity reached.")
        size = self._size(item)
        if len(self._messages) >= MAX_QUEUED_MESSAGES or self._queued_bytes + size > MAX_QUEUED_BYTES:
            raise MailboxError("Mailbox capacity reached.")
        self._messages.append((item, size))
        self._queued_bytes += size
        self._recent_ids.append(message_id)
        self._recent_id_set.add(message_id)
        if len(self._recent_ids) > MAX_RECENT_MESSAGE_IDS:
            self._recent_id_set.discard(self._recent_ids.popleft())
        self._last_sequence[sequence_key] = item["sequence"]

    def receive(self, recipient_device_id: str, *, now: datetime | None = None) -> dict[str, Any] | None:
        current = self._now(now)
        self._purge_expired(current)
        for index, (item, size) in enumerate(self._messages):
            try:
                session = self.sessions.get_active(item["session_id"], now=current)
            except SessionError:
                continue
            if item["recipient_device_id"] == recipient_device_id and recipient_device_id in (
                session.device_a, session.device_b
            ):
                del self._messages[index]
                self._queued_bytes -= size
                return dict(item)
        return None

    @property
    def queued_count(self) -> int:
        return len(self._messages)

    @property
    def queued_bytes(self) -> int:
        return self._queued_bytes
