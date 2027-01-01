from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace

from nexora_core.vision_probe import VisionProbeError, probe_runtime


class VisionProbeTests(unittest.TestCase):
    def _setup_exe(self, root: Path) -> Path:
        exe = root / "vision" / "runtime" / "bin" / "Release" / "sd-cli.exe"
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b"MZ" + b"placeholder")
        return exe

    @patch("nexora_core.vision_probe._is_windows", return_value=True)
    @patch("nexora_core.vision_probe.subprocess.run")
    def test_probe_runs_only_help_and_does_not_enable_generation(self, run):
        with tempfile.TemporaryDirectory() as directory:
            exe = self._setup_exe(Path(directory))
            def fake_run(args, **kwargs):
                kwargs["stdout"].write(
                    b"Usage: sd-cli -M dgl --script file.dgl -m model -p prompt -W width -H height --seed"
                )
                return SimpleNamespace(returncode=0)

            run.side_effect = fake_run
            result = probe_runtime(Path(directory))
        self.assertTrue(result["ok"])
        self.assertTrue(result["dgl_mode_detected"])\n        self.assertTrue(result["documented_flags"]["width"])\n        self.assertTrue(result["documented_flags"]["height"])\n        self.assertTrue(result["documented_flags"]["seed"])
        self.assertFalse(result["vulkan_confirmed"])
        self.assertFalse(result["generation_enabled"])
        args, kwargs = run.call_args
        self.assertEqual(args[0], [str(exe), "-h"])
        self.assertFalse(kwargs["shell"])
        self.assertLessEqual(kwargs["timeout"], 10)

    @patch("nexora_core.vision_probe._is_windows", return_value=True)
    def test_rejects_non_pe_file(self):
        with tempfile.TemporaryDirectory() as directory:
            exe = self._setup_exe(Path(directory))
            exe.write_bytes(b"not a PE")
            with self.assertRaises(VisionProbeError):
                probe_runtime(Path(directory))

    @patch("nexora_core.vision_probe._is_windows", return_value=True)
    @patch("nexora_core.vision_probe.subprocess.run")
    def test_reports_missing_runtime_without_running_process(self, run):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(VisionProbeError):
                probe_runtime(Path(directory))
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
