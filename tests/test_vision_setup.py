from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from nexora_core.vision_setup import VisionSetupError, inspect_setup, prepare_setup


class VisionSetupTests(unittest.TestCase):
    def test_prepare_creates_fixed_folders_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "nexora-data"
            first = prepare_setup(root)
            second = prepare_setup(root)
            self.assertTrue(first["ready"])
            self.assertTrue(second["ready"])
            self.assertEqual(set(first["folders"]), {"runtime", "models", "cache", "output"})
            self.assertFalse(first["downloads_performed"])
            self.assertFalse(first["executables_started"])

    def test_inspection_is_read_only(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "missing"
            result = inspect_setup(root)
            self.assertFalse(result["ready"])
            self.assertFalse(root.exists())

    def test_inspection_marks_symlinked_folder_unsafe(self):
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryDirectory() as outside:
            base = Path(directory) / "data"
            vision = base / "vision"
            vision.mkdir(parents=True)
            (vision / "models").symlink_to(Path(outside), target_is_directory=True)
            result = inspect_setup(base)
            self.assertEqual(result["folders"]["models"]["status"], "unsafe")
            self.assertFalse(result["folders"]["models"]["ready"])

    def test_rejects_symlinked_vision_folder(self):
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryDirectory() as outside:
            base = Path(directory) / "data"
            base.mkdir()
            (base / "vision").symlink_to(Path(outside), target_is_directory=True)
            with self.assertRaises(VisionSetupError):
                prepare_setup(base)

    def test_rejects_symlinked_child_folder(self):
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryDirectory() as outside:
            base = Path(directory) / "data"
            vision = base / "vision"
            vision.mkdir(parents=True)
            (vision / "models").symlink_to(Path(outside), target_is_directory=True)
            with self.assertRaises(VisionSetupError):
                prepare_setup(base)


if __name__ == "__main__":
    unittest.main()
