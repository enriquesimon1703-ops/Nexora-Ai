import os
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

from nexora_core.model import LlamaCppProvider, _gpu_layers_from_env


class GpuLayerConfigurationTests(unittest.TestCase):
    def test_gpu_layers_default_to_cpu_mode(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(_gpu_layers_from_env(), 0)

    def test_gpu_layers_accept_explicit_offload_and_all_layers(self):
        with patch.dict(os.environ, {"NEXORA_GPU_LAYERS": "24"}):
            self.assertEqual(_gpu_layers_from_env(), 24)
        with patch.dict(os.environ, {"NEXORA_GPU_LAYERS": "-1"}):
            self.assertEqual(_gpu_layers_from_env(), -1)
        with patch.dict(os.environ, {"NEXORA_GPU_LAYERS": "-2"}):
            self.assertEqual(_gpu_layers_from_env(), -2)

    def test_gpu_layers_reject_invalid_values(self):
        for value in ("abc", "-3", "201"):
            with self.subTest(value=value), patch.dict(os.environ, {"NEXORA_GPU_LAYERS": value}):
                with self.assertRaises(ValueError):
                    _gpu_layers_from_env()

    def test_provider_passes_gpu_layers_to_llama_cpp(self):
        llama = Mock()
        fake_module = types.SimpleNamespace(
            Llama=llama, llama_supports_gpu_offload=lambda: True
        )
        with tempfile.NamedTemporaryFile(suffix=".gguf") as model_file:
            with patch.dict(os.environ, {"NEXORA_GPU_LAYERS": "12"}):
                with patch.dict("sys.modules", {"llama_cpp": fake_module}):
                    provider = LlamaCppProvider(model_file.name)
        self.assertEqual(provider.gpu_layers, 12)
        self.assertEqual(llama.call_args.kwargs["n_gpu_layers"], 12)

    def test_provider_uses_conservative_memory_defaults(self):
        llama = Mock()
        fake_module = types.SimpleNamespace(Llama=llama)
        with tempfile.NamedTemporaryFile(suffix=".gguf") as model_file:
            with patch.dict(os.environ, {}, clear=True):
                with patch.dict("sys.modules", {"llama_cpp": fake_module}):
                    LlamaCppProvider(model_file.name, context_size=2048, batch_size=512)
        options = llama.call_args.kwargs
        self.assertEqual(options["n_ctx"], 2048)
        self.assertEqual(options["n_batch"], 512)
        self.assertEqual(options["n_ubatch"], 128)
        self.assertTrue(options["use_mmap"])
        self.assertFalse(options["use_mlock"])
        self.assertNotIn("n_threads", options)

    def test_provider_can_close_native_model_once(self):
        llama = Mock()
        fake_module = types.SimpleNamespace(Llama=llama)
        with tempfile.NamedTemporaryFile(suffix=".gguf") as model_file:
            with patch.dict(os.environ, {}, clear=True):
                with patch.dict("sys.modules", {"llama_cpp": fake_module}):
                    provider = LlamaCppProvider(model_file.name)
        provider.close()
        provider.close()
        llama.return_value.close.assert_called_once_with()
        with self.assertRaisesRegex(RuntimeError, "closed"):
            provider.generate_chat([{"role": "user", "content": "hello"}])

    def test_invalid_memory_environment_values_are_rejected(self):
        llama = Mock()
        fake_module = types.SimpleNamespace(Llama=llama)
        with tempfile.NamedTemporaryFile(suffix=".gguf") as model_file:
            with patch.dict(os.environ, {"NEXORA_MODEL_USE_MMAP": "sometimes"}):
                with patch.dict("sys.modules", {"llama_cpp": fake_module}):
                    with self.assertRaisesRegex(ValueError, "NEXORA_MODEL_USE_MMAP"):
                        LlamaCppProvider(model_file.name)
        llama.assert_not_called()

    def test_gpu_offload_is_rejected_when_backend_is_unavailable(self):
        llama = Mock()
        fake_module = types.SimpleNamespace(Llama=llama)
        with tempfile.NamedTemporaryFile(suffix=".gguf") as model_file:
            with patch.dict(os.environ, {"NEXORA_GPU_LAYERS": "24"}):
                with patch.dict("sys.modules", {"llama_cpp": fake_module}):
                    with self.assertRaisesRegex(RuntimeError, "backend Vulkan"):
                        LlamaCppProvider(model_file.name)
        llama.assert_not_called()

    def test_cpu_mode_does_not_require_gpu_backend(self):
        llama = Mock()
        fake_module = types.SimpleNamespace(Llama=llama)
        with tempfile.NamedTemporaryFile(suffix=".gguf") as model_file:
            with patch.dict(os.environ, {"NEXORA_GPU_LAYERS": "0"}):
                with patch.dict("sys.modules", {"llama_cpp": fake_module}):
                    provider = LlamaCppProvider(model_file.name)
        self.assertFalse(provider.gpu_offload_supported)


if __name__ == "__main__":
    unittest.main()
