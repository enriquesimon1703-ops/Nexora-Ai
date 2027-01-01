from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from nexora_core.vision_backend import inspect_backend


class VisionBackendInventoryTests(unittest.TestCase):
    def test_missing_runtime_and_models_are_reported_without_generation(self):
        with tempfile.TemporaryDirectory() as directory:
            result = inspect_backend(Path(directory))
        self.assertEqual(result["status"], "backend_missing")
        self.assertFalse(result["backend_installed"])
        self.assertEqual(result["model_count"], 0)
        self.assertFalse(result["generation_available"])
        self.assertIn("platform_supported", result)
        self.assertIn("free_disk_bytes", result)
        self.assertTrue(result["next_step"])

    def test_inventory_detects_managed_executable_and_model(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "vision"
            runtime = root / "runtime"
            models = root / "models"
            runtime.mkdir(parents=True)
            models.mkdir(parents=True)
            (runtime / "sd-cli.exe").write_bytes(b"not executed")
            (models / "sample.safetensors").write_bytes(b"model placeholder")
            result = inspect_backend(Path(directory))
        self.assertEqual(result["status"], "requires_hardware_test")
        self.assertTrue(result["backend_installed"])
        self.assertEqual(result["backend_executable"], "sd-cli.exe")
        self.assertEqual(result["models"][0]["format"], "safetensors")
        self.assertTrue(result["runtime_directory_ready"])
        self.assertTrue(result["models_directory_ready"])
        self.assertTrue(result["next_step"])
        self.assertFalse(result["generation_available"])

    def test_inventory_detects_executable_inside_release_subfolder(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory) / "vision" / "runtime" / "bin" / "Release"
            runtime.mkdir(parents=True)
            (runtime / "sd-cli.exe").write_bytes(b"placeholder")
            result = inspect_backend(Path(directory))
        self.assertTrue(result["backend_installed"])
        self.assertEqual(result["backend_executable_relative_path"], "bin/Release/sd-cli.exe")
        self.assertFalse(result["generation_available"])

    def test_inventory_ignores_symlinked_models_and_runtime(self):
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryDirectory() as outside:
            root = Path(directory) / "vision"
            runtime = root / "runtime"
            models = root / "models"
            runtime.mkdir(parents=True)
            models.mkdir(parents=True)
            external_binary = Path(outside) / "sd-cli.exe"
            external_model = Path(outside) / "outside.safetensors"
            external_binary.write_bytes(b"not executed")
            external_model.write_bytes(b"model placeholder")
            try:
                (runtime / "sd-cli.exe").symlink_to(external_binary)
                (models / "outside.safetensors").symlink_to(external_model)
            except (OSError, NotImplementedError):
                self.skipTest("Symlinks are not available on this platform.")
            result = inspect_backend(Path(directory))
        self.assertFalse(result["backend_installed"])
        self.assertEqual(result["model_count"], 0)
        self.assertFalse(result["generation_available"])

    def test_inventory_ignores_unrecognized_and_empty_files(self):
        with tempfile.TemporaryDirectory() as directory:
            models = Path(directory) / "vision" / "models"
            models.mkdir(parents=True)
            (models / "notes.txt").write_text("not a model", encoding="utf-8")
            (models / "empty.gguf").write_bytes(b"")
            result = inspect_backend(Path(directory))
        self.assertEqual(result["model_count"], 0)
        self.assertEqual(result["status"], "backend_missing")


if __name__ == "__main__":
    unittest.main()
