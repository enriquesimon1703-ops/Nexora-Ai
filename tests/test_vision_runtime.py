import unittest
from types import SimpleNamespace
from unittest.mock import patch

from nexora_core.vision_runtime import inspect_runtime


class VisionRuntimeTests(unittest.TestCase):
    def test_reports_missing_torch_without_crashing(self):
        with patch("nexora_core.vision_runtime.importlib.import_module",
                   side_effect=ModuleNotFoundError("torch")):
            result = inspect_runtime()
        self.assertEqual(result["status"], "runtime_missing")
        self.assertFalse(result["torch_installed"])
        self.assertFalse(result["generation_available"])

    def test_detects_rocm_device_but_does_not_claim_image_generation(self):
        device = SimpleNamespace(name="AMD Radeon RX 7900 XTX",
                                 total_memory=24 * 1024**3)
        torch = SimpleNamespace(
            __version__="2.9.0",
            version=SimpleNamespace(hip="7.2.1", cuda=None),
            cuda=SimpleNamespace(is_available=lambda: True,
                                 get_device_properties=lambda index: device),
        )
        with patch("nexora_core.vision_runtime.importlib.import_module",
                   return_value=torch):
            result = inspect_runtime()
        self.assertEqual(result["status"], "gpu_runtime_ready")
        self.assertEqual(result["backend"], "rocm")
        self.assertEqual(result["device_name"], "AMD Radeon RX 7900 XTX")
        self.assertEqual(result["device_vram_bytes"], 24 * 1024**3)
        self.assertFalse(result["image_model_installed"])
        self.assertFalse(result["generation_available"])

    def test_reports_cpu_only_when_no_accelerator_is_available(self):
        torch = SimpleNamespace(
            __version__="2.9.0",
            version=SimpleNamespace(hip=None, cuda=None),
            cuda=SimpleNamespace(is_available=lambda: False),
        )
        with patch("nexora_core.vision_runtime.importlib.import_module",
                   return_value=torch):
            result = inspect_runtime()
        self.assertEqual(result["status"], "cpu_only")
        self.assertEqual(result["backend"], "cpu")
        self.assertFalse(result["device_available"])

    def test_handles_device_query_failure(self):
        torch = SimpleNamespace(
            __version__="2.9.0",
            version=SimpleNamespace(hip="7.2.1", cuda=None),
            cuda=SimpleNamespace(is_available=lambda: True,
                                 get_device_properties=lambda index: (_ for _ in ()).throw(RuntimeError())),
        )
        with patch("nexora_core.vision_runtime.importlib.import_module",
                   return_value=torch):
            result = inspect_runtime()
        self.assertEqual(result["status"], "device_check_failed")
        self.assertIn("RuntimeError", result["error"])


if __name__ == "__main__":
    unittest.main()
