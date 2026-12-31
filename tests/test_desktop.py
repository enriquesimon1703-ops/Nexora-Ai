import json
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from nexora_core.desktop import DesktopBridge


class FakeStore:
    def get_settings(self):
        return {"temperature": 0.3, "max_tokens": 256}


class FakeCore:
    def __init__(self):
        self.store = FakeStore()
        self.model_provider = object()
        self.model_error = "old error"


class FakeProvider:
    def __init__(self, path, n_ctx):
        self.path = path
        self.n_ctx = n_ctx
        self.temperature = 0.7
        self.max_tokens = 1024


class DesktopBridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.model_file = Path(self.temp_dir.name) / "test-model.gguf"
        self.model_file.write_bytes(b"test")
        self.core = FakeCore()
        self.bridge = DesktopBridge(self.core)
        self.bridge.config_path = Path(self.temp_dir.name) / "settings.json"

    def install_webview_mock(self, selection):
        window = types.SimpleNamespace(
            create_file_dialog=lambda *args, **kwargs: selection
        )
        module = types.SimpleNamespace(
            windows=[window],
            OPEN_DIALOG=1,
        )
        return patch.dict("sys.modules", {"webview": module})

    def test_select_model_persists_and_activates_provider(self):
        with self.install_webview_mock([str(self.model_file)]):
            with patch("nexora_core.desktop.LlamaCppProvider", FakeProvider):
                result = self.bridge.select_model()

        self.assertEqual(result, {"ok": True, "name": "test-model.gguf"})
        self.assertIsInstance(self.core.model_provider, FakeProvider)
        self.assertEqual(self.core.model_provider.temperature, 0.3)
        self.assertEqual(self.core.model_provider.max_tokens, 256)
        saved = json.loads(self.bridge.config_path.read_text(encoding="utf-8"))
        self.assertEqual(saved["model_path"], str(self.model_file.resolve()))
        self.assertIsNone(self.core.model_error)

    def test_cancel_does_not_change_active_provider(self):
        original = self.core.model_provider
        with self.install_webview_mock(None):
            result = self.bridge.select_model()
        self.assertTrue(result["cancelled"])
        self.assertIs(self.core.model_provider, original)

    def test_failed_model_initialization_preserves_active_provider(self):
        original = self.core.model_provider

        def fail_provider(*args, **kwargs):
            raise RuntimeError("cannot load model")

        with self.install_webview_mock([str(self.model_file)]):
            with patch("nexora_core.desktop.LlamaCppProvider", fail_provider):
                result = self.bridge.select_model()

        self.assertFalse(result["ok"])
        self.assertIn("cannot load model", result["error"])
        self.assertIs(self.core.model_provider, original)
        self.assertEqual(self.core.model_error, "old error")
        self.assertFalse(self.bridge.config_path.exists())

    def test_unload_removes_saved_model_and_provider(self):
        self.bridge.config_path.write_text(
            json.dumps({"model_path": str(self.model_file)}), encoding="utf-8"
        )
        result = self.bridge.unload_model()
        self.assertEqual(result, {"ok": True})
        self.assertIsNone(self.core.model_provider)
        self.assertIsNone(self.core.model_error)
        self.assertFalse(self.bridge.config_path.exists())

    def test_model_info_does_not_expose_full_path(self):
        self.bridge.config_path.write_text(
            json.dumps({"model_path": str(self.model_file)}), encoding="utf-8"
        )
        result = self.bridge.get_model_info()
        self.assertEqual(result, {"ready": True, "name": "test-model.gguf"})
        self.assertNotIn(str(self.temp_dir.name), json.dumps(result))


if __name__ == "__main__":
    unittest.main()
