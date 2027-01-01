from __future__ import annotations

import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

from nexora_core.vision_runner import (
    VisionGenerationError,
    build_generation_command,
    generate_image,
    _wait_for_process,
)


class VisionRunnerTests(unittest.TestCase):
    CAPABILITIES = {"option_tokens": ["-m", "-p", "-W", "-H", "-o", "-n", "--steps", "--seed"]}

    def test_command_uses_fixed_argument_list_and_no_shell_string(self):
        command = build_generation_command(
            Path("sd-cli.exe"), Path("model.safetensors"), Path("output.png"),
            'a peaceful landscape; "sunset"', negative_prompt="blur",
            width=768, height=512, steps=24, seed=123,
            capabilities=self.CAPABILITIES,
        )
        self.assertIsInstance(command, list)
        self.assertEqual(command[0], "sd-cli.exe")
        self.assertIn('a peaceful landscape; "sunset"', command)
        self.assertEqual(command[command.index("-W") + 1], "768")
        self.assertEqual(command[command.index("-H") + 1], "512")
        self.assertEqual(command[command.index("--steps") + 1], "24")
        self.assertEqual(command[command.index("--seed") + 1], "123")
        self.assertEqual(command[command.index("-n") + 1], "blur")

    def test_command_rejects_invalid_dimensions_and_prompt(self):
        for kwargs in (
            {"width": 255},
            {"height": 513},
            {"steps": 51},
            {"seed": True},
            {"prompt": ""},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(VisionGenerationError):
                build_generation_command(
                    Path("sd-cli.exe"), Path("model.safetensors"),
                    Path("output.png"), kwargs.pop("prompt", "landscape"),
                    capabilities=self.CAPABILITIES, **kwargs
                )

    def test_generate_image_runs_managed_executable_and_returns_validated_png(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "vision"
            runtime = root / "runtime"
            models = root / "models"
            runtime.mkdir(parents=True)
            models.mkdir(parents=True)
            nested_runtime = runtime / "bin" / "Release"
            nested_runtime.mkdir(parents=True)
            (nested_runtime / "sd-cli.exe").write_bytes(b"executable placeholder")
            (models / "sample.safetensors").write_bytes(b"model placeholder")

            def fake_popen(command, **kwargs):
                output = Path(command[command.index("-o") + 1])
                Image.new("RGB", (512, 512), "navy").save(output, format="PNG")
                self.assertFalse(kwargs["shell"])
                self.assertEqual(kwargs["stdin"], __import__("subprocess").DEVNULL)
                self.assertEqual(Path(kwargs["cwd"]), nested_runtime)
                return SimpleNamespace(
                    args=command, returncode=0, poll=lambda: 0,
                    communicate=lambda **_kwargs: (None, None),
                )

            with patch("nexora_core.vision_runner.probe_runtime", return_value=self.CAPABILITIES):
                with patch("nexora_core.vision_runner.subprocess.Popen", side_effect=fake_popen) as run:
                    result = generate_image(
                        "a calm mountain lake", model_name="sample.safetensors",
                        data_dir=Path(directory),
                    )

            run.assert_called_once()
            self.assertEqual(result["mime_type"], "image/png")
            self.assertEqual(result["engine"], "stable-diffusion.cpp")
            self.assertGreater(len(result["image_bytes"]), 0)
            self.assertFalse((root / "output" / result["filename"]).exists())


    def test_wait_for_process_terminates_owned_process_when_cancelled(self):
        class FakeProcess:
            args = ["sd-cli.exe"]
            returncode = None

            def __init__(self):
                self.terminated = False
                self.killed = False

            def poll(self):
                return self.returncode

            def terminate(self):
                self.terminated = True
                self.returncode = -15

            def kill(self):
                self.killed = True
                self.returncode = -9

            def communicate(self, timeout=None):
                return (None, None)

        process = FakeProcess()
        cancel = threading.Event()
        cancel.set()
        with self.assertRaises(VisionGenerationError):
            _wait_for_process(process, cancel_event=cancel)
        self.assertTrue(process.terminated)
        self.assertFalse(process.killed)

    def test_generate_image_rejects_model_path_traversal(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "vision"
            (root / "runtime").mkdir(parents=True)
            (root / "models").mkdir()
            (root / "runtime" / "sd-cli.exe").write_bytes(b"executable placeholder")
            with self.assertRaises(VisionGenerationError):
                generate_image("landscape", model_name="../outside.safetensors",
                               data_dir=Path(directory))


if __name__ == "__main__":
    unittest.main()
