"""Read-only inventory for the NEXORA-managed stable-diffusion.cpp candidate.

This module never downloads, launches, or executes the backend or model files.
"""
from __future__ import annotations

import os
import platform
import shutil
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
        runtime_root = runtime_dir.resolve()
        stack: list[tuple[Path, int]] = [(runtime_root, 0)]
        visited = 0
        while stack and visited < MAX_MODEL_SCAN and executable is None:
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
                            candidate = Path(entry.path)
                            if entry.is_dir(follow_symlinks=False):
                                if depth < MAX_SCAN_DEPTH:
                                    stack.append((candidate, depth + 1))
                                continue
                            if (entry.is_file(follow_symlinks=False)
                                    and candidate.name.lower() in BACKEND_NAMES
                                    and _regular_file(candidate, candidate.parent)):
                                executable = candidate
                                break
                        except OSError:
                            continue
            except OSError:
                continue

    models = _model_inventory(models_dir)
    system = platform.system()
    machine = platform.machine().lower()
    supported_platform = system == "Windows" and machine in {"amd64", "x86_64"}
    disk_root = root if root.exists() else root.parent
    try:
        free_disk_bytes = int(shutil.disk_usage(disk_root).free)
    except OSError:
        free_disk_bytes = None
    if executable is None:
        next_step = "Instalar el runtime Windows x64 Vulkan verificado en vision/runtime."
    elif not models:
        next_step = "Añadir un modelo de imagen compatible y con licencia revisada a vision/models."
    elif not supported_platform:
        next_step = "La validación del motor requiere Windows x64; esta plataforma no está aprobada."
    else:
        next_step = "Comprobar versión del runtime, dispositivo Vulkan y generar una imagen de prueba."
    return {
        "backend": "stable-diffusion.cpp",
        "backend_installed": executable is not None,
        "backend_executable": executable.name if executable else None,
        "backend_executable_relative_path": executable.relative_to(runtime_root).as_posix() if executable else None,
        "models_directory": "vision/models",
        "runtime_directory": "vision/runtime",
        "platform": system,
        "architecture": platform.machine(),
        "platform_supported": supported_platform,
        "runtime_directory_ready": runtime_dir.is_dir() and not runtime_dir.is_symlink(),
        "models_directory_ready": models_dir.is_dir() and not models_dir.is_symlink(),
        "free_disk_bytes": free_disk_bytes,
        "next_step": next_step,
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
