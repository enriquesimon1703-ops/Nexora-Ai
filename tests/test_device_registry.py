import tempfile
import unittest
from pathlib import Path

from nexora_core.storage import ConversationStore


class PairedDeviceRegistryTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "nexora.sqlite3"
        self.store = ConversationStore(self.db_path)
        self.device_id = "4b3d3e2a-6f7a-4c5d-8e9f-0123456789ab"
        self.fingerprint = "a" * 64

    def tearDown(self):
        self.temp_dir.cleanup()

    def register(self, **overrides):
        values = {
            "device_id": self.device_id,
            "label": "NEXORA iPhone",
            "key_fingerprint": self.fingerprint,
            "permissions": ["chat:read_write"],
        }
        values.update(overrides)
        return self.store.register_paired_device(**values)

    def test_registers_device_with_only_explicit_chat_permission(self):
        device = self.register()
        self.assertEqual(device["id"], self.device_id)
        self.assertEqual(device["status"], "active")
        self.assertEqual(device["permissions"], ["chat:read_write"])
        self.assertTrue(self.store.paired_device_allows(self.device_id, "chat:read_write"))
        self.assertFalse(self.store.paired_device_allows(self.device_id, "media:generate"))

    def test_registration_defaults_to_chat_permission(self):
        device = self.store.register_paired_device(
            self.device_id, "NEXORA iPhone", self.fingerprint
        )
        self.assertEqual(device["permissions"], ["chat:read_write"])

    def test_empty_permissions_are_allowed_but_grant_nothing(self):
        device = self.register(permissions=[])
        self.assertEqual(device["permissions"], [])
        self.assertFalse(self.store.paired_device_allows(self.device_id, "chat:read_write"))

    def test_rejects_invalid_identity_label_and_fingerprint(self):
        cases = [
            {"device_id": "not-a-uuid"},
            {"label": " "},
            {"label": "x" * 81},
            {"key_fingerprint": "not-a-fingerprint"},
            {"key_fingerprint": "g" * 64},
        ]
        for changes in cases:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.register(**changes)

    def test_rejects_unknown_or_duplicate_permissions(self):
        for permissions in (["media:generate"], ["chat:read_write", "chat:read_write"], "chat:read_write", [["chat:read_write"]]):
            with self.subTest(permissions=permissions), self.assertRaises(ValueError):
                self.register(permissions=permissions)

    def test_rejects_duplicate_device_or_key_fingerprint(self):
        self.register()
        with self.assertRaises(ValueError):
            self.register()
        with self.assertRaises(ValueError):
            self.register(
                device_id="5c4e4f3b-7a8b-4d6e-9f01-123456789abc",
                key_fingerprint=self.fingerprint,
            )

    def test_revocation_is_idempotent_and_denies_future_authorization(self):
        self.register()
        self.assertTrue(self.store.paired_device_allows(self.device_id, "chat:read_write"))
        self.assertTrue(self.store.revoke_paired_device(self.device_id))
        self.assertFalse(self.store.revoke_paired_device(self.device_id))
        self.assertFalse(self.store.paired_device_allows(self.device_id, "chat:read_write"))
        devices = self.store.list_paired_devices()
        self.assertEqual(devices[0]["status"], "revoked")
        self.assertIsNotNone(devices[0]["revoked_at"])
        self.assertEqual(self.store.list_paired_devices(include_revoked=False), [])

    def test_registry_persists_across_store_instances(self):
        self.register()
        reopened = ConversationStore(self.db_path)
        self.assertEqual(reopened.list_paired_devices()[0]["id"], self.device_id)
        self.assertTrue(reopened.paired_device_allows(self.device_id, "chat:read_write"))

    def test_authorization_fails_closed_for_unknown_device_or_permission(self):
        self.assertFalse(self.store.paired_device_allows(self.device_id, "chat:read_write"))
        self.register()
        self.assertFalse(self.store.paired_device_allows(self.device_id, "core:admin"))
        self.assertFalse(self.store.paired_device_allows("invalid-id", "chat:read_write"))


if __name__ == "__main__":
    unittest.main()
