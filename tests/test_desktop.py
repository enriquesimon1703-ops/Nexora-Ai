import json
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from nexora_core.desktop import (DesktopBridge, _stop_server, _stop_local_servers, _model_ram_preflight)
from nexora_core.model import _automatic_gpu_layers, _runtime_tuning_from_env


class FakeStore:
    def get_settings(self):
        return {"temperature": 0.3, "max_tokens": 256, "context_size": 2048, "gpu_layers": 0}


class FakeCore:
    def __init__(self):
        self.store = FakeStore()
        self.model_provider = object()
        self.model_error = "old error"


class FakeProvider:
    def __init__(self, path, n_ctx, gpu_layers=0):
        self.path = path
        self.n_ctx = n_ctx
        self.context_size = n_ctx
        self.gpu_layers = gpu_layers
        self.gpu_offload_supported = False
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

    def test_media_setup_script_checks_local_api_without_installing_software(self):
        script = Path(__file__).resolve().parents[1] / "scripts" / "setup-media-windows.ps1"
        content = script.read_text(encoding="utf-8")
        self.assertIn('"/system_stats"', content)
        self.assertIn('"/models/checkpoints"', content)
        self.assertIn('"/models/loras"', content)
        self.assertIn('"/models/vae"', content)
        self.assertIn('"/models/diffusion_models"', content)
        self.assertIn("127.0.0.1:8188", content)
        self.assertNotRegex(content, r"(?i)Invoke-WebRequest|Remove-Item|Expand-Archive|Start-BitsTransfer")
        self.assertNotRegex(content, r"(?i)Invoke-RestMethod[^\\r\\n]*-Method\\s+(Post|Put|Delete)")

    def test_media_setup_launcher_requires_windows_and_bundled_script(self):
        with patch("nexora_core.desktop.sys.platform", "linux"):
            result = self.bridge.launch_media_setup()
        self.assertFalse(result["ok"])
        self.assertIn("Windows", result["error"])

    def test_media_setup_launcher_starts_only_the_bundled_script(self):
        script = Path(self.temp_dir.name) / "setup-media-windows.ps1"
        script.write_text("Write-Host 'read only'", encoding="utf-8")
        with patch("nexora_core.desktop.sys.platform", "win32"), \
             patch("nexora_core.desktop._media_setup_script_path", return_value=script), \
             patch("nexora_core.desktop.subprocess.Popen") as popen:
            result = self.bridge.launch_media_setup()
        self.assertEqual(result, {"ok": True, "launched": True})
        args = popen.call_args.args[0]
        self.assertEqual(args[:3], ["powershell.exe", "-NoLogo", "-NoProfile"])
        self.assertEqual(args[3], "-File")
        self.assertEqual(args[4], str(script))
        self.assertNotIn("-Command", args)

    def test_media_setup_launcher_does_not_run_when_script_is_missing(self):
        with patch("nexora_core.desktop.sys.platform", "win32"), \
             patch("nexora_core.desktop._media_setup_script_path",
                   return_value=Path(self.temp_dir.name) / "missing.ps1"), \
             patch("nexora_core.desktop.subprocess.Popen") as popen:
            result = self.bridge.launch_media_setup()
        self.assertFalse(result["ok"])
        popen.assert_not_called()

    def test_auto_gpu_layers_requests_full_offload_when_budget_has_margin(self):
        layers, note = _automatic_gpu_layers(str(self.model_file), 4 * 1024 ** 3, True)
        self.assertEqual(layers, -1)
        self.assertIn("todas las capas", note)

    def test_auto_gpu_layers_uses_cpu_when_vram_is_unknown_or_too_small(self):
        for available in (None, 1):
            layers, note = _automatic_gpu_layers(str(self.model_file), available, True)
            self.assertEqual(layers, 0)
            self.assertIn("CPU", note)

    def test_auto_gpu_layers_uses_cpu_without_compatible_backend(self):
        layers, note = _automatic_gpu_layers(str(self.model_file), 4 * 1024 ** 3, False)
        self.assertEqual(layers, 0)
        self.assertIn("backend", note)

    def test_runtime_tuning_defaults_to_backend_threads_and_safe_batch(self):
        with patch.dict("os.environ", {}, clear=True):
            self.assertEqual(_runtime_tuning_from_env(), (0, 512))

    def test_runtime_tuning_reads_and_validates_environment(self):
        with patch.dict("os.environ", {"NEXORA_MODEL_THREADS": "8", "NEXORA_MODEL_BATCH_SIZE": "256"}):
            self.assertEqual(_runtime_tuning_from_env(), (8, 256))
        for key, value in (("NEXORA_MODEL_THREADS", "257"),
                           ("NEXORA_MODEL_THREADS", "-1"),
                           ("NEXORA_MODEL_BATCH_SIZE", "16"),
                           ("NEXORA_MODEL_BATCH_SIZE", "2049")):
            with patch.dict("os.environ", {key: value}):
                with self.assertRaises(ValueError):
                    _runtime_tuning_from_env()

    def test_ram_preflight_blocks_when_estimate_exceeds_available_memory(self):
        result = _model_ram_preflight(8 * 1024 ** 3, 5 * 1024 ** 3)
        self.assertFalse(result["ok"])
        self.assertTrue(result["checked"])
        self.assertIn("RAM insuficiente", result["error"])

    def test_ram_preflight_allows_load_when_memory_is_sufficient(self):
        result = _model_ram_preflight(2 * 1024 ** 3, 8 * 1024 ** 3)
        self.assertTrue(result["ok"])
        self.assertTrue(result["checked"])

    def test_ram_preflight_does_not_guess_when_measurement_is_unavailable(self):
        result = _model_ram_preflight(2 * 1024 ** 3, None)
        self.assertTrue(result["ok"])
        self.assertFalse(result["checked"])

    def test_async_file_load_is_blocked_when_ram_is_insufficient(self):
        original = self.core.model_provider
        with self.install_webview_mock([str(self.model_file)]):
            with patch("nexora_core.desktop._available_ram_bytes", return_value=1):
                result = self.bridge.select_model_async()
        self.assertFalse(result["ok"])
        self.assertIn("RAM insuficiente", result["error"])
        self.assertEqual(self.bridge.get_model_load_status()["state"], "idle")
        self.assertIs(self.core.model_provider, original)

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


    def test_async_file_selection_loads_model_in_background(self):
        with self.install_webview_mock([str(self.model_file)]):
            with patch("nexora_core.desktop.LlamaCppProvider", FakeProvider):
                started = self.bridge.select_model_async()
                self.assertTrue(started["ok"])
                self.assertEqual(started["state"], "loading")
                deadline = time.monotonic() + 2
                status = self.bridge.get_model_load_status()
                while status["state"] == "loading" and time.monotonic() < deadline:
                    time.sleep(0.01)
                    status = self.bridge.get_model_load_status()
        self.assertEqual(status["state"], "ready")
        self.assertEqual(status["name"], "test-model.gguf")
        self.assertIsInstance(self.core.model_provider, FakeProvider)
        saved = json.loads(self.bridge.config_path.read_text(encoding="utf-8"))
        self.assertEqual(saved["model_path"], str(self.model_file.resolve()))

    def test_async_file_selection_failure_preserves_active_provider(self):
        original = self.core.model_provider
        def fail_provider(*args, **kwargs):
            raise RuntimeError("background load failed")
        with self.install_webview_mock([str(self.model_file)]):
            with patch("nexora_core.desktop.LlamaCppProvider", fail_provider):
                started = self.bridge.select_model_async()
                self.assertTrue(started["ok"])
                deadline = time.monotonic() + 2
                status = self.bridge.get_model_load_status()
                while status["state"] == "loading" and time.monotonic() < deadline:
                    time.sleep(0.01)
                    status = self.bridge.get_model_load_status()
        self.assertEqual(status["state"], "error")
        self.assertIn("background load failed", status["error"])
        self.assertIs(self.core.model_provider, original)
        self.assertEqual(self.core.model_error, "old error")

    def test_cancel_does_not_change_active_provider(self):
        original = self.core.model_provider
        with self.install_webview_mock(None):
            result = self.bridge.select_model()
        self.assertTrue(result["cancelled"])
        self.assertIs(self.core.model_provider, original)

    def test_async_cancel_leaves_load_status_idle_and_provider_unchanged(self):
        original = self.core.model_provider
        with self.install_webview_mock(None):
            result = self.bridge.select_model_async()
        self.assertTrue(result["cancelled"])
        self.assertEqual(self.bridge.get_model_load_status()["state"], "idle")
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
        self.assertEqual(result, {
            "ready": True,
            "name": "test-model.gguf",
            "context_size": 4096,
            "cpu_threads": 0,
            "batch_size": None,
            "gpu_layers": 0,
            "gpu_layers_requested": 0,
            "gpu_layer_strategy": "Configuración manual.",
            "gpu_offload_supported": False,
            "backend_status": "cpu_only",
            "acceleration_status": "cpu_only",
        })
        self.assertNotIn(str(self.temp_dir.name), json.dumps(result))


    def test_library_lists_only_gguf_files_without_full_paths(self):
        models_dir = Path(self.temp_dir.name) / "models"
        models_dir.mkdir()
        (models_dir / "alpha.gguf").write_bytes(b"12345")
        (models_dir / "notes.txt").write_text("not a model", encoding="utf-8")
        (models_dir / "folder.gguf").mkdir()
        self.bridge.models_dir = models_dir
        self.bridge.config_path.write_text(
            json.dumps({"model_path": str(models_dir / "alpha.gguf")}),
            encoding="utf-8",
        )
        result = self.bridge.list_models()
        self.assertTrue(result["ok"])
        self.assertEqual(len(result["models"]), 1)
        self.assertEqual(result["models"][0]["name"], "alpha.gguf")
        self.assertEqual(result["models"][0]["size_bytes"], 5)
        self.assertTrue(result["models"][0]["active"])
        self.assertNotIn(str(models_dir), json.dumps(result["models"]))

    def test_library_load_activates_selected_model_and_persists_it(self):
        models_dir = Path(self.temp_dir.name) / "models"
        models_dir.mkdir()
        model = models_dir / "library-model.gguf"
        model.write_bytes(b"gguf")
        self.bridge.models_dir = models_dir
        with patch("nexora_core.desktop.LlamaCppProvider", FakeProvider):
            result = self.bridge.load_library_model(model.name)
        self.assertEqual(result, {"ok": True, "name": model.name})
        self.assertIsInstance(self.core.model_provider, FakeProvider)
        self.assertEqual(self.core.model_provider.temperature, 0.3)
        saved = json.loads(self.bridge.config_path.read_text(encoding="utf-8"))
        self.assertEqual(saved["model_path"], str(model.resolve()))

    def test_background_library_load_reports_completion(self):
        models_dir = Path(self.temp_dir.name) / "models"
        models_dir.mkdir()
        model = models_dir / "background.gguf"
        model.write_bytes(b"gguf")
        self.bridge.models_dir = models_dir
        with patch("nexora_core.desktop.LlamaCppProvider", FakeProvider):
            started = self.bridge.start_library_model_load(model.name)
            self.assertTrue(started["ok"])
            self.assertEqual(started["state"], "loading")
            deadline = time.monotonic() + 2
            status = self.bridge.get_model_load_status()
            while status["state"] == "loading" and time.monotonic() < deadline:
                time.sleep(0.01)
                status = self.bridge.get_model_load_status()
        self.assertEqual(status["state"], "ready")
        self.assertEqual(status["name"], model.name)
        self.assertIsInstance(self.core.model_provider, FakeProvider)

    def test_library_rejects_path_traversal_and_missing_files(self):
        models_dir = Path(self.temp_dir.name) / "models"
        models_dir.mkdir()
        self.bridge.models_dir = models_dir
        traversal = self.bridge.load_library_model("../outside.gguf")
        missing = self.bridge.load_library_model("missing.gguf")
        self.assertFalse(traversal["ok"])
        self.assertFalse(missing["ok"])
        self.assertIsNotNone(self.core.model_provider)



    def test_stop_server_shuts_down_live_thread_and_closes_socket(self):
        calls = []

        class FakeServer:
            def shutdown(self):
                calls.append("shutdown")

            def server_close(self):
                calls.append("close")

        class FakeThread:
            def is_alive(self):
                return True

            def join(self, timeout=None):
                calls.append(("join", timeout))

        _stop_server(FakeServer(), FakeThread())
        self.assertEqual(calls, ["shutdown", ("join", 5), "close"])

    def test_stop_server_closes_socket_when_thread_already_stopped(self):
        calls = []

        class FakeServer:
            def shutdown(self):
                calls.append("shutdown")

            def server_close(self):
                calls.append("close")

        class StoppedThread:
            def is_alive(self):
                return False

        _stop_server(FakeServer(), StoppedThread())
        self.assertEqual(calls, ["close"])

    def test_partial_startup_cleanup_releases_both_local_servers(self):
        calls = []

        class FakeServer:
            def __init__(self, name):
                self.name = name

            def shutdown(self):
                calls.append(self.name + "-shutdown")

            def server_close(self):
                calls.append(self.name + "-close")

        class LiveThread:
            def is_alive(self):
                return True

            def join(self, timeout=None):
                calls.append("joined")

        _stop_local_servers(
            FakeServer("core"), LiveThread(), FakeServer("web"), LiveThread()
        )
        self.assertEqual(
            calls,
            ["web-shutdown", "joined", "web-close",
             "core-shutdown", "joined", "core-close"],
        )

if __name__ == "__main__":
    unittest.main()
