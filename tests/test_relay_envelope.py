"""Tests for strict opaque relay envelope validation."""
import base64
import unittest
from datetime import datetime, timedelta, timezone

from nexora_core.relay_envelope import (
    EnvelopeValidationError,
    MAX_ENVELOPE_BYTES,
    validate_opaque_envelope,
)


class OpaqueEnvelopeTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2027, 1, 1, tzinfo=timezone.utc)
        self.valid = {
            "protocol_version": 1,
            "session_id": "session_reference_001",
            "message_id": "message_reference_001",
            "sender_device_id": "sender_device_000001",
            "recipient_device_id": "recipient_device_001",
            "sequence": 1,
            "expires_at": (self.now + timedelta(seconds=20)).isoformat(),
            "ciphertext": base64.urlsafe_b64encode(b"opaque encrypted bytes").decode(),
        }

    def test_accepts_well_formed_opaque_envelope(self):
        self.assertEqual(validate_opaque_envelope(self.valid, now=self.now), self.valid)

    def test_rejects_unknown_fields_and_missing_fields(self):
        for mutation in ("extra", "missing"):
            candidate = dict(self.valid)
            if mutation == "extra":
                candidate["prompt"] = "must never be in relay metadata"
            else:
                candidate.pop("ciphertext")
            with self.subTest(mutation=mutation), self.assertRaises(EnvelopeValidationError):
                validate_opaque_envelope(candidate, now=self.now)

    def test_rejects_unsupported_version_and_boolean_sequence(self):
        for field, value in (("protocol_version", 2), ("sequence", True), ("sequence", 0)):
            candidate = dict(self.valid)
            candidate[field] = value
            with self.subTest(field=field, value=value), self.assertRaises(EnvelopeValidationError):
                validate_opaque_envelope(candidate, now=self.now)

    def test_rejects_expired_or_too_long_lived_envelopes(self):
        for seconds in (0, 31):
            candidate = dict(self.valid)
            candidate["expires_at"] = (self.now + timedelta(seconds=seconds)).isoformat()
            with self.subTest(seconds=seconds), self.assertRaises(EnvelopeValidationError):
                validate_opaque_envelope(candidate, now=self.now)

    def test_rejects_naive_timestamp_and_invalid_ciphertext(self):
        for field, value in (("expires_at", "2027-01-01T00:00:20"), ("ciphertext", "not valid!")):
            candidate = dict(self.valid)
            candidate[field] = value
            with self.subTest(field=field), self.assertRaises(EnvelopeValidationError):
                validate_opaque_envelope(candidate, now=self.now)

    def test_rejects_same_sender_and_recipient(self):
        candidate = dict(self.valid)
        candidate["recipient_device_id"] = candidate["sender_device_id"]
        with self.assertRaises(EnvelopeValidationError):
            validate_opaque_envelope(candidate, now=self.now)

    def test_rejects_noncanonical_base64url(self):
        for value in ("YQ===", "YR", "YQ="):
            candidate = dict(self.valid)
            candidate["ciphertext"] = value
            with self.subTest(value=value), self.assertRaises(EnvelopeValidationError):
                validate_opaque_envelope(candidate, now=self.now)

    def test_rejects_oversized_ciphertext_before_decode(self):
        candidate = dict(self.valid)
        candidate["ciphertext"] = "A" * (MAX_ENVELOPE_BYTES * 2)
        with self.assertRaises(EnvelopeValidationError):
            validate_opaque_envelope(candidate, now=self.now)

    def test_rejects_oversized_envelope(self):
        candidate = dict(self.valid)
        candidate["ciphertext"] = base64.urlsafe_b64encode(b"x" * MAX_ENVELOPE_BYTES).decode()
        with self.assertRaises(EnvelopeValidationError):
            validate_opaque_envelope(candidate, now=self.now)


if __name__ == "__main__":
    unittest.main()
