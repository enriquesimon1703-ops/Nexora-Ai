"""Tests for the isolated in-memory relay mailbox primitive."""
import base64
import unittest
from datetime import datetime, timedelta, timezone

from nexora_core.relay_mailbox import InMemoryRelayMailbox, MailboxError


class RelayMailboxTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2027, 1, 1, tzinfo=timezone.utc)
        self.mailbox = InMemoryRelayMailbox()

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

    def test_rejects_naive_clock(self):
        with self.assertRaises(MailboxError):
            self.mailbox.receive("recipient_device_001", now=datetime(2027, 1, 1))


if __name__ == "__main__":
    unittest.main()
