import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from nexora_core.desktop_authorization import (
    AuthorizationError,
    DesktopAuthorizationGate,
)
from nexora_core.relay_sessions import InMemoryRelaySessionRegistry


class DesktopAuthorizationGateTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.store = __import__("nexora_core.storage", fromlist=["ConversationStore"]).ConversationStore(
            Path(self.temp_dir.name) / "nexora.sqlite3"
        )
        self.now = datetime(2027, 1, 1, tzinfo=timezone.utc)
        self.device_id = "4b3d3e2a-6f7a-4c5d-8e9f-0123456789ab"
        self.store.register_paired_device(self.device_id, "NEXORA phone", "a" * 64)
        self.sessions = InMemoryRelaySessionRegistry()
        self.sessions.register_verified_session(
            session_id="session_reference_001",
            device_a=self.device_id,
            device_b="desktop_device_00001",
            expires_at=self.now + timedelta(minutes=5),
            now=self.now,
        )
        self.gate = DesktopAuthorizationGate(self.store, self.sessions)

    def tearDown(self):
        self.temp_dir.cleanup()

    def request(self):
        return self.gate.request_operation(
            device_id=self.device_id,
            session_id="session_reference_001",
            permission="chat:read_write",
            now=self.now,
        )

    def test_requires_explicit_desktop_approval_and_consumes_once(self):
        request = self.request()
        with self.assertRaises(AuthorizationError):
            self.gate.consume_approval(
                request["request_id"], device_id=self.device_id,
                session_id="session_reference_001", permission="chat:read_write",
                now=self.now,
            )
        self.assertTrue(self.gate.approve(request["request_id"], approved=True, now=self.now))
        result = self.gate.consume_approval(
            request["request_id"], device_id=self.device_id,
            session_id="session_reference_001", permission="chat:read_write",
            now=self.now,
        )
        self.assertTrue(result["authorized"])
        self.assertTrue(result["single_use"])
        with self.assertRaises(AuthorizationError):
            self.gate.consume_approval(
                request["request_id"], device_id=self.device_id,
                session_id="session_reference_001", permission="chat:read_write",
                now=self.now,
            )

    def test_rejection_cannot_be_consumed(self):
        request = self.request()
        self.assertTrue(self.gate.approve(request["request_id"], approved=False, now=self.now))
        with self.assertRaises(AuthorizationError):
            self.gate.consume_approval(
                request["request_id"], device_id=self.device_id,
                session_id="session_reference_001", permission="chat:read_write",
                now=self.now,
            )

    def test_expired_request_cannot_be_approved(self):
        request = self.request()
        self.assertFalse(self.gate.approve(
            request["request_id"], approved=True, now=self.now + timedelta(seconds=61)
        ))

    def test_revocation_after_approval_blocks_consumption(self):
        request = self.request()
        self.assertTrue(self.gate.approve(request["request_id"], approved=True, now=self.now))
        self.store.revoke_paired_device(self.device_id)
        with self.assertRaises(AuthorizationError):
            self.gate.consume_approval(
                request["request_id"], device_id=self.device_id,
                session_id="session_reference_001", permission="chat:read_write",
                now=self.now,
            )

    def test_wrong_context_and_unknown_permission_fail_closed(self):
        with self.assertRaises(AuthorizationError):
            self.gate.request_operation(
                device_id=self.device_id, session_id="session_reference_001",
                permission="core:admin", now=self.now,
            )
        request = self.request()
        self.gate.approve(request["request_id"], approved=True, now=self.now)
        with self.assertRaises(AuthorizationError):
            self.gate.consume_approval(
                request["request_id"], device_id="5c4e4f3b-7a8b-4d6e-9f01-123456789abc",
                session_id="session_reference_001", permission="chat:read_write",
                now=self.now,
            )

    def test_pending_queue_is_bounded(self):
        gate = DesktopAuthorizationGate(self.store, self.sessions, max_pending=1)
        gate.request_operation(
            device_id=self.device_id, session_id="session_reference_001",
            permission="chat:read_write", now=self.now,
        )
        with self.assertRaises(AuthorizationError):
            gate.request_operation(
                device_id=self.device_id, session_id="session_reference_001",
                permission="chat:read_write", now=self.now,
            )


if __name__ == "__main__":
    unittest.main()
