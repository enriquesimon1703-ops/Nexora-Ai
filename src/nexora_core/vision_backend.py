"""Read-only inventory for the NEXORA-managed stable-diffusion.cpp candidate.

This module never downloads, launches, or executes the backend or model files.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .storage import default_data_dir

BACKEND_NAMES = ("sd-cli.exe", "sd-cli")
MODEL_SUFFIXES = {".safetensors", ".gguf", ".ckpt", ".pt", ".pth"}
MAX_MODEL_SCAN = 500


def inspect_backend(data_dir: Path | None = None) -> dict[str, Any]:
    """Report managed backend/model presence without implying generation works."""
    root = (data_dir or default_data_dir()).resolve()
    vision_root = root / "vision"
    runtime_dir = vision_root / "runtime"
    models_dir = vision_root / "models"

    executable = next(
        (runtime_dir / name for name in BACKEND_NAMES
         if (runtime_dir / name).is_file()),
        None,
    )

    models: list[dict[str, Any]] = []
    if models_dir.is_dir():
        try:
            candidates = sorted(
                (item for item in models_dir.rglob("*")
                 if item.is_file() and item.suffix.lower() in MODEL_SUFFIXES),
                key=lambda item: str(item).casefold(),
            )[:MAX_MODEL_SCAN]
            for item in candidates:
                try:
                    resolved = item.resolve(strict=True)
                    resolved.relative_to(models_dir.resolve())
                    if item.is_symlink():
                        continue
                    size = resolved.stat().st_size
                    if size <= 0:
                        continue
                    models.append({
                        "name": item.name,
                        "format": item.suffix.lower().lstrip("."),
                        "size_bytes": size,
                    })
                except (OSError, ValueError):
                    continue
        except OSError:
            models = []

    return {
        "backend": "stable-diffusion.cpp",
        "backend_installed": executable is not None,
        "backend_executable": executable.name if executable else None,
        "models_directory": "vision/models",
        "runtime_directory": "vision/runtime",
        "models": models,
        "model_count": len(models),
        "generation_available": False,
        "status": (
            "backend_missing" if executable is None
            else "model_missing" if not models
            else "requires_hardware_test"
        ),
        "note": (
            "La presencia de archivos no demuestra compatibilidad. "
            "NEXORA aún no ha validado una generación real con este motor."
        ),
    }
