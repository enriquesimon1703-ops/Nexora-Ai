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

    def test_gpu_layers_reject_invalid_values(self):
        for value in ("abc", "-2", "201"):
            with self.subTest(value=value), patch.dict(os.environ, {"NEXORA_GPU_LAYERS": value}):
                with self.assertRaises(ValueError):
                    _gpu_layers_from_env()

    def test_provider_passes_gpu_layers_to_llama_cpp(self):
        llama = Mock()
        fake_module = types.SimpleNamespace(Llama=llama)
        with tempfile.NamedTemporaryFile(suffix=".gguf") as model_file:
            with patch.dict(os.environ, {"NEXORA_GPU_LAYERS": "12"}):
                with patch.dict("sys.modules", {"llama_cpp": fake_module}):
                    provider = LlamaCppProvider(model_file.name)
        self.assertEqual(provider.gpu_layers, 12)
        self.assertEqual(llama.call_args.kwargs["n_gpu_layers"], 12)


if __name__ == "__main__":
    unittest.main()
