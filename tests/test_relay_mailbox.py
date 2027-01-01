"""Tests for the isolated in-memory relay mailbox and session lifecycle."""
import base64
import unittest
from datetime import datetime, timedelta, timezone

from nexora_core.relay_mailbox import InMemoryRelayMailbox, MailboxError
from nexora_core.relay_sessions import InMemoryRelaySessionRegistry, SessionError


class RelayMailboxTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2027, 1, 1, tzinfo=timezone.utc)
        self.sessions = InMemoryRelaySessionRegistry()
        self.sessions.register_verified_session(
            session_id="session_reference_001",
            device_a="sender_device_000001",
            device_b="recipient_device_001",
            expires_at=self.now + timedelta(minutes=5),
            now=self.now,
        )
        self.mailbox = InMemoryRelayMailbox(self.sessions)

    def envelope(self, *, message="message_reference_001", sender="sender_device_000001",
                 recipient="recipient_device_001", sequence=1, expiry=20):
        return {
            "protocol_version": 1,
            "session_id": "session_reference_001",
            "message_id": message,
            "sender_device_id": sender,
            "recipient_device_id": recipient,
            "sequence": sequence,
            "expires_at": (self.now + timedelta(seconds=expiry)).isoformat(),
            "ciphertext": base64.urlsafe_b64encode(b"opaque").decode(),
        }

    def enqueue(self, item, sender="sender_device_000001"):
        self.mailbox.enqueue(item, authenticated_sender_device_id=sender, now=self.now)

    def test_delivers_only_to_intended_recipient_and_removes_message(self):
        item = self.envelope()
        self.enqueue(item)
        self.assertIsNone(self.mailbox.receive("another_device_00001", now=self.now))
        self.assertEqual(self.mailbox.receive(item["recipient_device_id"], now=self.now), item)
        self.assertIsNone(self.mailbox.receive(item["recipient_device_id"], now=self.now))
        self.assertEqual(self.mailbox.queued_count, 0)

    def test_rejects_sender_identity_mismatch(self):
        with self.assertRaises(MailboxError):
            self.enqueue(self.envelope(), sender="different_device_0001")

    def test_rejects_device_pair_not_bound_to_session(self):
        item = self.envelope(recipient="unrelated_device_000001")
        with self.assertRaises(MailboxError):
            self.enqueue(item)

    def test_rejects_unknown_session(self):
        item = self.envelope()
        item["session_id"] = "unknown_session_reference"
        with self.assertRaises(MailboxError):
            self.enqueue(item)

    def test_rejects_duplicate_id_and_replayed_sequence_after_delivery(self):
        item = self.envelope()
        self.enqueue(item)
        self.mailbox.receive(item["recipient_device_id"], now=self.now)
        with self.assertRaises(MailboxError):
            self.enqueue(item)
        with self.assertRaises(MailboxError):
            self.enqueue(self.envelope(message="message_reference_002", sequence=1))

    def test_expires_messages_before_delivery(self):
        self.enqueue(self.envelope(expiry=2))
        self.assertIsNone(self.mailbox.receive("recipient_device_001",
                                               now=self.now + timedelta(seconds=3)))
        self.assertEqual(self.mailbox.queued_bytes, 0)

    def test_session_revocation_immediately_purges_queue(self):
        self.enqueue(self.envelope())
        self.assertTrue(self.mailbox.revoke_session("session_reference_001"))
        self.assertEqual(self.mailbox.queued_count, 0)
        self.assertEqual(self.mailbox.queued_bytes, 0)
        with self.assertRaises(MailboxError):
            self.enqueue(self.envelope(message="message_reference_002", sequence=2))

    def test_session_expiry_blocks_delivery_and_enqueue(self):
        self.enqueue(self.envelope())
        after_expiry = self.now + timedelta(minutes=6)
        self.assertIsNone(self.mailbox.receive("recipient_device_001", now=after_expiry))
        self.assertEqual(self.mailbox.queued_bytes, 0)
        with self.assertRaises(MailboxError):
            self.mailbox.enqueue(self.envelope(message="message_reference_002", sequence=2),
                                 authenticated_sender_device_id="sender_device_000001",
                                 now=after_expiry)

    def test_rejects_naive_clock(self):
        with self.assertRaises(MailboxError):
            self.mailbox.receive("recipient_device_001", now=datetime(2027, 1, 1))


class RelaySessionRegistryTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2027, 1, 1, tzinfo=timezone.utc)
        self.registry = InMemoryRelaySessionRegistry()

    def test_rejects_duplicate_and_invalid_sessions(self):
        kwargs = dict(
            session_id="session_reference_001",
            device_a="sender_device_000001",
            device_b="recipient_device_001",
            expires_at=self.now + timedelta(minutes=1),
            now=self.now,
        )
        self.registry.register_verified_session(**kwargs)
        with self.assertRaises(SessionError):
            self.registry.register_verified_session(**kwargs)
        with self.assertRaises(SessionError):
            self.registry.register_verified_session(
                session_id="session_reference_002",
                device_a="sender_device_000001",
                device_b="sender_device_000001",
                expires_at=self.now + timedelta(minutes=1),
                now=self.now,
            )

    def test_expired_session_is_terminal(self):
        self.registry.register_verified_session(
            session_id="session_reference_001",
            device_a="sender_device_000001",
            device_b="recipient_device_001",
            expires_at=self.now + timedelta(seconds=1),
            now=self.now,
        )
        with self.assertRaises(SessionError):
            self.registry.get_active("session_reference_001", now=self.now + timedelta(seconds=2))
        self.assertEqual(self.registry.status("session_reference_001"), "expired")


if __name__ == "__main__":
    unittest.main()
