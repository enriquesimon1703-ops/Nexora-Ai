"""Explicit, bounded diagnostic probe for a managed Vision CLI.

This runs only the executable help command after a user requests a probe.
It does not load model weights, download files, or enable image generation.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

MAX_PROBE_SECONDS = 10
MAX_HELP_CHARS = 120_000


def _is_windows() -> bool:
    return os.name == "nt"


class VisionProbeError(RuntimeError):
    """Raised when the managed CLI cannot pass the help probe."""


def _find_cli(runtime_dir: Path) -> Path:
    if runtime_dir.is_symlink() or not runtime_dir.is_dir():
        raise VisionProbeError("No existe una carpeta runtime segura.")
    root = runtime_dir.resolve(strict=True)
    matches: list[Path] = []
    stack = [(root, 0)]
    visited = 0
    while stack and visited < 1000:
        folder, depth = stack.pop()
        try:
            for child in folder.iterdir():
                visited += 1
                if visited > 1000:
                    break
                if child.is_symlink():
                    continue
                if child.is_dir() and depth < 8:
                    stack.append((child, depth + 1))
                elif child.is_file() and child.name.casefold() == "sd-cli.exe":
                    resolved = child.resolve(strict=True)
                    resolved.relative_to(root)
                    matches.append(resolved)
        except OSError:
            continue
    if len(matches) != 1:
        raise VisionProbeError("Se necesita exactamente un sd-cli.exe dentro de Vision/runtime.")
    executable = matches[0]
    try:
        with executable.open("rb") as stream:
            if stream.read(2) != b"MZ":
                raise VisionProbeError("El archivo encontrado no parece ser un ejecutable PE de Windows.")
    except OSError as exc:
        raise VisionProbeError("No se pudo leer el ejecutable administrado.") from exc
    return executable


def probe_runtime(data_dir: Path) -> dict[str, Any]:
    """Run the CLI help command only; call solely after explicit user action."""
    if not _is_windows():
        raise VisionProbeError("La prueba del ejecutable está disponible únicamente en Windows.")
    data_root = Path(data_dir).resolve()
    executable = _find_cli(data_root / "vision" / "runtime")
    env = os.environ.copy()
    env.pop("HF_TOKEN", None)
    try:
        completed = subprocess.run(
            [str(executable), "-h"],
            cwd=str(executable.parent),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=MAX_PROBE_SECONDS,
            check=False,
            shell=False,
            env=env,
        )
    except subprocess.TimeoutExpired as exc:
        raise VisionProbeError("El ejecutable no respondió a --help dentro de 10 segundos.") from exc
    except OSError as exc:
        raise VisionProbeError(f"No se pudo iniciar el ejecutable de diagnóstico: {exc}") from exc

    output = (completed.stdout or "")[:MAX_HELP_CHARS]
    if completed.returncode != 0 or not output.strip():
        raise VisionProbeError("El ejecutable no pudo mostrar su ayuda. Revisa sus DLL y dependencias.")
    lowered = output.casefold()
    documented_flags = {
        "model": "-m" in lowered,
        "prompt": "-p" in lowered,
        "width": "-w" in lowered,
        "height": "-h" in lowered,
        "seed": "--seed" in lowered,
        "steps": "--steps" in lowered,
        "negative_prompt": "-n" in lowered or "--negative-prompt" in lowered,
        "output_file": "-o" in lowered or "--output" in lowered,
    }
    return {
        "ok": True,
        "executable": executable.relative_to(data_root / "vision" / "runtime").as_posix(),
        "exit_code": completed.returncode,
        "help_detected": True,
        "dgl_mode_detected": "-m dgl" in lowered or "--script" in lowered,
        "documented_flags": documented_flags,
        "vulkan_confirmed": False,
        "generation_enabled": False,
        "message": "El CLI respondió a --help. Esto no confirma Vulkan ni una generación real.",
    }
