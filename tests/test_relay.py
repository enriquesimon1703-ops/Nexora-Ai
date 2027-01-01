"""Tests for the fail-closed desktop relay foundation."""
import os
import unittest
from unittest.mock import patch

from nexora_core.relay import RelayConfig, RelayConnector


class RelayConfigTests(unittest.TestCase):
    def test_defaults_to_disabled_without_endpoint(self):
        with patch.dict(os.environ, {}, clear=True):
            config = RelayConfig.from_env()
        self.assertEqual(config, RelayConfig(endpoint=None, requested=False))
        self.assertEqual(RelayConnector(config).start()["state"], "disabled")

    def test_enabled_without_endpoint_is_not_configured(self):
        with patch.dict(os.environ, {"NEXORA_REMOTE_PAIRING_ENABLED": "true"}, clear=True):
            connector = RelayConnector(RelayConfig.from_env())
        status = connector.start()
        self.assertEqual(status["state"], "not_configured")
        self.assertFalse(status["network_started"])

    def test_secure_endpoint_stays_blocked_even_when_requested(self):
        env = {
            "NEXORA_REMOTE_PAIRING_ENABLED": "1",
            "NEXORA_RELAY_URL": "wss://relay.example.test/nexora",
        }
        with patch.dict(os.environ, env, clear=True):
            connector = RelayConnector(RelayConfig.from_env())
        status = connector.start()
        self.assertEqual(status["state"], "blocked_by_security_gate")
        self.assertTrue(status["configured"])
        self.assertFalse(status["network_started"])

    def test_rejects_insecure_or_credential_bearing_endpoints(self):
        for endpoint in (
            "ws://relay.example.test",
            "https://relay.example.test",
            "wss://user:password@relay.example.test",
            "wss://relay.example.test?token=secret",
            "wss://relay.example.test#fragment",
            "wss://relay.example.test:invalid",
            "wss://relay.example.test:65536",
            "wss://relay.example.test:0",
            "wss:// relay.example.test",
            "wss://relay.example.test/path with spaces",
        ):
            with self.subTest(endpoint=endpoint):
                with patch.dict(os.environ, {"NEXORA_RELAY_URL": endpoint}, clear=True):
                    with self.assertRaises(ValueError):
                        RelayConfig.from_env()

    def test_rejects_malformed_boolean(self):
        with patch.dict(os.environ, {"NEXORA_REMOTE_PAIRING_ENABLED": "sometimes"}, clear=True):
            with self.assertRaises(ValueError):
                RelayConfig.from_env()

    def test_send_is_always_blocked(self):
        config = RelayConfig(endpoint="wss://relay.example.test", requested=True)
        connector = RelayConnector(config)
        with self.assertRaisesRegex(RuntimeError, "security gate"):
            connector.send(b"must not leave the desktop")


if __name__ == "__main__":
    unittest.main()
