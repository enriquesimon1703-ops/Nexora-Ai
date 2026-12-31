"""Optional local GGUF model adapter; no cloud calls or fallback."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Protocol


class ModelProvider(Protocol):
    def generate(self, message: str) -> str: ...


class LlamaCppProvider:
    def __init__(self, model_path: str, context_size: int = 4096) -> None:
        try:
            from llama_cpp import Llama
        except ImportError as exc:
            raise RuntimeError(
                "llama-cpp-python is missing. Install NEXORA with the 'local-model' extra."
            ) from exc
        path = Path(model_path).expanduser()
        if not path.is_file():
            raise RuntimeError(f"Model file does not exist: {path}")
        self._model = Llama(model_path=str(path), n_ctx=context_size, verbose=False)
        self.temperature = 0.7
        self.max_tokens = 1024

    def generate(self, message: str) -> str:
        return self.generate_chat([{"role": "user", "content": message}])

    def generate_chat(self, messages: list[dict[str, str]]) -> str:
        """Generate from a bounded conversation history using only the local model."""
        result = self._model.create_chat_completion(
            messages=messages,
            max_tokens=self.max_tokens,
            temperature=self.temperature,
        )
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
