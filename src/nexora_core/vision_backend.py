"""Read-only inventory for the NEXORA-managed stable-diffusion.cpp candidate.

This module never downloads, launches, or executes the backend or model files.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from .storage import default_data_dir

BACKEND_NAMES = ("sd-cli.exe", "sd-cli")
MODEL_SUFFIXES = {".safetensors", ".gguf", ".ckpt", ".pt", ".pth"}
MAX_MODEL_SCAN = 500
MAX_SCAN_DEPTH = 8


def _regular_file(path: Path, parent: Path) -> bool:
    """Accept only a non-empty regular file directly contained by its expected folder."""
    try:
        if path.is_symlink():
            return False
        resolved_parent = parent.resolve(strict=True)
        resolved = path.resolve(strict=True)
        return resolved.parent == resolved_parent and resolved.is_file() and resolved.stat().st_size > 0
    except (OSError, ValueError):
        return False


def _model_inventory(models_dir: Path) -> list[dict[str, Any]]:
    """Walk a bounded directory tree without following symlinks."""
    if not models_dir.is_dir() or models_dir.is_symlink():
        return []

    models: list[dict[str, Any]] = []
    root = models_dir.resolve()
    stack: list[tuple[Path, int]] = [(root, 0)]
    visited = 0

    while stack and visited < MAX_MODEL_SCAN:
        folder, depth = stack.pop()
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    if visited >= MAX_MODEL_SCAN:
                        break
                    visited += 1
                    try:
                        if entry.is_symlink():
                            continue
                        item = Path(entry.path)
                        if entry.is_dir(follow_symlinks=False):
                            if depth < MAX_SCAN_DEPTH:
                                stack.append((item, depth + 1))
                            continue
                        if not entry.is_file(follow_symlinks=False) or item.suffix.lower() not in MODEL_SUFFIXES:
                            continue
                        if not _regular_file(item, item.parent):
                            continue
                        models.append({
                            "name": item.name,
                            "relative_path": item.relative_to(root).as_posix(),
                            "format": item.suffix.lower().lstrip("."),
                            "size_bytes": item.stat().st_size,
                        })
                    except OSError:
                        continue
        except OSError:
            continue

    return sorted(models, key=lambda item: item["name"].casefold())


def inspect_backend(data_dir: Path | None = None) -> dict[str, Any]:
    """Report managed backend/model presence without implying generation works."""
    root = (data_dir or default_data_dir()).resolve()
    vision_root = root / "vision"
    runtime_dir = vision_root / "runtime"
    models_dir = vision_root / "models"

    executable = None
    if runtime_dir.is_dir() and not runtime_dir.is_symlink():
        for name in BACKEND_NAMES:
            candidate = runtime_dir / name
            if _regular_file(candidate, runtime_dir):
                executable = candidate
                break

    models = _model_inventory(models_dir)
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
