from __future__ import annotations

import hashlib
import tempfile
import unittest
import zipfile
from pathlib import Path

from nexora_core.vision_installer import (
    VisionInstallError,
    install_runtime_archive,
    verify_runtime_archive,
)


class VisionInstallerTests(unittest.TestCase):
    def _archive(self, path: Path, entries: dict[str, bytes]) -> str:
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
            for name, data in entries.items():
                bundle.writestr(name, data)
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def test_verify_and_install_verified_runtime_to_managed_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "runtime.zip"
            digest = self._archive(archive, {
                "bin/Release/sd-cli.exe": b"placeholder executable",
                "bin/Release/ggml-vulkan.dll": b"placeholder library",
            })
            report = verify_runtime_archive(archive, digest)
            self.assertEqual(report["files"], 2)
            installed = install_runtime_archive(archive, digest, root / "data")
            self.assertEqual(installed["executable"], "bin/Release/sd-cli.exe")
            self.assertTrue((root / "data/vision/runtime/bin/Release/sd-cli.exe").is_file())

    def test_rejects_hash_mismatch_without_extracting(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "runtime.zip"
            self._archive(archive, {"sd-cli.exe": b"binary"})
            with self.assertRaises(VisionInstallError):
                install_runtime_archive(archive, "0" * 64, root / "data")
            self.assertFalse((root / "data/vision/runtime").exists())

    def test_rejects_path_traversal(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "runtime.zip"
            digest = self._archive(archive, {
                "sd-cli.exe": b"binary",
                "../outside.txt": b"not allowed",
            })
            with self.assertRaises(VisionInstallError):
                verify_runtime_archive(archive, digest)

    def test_rejects_windows_drive_path(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "runtime.zip"
            digest = self._archive(archive, {
                "sd-cli.exe": b"binary",
                "C:/Windows/System32/evil.dll": b"not allowed",
            })
            with self.assertRaises(VisionInstallError):
                verify_runtime_archive(archive, digest)

    def test_does_not_overwrite_existing_runtime(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "runtime.zip"
            digest = self._archive(archive, {"sd-cli.exe": b"binary"})
            runtime = root / "data/vision/runtime"
            runtime.mkdir(parents=True)
            sentinel = runtime / "keep.txt"
            sentinel.write_text("keep", encoding="utf-8")
            with self.assertRaises(VisionInstallError):
                install_runtime_archive(archive, digest, root / "data")
            self.assertEqual(sentinel.read_text(encoding="utf-8"), "keep")


if __name__ == "__main__":
    unittest.main()
