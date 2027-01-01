"""Fail-closed desktop relay connector foundation.

This module deliberately performs no networking. Remote pairing stays blocked
until the reviewed protocol, cryptographic implementation, and release gates
are complete.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from urllib.parse import urlsplit


@dataclass(frozen=True)
class RelayConfig:
    """Validated relay endpoint and explicit opt-in request."""

    endpoint: str | None
    requested: bool

    @classmethod
    def from_env(cls) -> "RelayConfig":
        raw_requested = os.environ.get("NEXORA_REMOTE_PAIRING_ENABLED", "").strip().lower()
        if raw_requested not in {"", "0", "false", "no", "1", "true", "yes"}:
            raise ValueError("NEXORA_REMOTE_PAIRING_ENABLED must be a boolean value.")
        requested = raw_requested in {"1", "true", "yes"}

        raw_endpoint = os.environ.get("NEXORA_RELAY_URL", "").strip()
        if not raw_endpoint:
            return cls(endpoint=None, requested=requested)

        if any(character.isspace() or ord(character) < 32 for character in raw_endpoint):
            raise ValueError("NEXORA_RELAY_URL must not contain whitespace or control characters.")
        try:
            parsed = urlsplit(raw_endpoint)
            hostname = parsed.hostname
            port = parsed.port
        except ValueError:
            raise ValueError("NEXORA_RELAY_URL contains an invalid host or port.") from None

        if (
            parsed.scheme != "wss"
            or not hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
            or port == 0
            or not parsed.netloc
        ):
            raise ValueError(
                "NEXORA_RELAY_URL must be a secure wss:// URL without credentials, "
                "query, or fragment, and with a valid host and port."
            )
        return cls(endpoint=raw_endpoint.rstrip("/"), requested=requested)


class RelayConnector:
    """Reports readiness without creating a socket or handling user data."""

    def __init__(self, config: RelayConfig):
        self.config = config
        self._started = False

    @property
    def status(self) -> dict[str, object]:
        if not self.config.requested:
            state = "disabled"
            reason = "Remote pairing has not been enabled by the user."
        elif not self.config.endpoint:
            state = "not_configured"
            reason = "A secure relay endpoint has not been configured."
        else:
            state = "blocked_by_security_gate"
            reason = (
                "Remote transport is unavailable until the protocol and independent "
                "security release gates are approved."
            )
        return {
            "state": state,
            "requested": self.config.requested,
            "configured": self.config.endpoint is not None,
            "network_started": False,
            "reason": reason,
        }

    def start(self) -> dict[str, object]:
        """Return a fail-closed status; intentionally never opens a connection."""
        self._started = False
        return self.status

    def send(self, _payload: bytes) -> None:
        """Reject all outbound data until a reviewed transport is implemented."""
        raise RuntimeError("Remote relay transport is blocked by the security gate.")
