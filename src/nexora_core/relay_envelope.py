"""Strict structural validation for opaque relay envelopes.

This module does not authenticate, decrypt, authorize, or transmit messages.
It is a pre-transport boundary only; cryptographic verification remains mandatory.
"""
from __future__ import annotations

import base64
import binascii
import re
from datetime import datetime, timedelta, timezone
from typing import Mapping, Any

MAX_ENVELOPE_BYTES = 256 * 1024
MAX_TRANSIT_SECONDS = 30
_REQUIRED_FIELDS = frozenset({
    "protocol_version",
    "session_id",
    "message_id",
    "sender_device_id",
    "recipient_device_id",
    "sequence",
    "expires_at",
    "ciphertext",
})
_OPAQUE_ID = re.compile(r"^[A-Za-z0-9_-]{16,128}$")
_BASE64URL = re.compile(r"^[A-Za-z0-9_-]+={0,2}$")


class EnvelopeValidationError(ValueError):
    """Raised when an untrusted relay envelope is malformed or out of policy."""


def validate_opaque_envelope(
    envelope: Mapping[str, Any],
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Validate the outer routing envelope without interpreting its ciphertext."""
    if not isinstance(envelope, Mapping):
        raise EnvelopeValidationError("Envelope must be a JSON object.")

    if set(envelope) != _REQUIRED_FIELDS:
        raise EnvelopeValidationError("Envelope fields do not match protocol version 1.")

    if type(envelope["protocol_version"]) is not int or envelope["protocol_version"] != 1:
        raise EnvelopeValidationError("Unsupported protocol version.")

    for field in ("session_id", "message_id", "sender_device_id", "recipient_device_id"):
        value = envelope[field]
        if not isinstance(value, str) or not _OPAQUE_ID.fullmatch(value):
            raise EnvelopeValidationError(f"Invalid {field}.")

    if envelope["sender_device_id"] == envelope["recipient_device_id"]:
        raise EnvelopeValidationError("Sender and recipient must be different devices.")

    sequence = envelope["sequence"]
    if type(sequence) is not int or sequence < 1 or sequence > (2**63 - 1):
        raise EnvelopeValidationError("Invalid sequence number.")

    expires_at = envelope["expires_at"]
    if not isinstance(expires_at, str):
        raise EnvelopeValidationError("expires_at must be an ISO-8601 timestamp.")
    try:
        expiry = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
    except ValueError:
        raise EnvelopeValidationError("Invalid expires_at timestamp.") from None
    if expiry.tzinfo is None or expiry.utcoffset() is None:
        raise EnvelopeValidationError("expires_at must include a timezone.")

    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None or current.utcoffset() is None:
        raise EnvelopeValidationError("Validation clock must be timezone-aware.")
    remaining = (expiry.astimezone(timezone.utc) - current.astimezone(timezone.utc))
    if remaining <= timedelta(0) or remaining > timedelta(seconds=MAX_TRANSIT_SECONDS):
        raise EnvelopeValidationError("Envelope is expired or exceeds the transit lifetime.")

    ciphertext = envelope["ciphertext"]
    if (
        not isinstance(ciphertext, str)
        or not ciphertext
        or not _BASE64URL.fullmatch(ciphertext)
    ):
        raise EnvelopeValidationError("ciphertext must be non-empty base64url text.")
    # Bound attacker-controlled input before decoding to avoid large allocations.
    max_ciphertext_chars = ((MAX_ENVELOPE_BYTES + 2) // 3) * 4
    if len(ciphertext) > max_ciphertext_chars:
        raise EnvelopeValidationError("Envelope exceeds the 256 KiB limit.")
    try:
        padded = ciphertext + "=" * (-len(ciphertext) % 4)
        decoded = base64.urlsafe_b64decode(padded)
    except (ValueError, binascii.Error):
        raise EnvelopeValidationError("Invalid ciphertext encoding.") from None
    if not decoded:
        raise EnvelopeValidationError("ciphertext must not be empty.")
    unpadded = ciphertext.rstrip("=")
    supplied_padding = len(ciphertext) - len(unpadded)
    required_padding = (-len(unpadded)) % 4
    canonical = base64.urlsafe_b64encode(decoded).decode("ascii").rstrip("=")
    if unpadded != canonical or (supplied_padding and supplied_padding != required_padding):
        raise EnvelopeValidationError("Ciphertext encoding is not canonical base64url.")

    # Bound the entire canonical outer envelope, not only the encrypted body.
    import json
    try:
        encoded_size = len(json.dumps(dict(envelope), separators=(",", ":"), ensure_ascii=True).encode("utf-8"))
    except (TypeError, ValueError):
        raise EnvelopeValidationError("Envelope contains unsupported values.") from None
    if encoded_size > MAX_ENVELOPE_BYTES:
        raise EnvelopeValidationError("Envelope exceeds the 256 KiB limit.")

    return dict(envelope)
