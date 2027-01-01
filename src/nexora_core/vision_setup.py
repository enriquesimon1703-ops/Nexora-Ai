"""Idempotent preparation of NEXORA-managed Vision folders.

Folder preparation is explicit and never downloads or executes software.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

VISION_FOLDERS = ("runtime", "models", "cache", "output")


class VisionSetupError(ValueError):
    """Raised when managed Vision folders cannot be prepared safely."""


def inspect_setup(data_dir: Path) -> dict[str, Any]:
    root = Path(data_dir) / "vision"
    folders: dict[str, dict[str, Any]] = {}
    for name in VISION_FOLDERS:
        folder = root / name
        if folder.is_symlink():
            status = "unsafe"
        elif folder.is_dir():
            status = "ready"
        elif folder.exists():
            status = "unsafe"
        else:
            status = "missing"
        folders[name] = {"ready": status == "ready", "status": status}
    return {
        "root": "vision",
        "ready": all(item["ready"] for item in folders.values()),
        "folders": folders,
        "downloads_performed": False,
        "executables_started": False,
    }


def prepare_setup(data_dir: Path) -> dict[str, Any]:
    """Create only the four fixed managed directories; reject symlinked parents."""
    base = Path(data_dir)
    if base.is_symlink():
        raise VisionSetupError("La carpeta de datos de NEXORA no puede ser un enlace simbólico.")
    try:
        base.mkdir(parents=True, exist_ok=True)
        resolved_base = base.resolve(strict=True)
        vision = base / "vision"
        if vision.is_symlink():
            raise VisionSetupError("La carpeta Vision no puede ser un enlace simbólico.")
        vision.mkdir(exist_ok=True)
        resolved_vision = vision.resolve(strict=True)
        if resolved_vision.parent != resolved_base:
            raise VisionSetupError("La carpeta Vision está fuera del directorio de datos.")
        for name in VISION_FOLDERS:
            folder = vision / name
            if folder.is_symlink():
                raise VisionSetupError(f"La carpeta Vision/{name} no puede ser un enlace simbólico.")
            folder.mkdir(exist_ok=True)
            resolved = folder.resolve(strict=True)
            if resolved.parent != resolved_vision or not resolved.is_dir():
                raise VisionSetupError(f"No se pudo validar la carpeta Vision/{name}.")
    except OSError as exc:
        raise VisionSetupError("No se pudieron preparar las carpetas locales de Vision.") from exc
    result = inspect_setup(base)
    if not result["ready"]:
        raise VisionSetupError("La preparación terminó, pero alguna carpeta no superó la comprobación.")
    return result
