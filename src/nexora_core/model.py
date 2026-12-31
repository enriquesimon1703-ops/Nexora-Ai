"""Optional local GGUF model adapter; no cloud calls or fallback."""
from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Protocol


class ModelProvider(Protocol):
    def generate(self, message: str) -> str: ...


def _gpu_layers_from_env() -> int:
    """Read a safe llama.cpp GPU offload setting; zero keeps CPU-only behavior."""
    raw = os.environ.get("NEXORA_GPU_LAYERS", "0").strip()
    try:
        layers = int(raw)
    except ValueError as exc:
        raise ValueError("NEXORA_GPU_LAYERS must be an integer from -2 to 200.") from exc
    if not -2 <= layers <= 200:
        raise ValueError("NEXORA_GPU_LAYERS must be between -2 and 200.")
    return layers


def _automatic_gpu_layers(model_path: str, available_vram_bytes: int | None,
                          backend_supported: bool) -> tuple[int, str]:
    """Use full offload only when a conservative whole-model VRAM fit is plausible."""
    if not backend_supported:
        return 0, "GPU automática: backend sin aceleración compatible; se usará CPU."
    if available_vram_bytes is None:
        return 0, "GPU automática: VRAM no medible; se usará CPU por seguridad."
    try:
        model_bytes = Path(model_path).expanduser().stat().st_size
    except OSError:
        return 0, "GPU automática: no se pudo medir el modelo; se usará CPU."
    # Reserve 2 GiB for runtime, context/KV cache, desktop compositor and driver.
    required = int(model_bytes * 1.10) + 2 * 1024 ** 3
    if available_vram_bytes < required:
        return 0, ("GPU automática: VRAM libre insuficiente para una carga completa "
                   "con margen; se usará CPU. Puedes elegir offload parcial manual.")
    return -1, "GPU automática: presupuesto suficiente; se solicitaron todas las capas al backend."

class LlamaCppProvider:
    def __init__(self, model_path: str, context_size: int = 4096, gpu_layers: int | None = None) -> None:
        try:
            import llama_cpp
            from llama_cpp import Llama
        except ImportError as exc:
            raise RuntimeError(
                "llama-cpp-python is missing. Install NEXORA with the 'local-model' extra."
            ) from exc
        path = Path(model_path).expanduser()
        if not path.is_file():
            raise RuntimeError(f"Model file does not exist: {path}")
        selected_gpu_layers = _gpu_layers_from_env() if gpu_layers is None else gpu_layers
        if isinstance(selected_gpu_layers, bool) or not isinstance(selected_gpu_layers, int) or not -2 <= selected_gpu_layers <= 200:
            raise ValueError("gpu_layers must be an integer from -2 to 200.")
        self.gpu_offload_supported = bool(
            callable(getattr(llama_cpp, "llama_supports_gpu_offload", None))
            and llama_cpp.llama_supports_gpu_offload()
        )
        if selected_gpu_layers not in (0, -2) and not self.gpu_offload_supported:
            raise RuntimeError(
                "Este paquete de llama.cpp no tiene aceleración GPU disponible. "
                "Instala una compilación con backend Vulkan para AMD o usa 0 capas (CPU)."
            )
        self.gpu_layers_requested = selected_gpu_layers
        self.gpu_layer_strategy = "Configuración manual."
        if selected_gpu_layers == -2:
            from .system_metrics import get_gpu_memory_info
            memory = get_gpu_memory_info()
            available = memory.get("available_bytes") if memory.get("available") else None
            selected_gpu_layers, self.gpu_layer_strategy = _automatic_gpu_layers(
                str(path), available, self.gpu_offload_supported
            )
        self.context_size = context_size
        self._model = Llama(
            model_path=str(path),
            n_ctx=context_size,
            n_gpu_layers=selected_gpu_layers,
            verbose=False,
        )
        self.gpu_layers = selected_gpu_layers
        self.temperature = 0.7
        self.max_tokens = 1024
        self.last_generation_stats: dict[str, int | float] = {}

    def generate(self, message: str) -> str:
        return self.generate_chat([{"role": "user", "content": message}])

    def generate_chat(self, messages: list[dict[str, str]]) -> str:
        """Generate from a bounded conversation history using only the local model."""
        started = time.perf_counter()
        self.last_generation_stats = {}
        result = self._model.create_chat_completion(
            messages=messages,
            max_tokens=self.max_tokens,
            temperature=self.temperature,
        )
        elapsed = max(0.0, time.perf_counter() - started)
        usage = result.get("usage") if isinstance(result, dict) else None
        timings = result.get("timings") if isinstance(result, dict) else None
        usage = usage if isinstance(usage, dict) else {}
        timings = timings if isinstance(timings, dict) else {}

        def positive_count(*values: object) -> int | None:
            for value in values:
                if isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0:
                    return int(value)
            return None

        prompt_tokens = positive_count(usage.get("prompt_tokens"), timings.get("prompt_n"))
        completion_tokens = positive_count(usage.get("completion_tokens"), timings.get("predicted_n"))
        predicted_ms = timings.get("predicted_ms")
        tokens_per_second = None
        if isinstance(predicted_ms, (int, float)) and predicted_ms > 0 and completion_tokens is not None:
            tokens_per_second = completion_tokens * 1000.0 / predicted_ms
        elif completion_tokens is not None and elapsed > 0:
            tokens_per_second = completion_tokens / elapsed
        self.last_generation_stats = {
            "elapsed_seconds": round(elapsed, 3),
            **({"prompt_tokens": prompt_tokens} if prompt_tokens is not None else {}),
            **({"completion_tokens": completion_tokens} if completion_tokens is not None else {}),
            **({"tokens_per_second": round(tokens_per_second, 2)} if tokens_per_second is not None else {}),
        }
        choices = result.get("choices", [])
        if not choices:
            raise RuntimeError("The local model returned no completion.")
        content = choices[0].get("message", {}).get("content")
        if not isinstance(content, str) or not content.strip():
            raise RuntimeError("The local model returned an empty response.")
        return content.strip()


def load_model_from_env() -> tuple[ModelProvider | None, str | None]:
    model_path = os.environ.get("NEXORA_MODEL_PATH", "").strip()
    if not model_path:
        return None, None
    try:
        context_size = int(os.environ.get("NEXORA_MODEL_N_CTX", "4096"))
        if not 512 <= context_size <= 131072:
            raise ValueError("NEXORA_MODEL_N_CTX must be between 512 and 131072.")
        return LlamaCppProvider(model_path, context_size), None
    except Exception as exc:
        return None, str(exc)


def configure_provider(provider: ModelProvider | None, settings: dict) -> None:
    """Apply persisted generation preferences to providers that expose them."""
    if provider is None:
        return
    if hasattr(provider, "temperature"):
        provider.temperature = float(settings.get("temperature", 0.7))
    if hasattr(provider, "max_tokens"):
        provider.max_tokens = int(settings.get("max_tokens", 1024))
