"""Safe, NEXORA-managed command adapter for stable-diffusion.cpp.

The adapter is deliberately not wired to the public API until a real Windows/Vulkan
acceptance test has passed. It never uses a shell and only reads files under NEXORA's
managed Vision directories.
"""
from __future__ import annotations

import subprocess
import time
import uuid
from pathlib import Path
from typing import Any

from PIL import Image, UnidentifiedImageError

from .storage import default_data_dir
from .vision_probe import VisionProbeError, probe_runtime

MAX_PROMPT_CHARS = 2000
MAX_NEGATIVE_PROMPT_CHARS = 1000
MAX_OUTPUT_BYTES = 50 * 1024 * 1024
MAX_OUTPUT_PIXELS = 16_000_000
MAX_GENERATION_SECONDS = 900
ALLOWED_MODEL_SUFFIXES = {".safetensors", ".gguf", ".ckpt", ".pt", ".pth"}
ALLOWED_OUTPUT_FORMATS = {"PNG": ".png", "WEBP": ".webp", "JPEG": ".jpg"}


class VisionGenerationError(RuntimeError):
    """Raised when a local image generation request cannot be completed."""


class VisionGenerationCancelled(VisionGenerationError):
    """Raised when the caller cancels an active local generation."""


def _stop_process(process) -> None:
    """Stop only the child process created by this adapter."""
    if process.poll() is not None:
        return
    process.terminate()
    try:
        process.communicate(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate()


def _wait_for_process(process, *, cancel_event=None, timeout_seconds=MAX_GENERATION_SECONDS) -> None:
    """Wait in short intervals so UI/API callers can cancel promptly."""
    deadline = time.monotonic() + timeout_seconds
    while True:
        if cancel_event is not None and cancel_event.is_set():
            _stop_process(process)
            raise VisionGenerationCancelled("La generación fue cancelada.")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            _stop_process(process)
            raise subprocess.TimeoutExpired(process.args, timeout_seconds)
        try:
            process.communicate(timeout=min(0.25, remaining))
            return
        except subprocess.TimeoutExpired:
            continue


def _managed_file(path: Path, root: Path, suffixes: set[str]) -> Path:
    try:
        resolved_root = root.resolve(strict=True)
        relative = path.relative_to(root)
        cursor = root
        for part in relative.parts:
            cursor = cursor / part
            if cursor.is_symlink():
                raise VisionGenerationError("No se permiten enlaces simbólicos en Vision.")
        resolved = path.resolve(strict=True)
        resolved.relative_to(resolved_root)
        if not resolved.is_file() or resolved.suffix.lower() not in suffixes:
            raise VisionGenerationError("El archivo seleccionado no es válido.")
        return resolved
    except (OSError, ValueError) as exc:
        if isinstance(exc, VisionGenerationError):
            raise
        raise VisionGenerationError("El archivo no pertenece a la biblioteca local de Vision.") from None


def build_generation_command(
    executable: Path,
    model: Path,
    output: Path,
    prompt: str,
    *,
    negative_prompt: str = "",
    width: int = 512,
    height: int = 512,
    steps: int = 20,
    seed: int = 42,
    capabilities: dict[str, Any] | None = None,
) -> list[str]:
    """Build a fixed-allowlist CLI invocation; caller validates managed paths."""
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > MAX_PROMPT_CHARS:
        raise VisionGenerationError("El prompt debe tener entre 1 y 2000 caracteres.")
    if not isinstance(negative_prompt, str) or len(negative_prompt) > MAX_NEGATIVE_PROMPT_CHARS:
        raise VisionGenerationError("El prompt negativo supera el límite permitido.")
    if (type(width) is not int or type(height) is not int
            or not 256 <= width <= 1024 or not 256 <= height <= 1024
            or width % 64 or height % 64):
        raise VisionGenerationError("El ancho y alto deben ser múltiplos de 64 entre 256 y 1024.")
    if type(steps) is not int or not 1 <= steps <= 50:
        raise VisionGenerationError("Los pasos deben estar entre 1 y 50.")
    if type(seed) is not int or not -(2**31) <= seed < 2**31:
        raise VisionGenerationError("La semilla no es válida.")

    if not isinstance(capabilities, dict):
        raise VisionGenerationError("Primero debes ejecutar el diagnóstico del motor para detectar sus opciones.")
    tokens = capabilities.get("option_tokens")
    if not isinstance(tokens, list) or not all(isinstance(item, str) for item in tokens):
        raise VisionGenerationError("El diagnóstico no proporcionó opciones CLI verificables.")
    available = set(tokens)
    required = {"-m", "-p", "-W", "-H"}
    if not required.issubset(available):
        raise VisionGenerationError("Este ejecutable no confirma todas las opciones básicas requeridas.")
    output_flag = "-o" if "-o" in available else "--output" if "--output" in available else None
    if output_flag is None:
        raise VisionGenerationError("Este ejecutable no confirma una opción de archivo de salida compatible.")
    command = [
        str(executable), "-m", str(model), "-p", prompt.strip(),
        "-W", str(width), "-H", str(height), output_flag, str(output),
    ]
    if "--steps" in available:
        command.extend(["--steps", str(steps)])
    if "--seed" in available:
        command.extend(["--seed", str(seed)])
    if negative_prompt.strip():
        if "-n" in available:
            command.extend(["-n", negative_prompt.strip()])
        elif "--negative-prompt" in available:
            command.extend(["--negative-prompt", negative_prompt.strip()])
    return command


def generate_image(
    prompt: str,
    *,
    model_name: str,
    negative_prompt: str = "",
    width: int = 512,
    height: int = 512,
    steps: int = 20,
    seed: int = 42,
    data_dir: Path | None = None,
    cancel_event: Any = None,
) -> dict[str, Any]:
    """Run one bounded local generation and return validated image bytes + metadata."""
    root = (data_dir or default_data_dir()).resolve()
    vision_root = root / "vision"
    runtime_dir = vision_root / "runtime"
    models_dir = vision_root / "models"
    output_dir = vision_root / "output"

    if runtime_dir.is_symlink() or models_dir.is_symlink():
        raise VisionGenerationError("Las carpetas administradas de Vision no pueden ser enlaces simbólicos.")
    executable_candidates = []
    if runtime_dir.is_dir():
        stack = [(runtime_dir, 0)]
        visited = 0
        while stack and visited < 500:
            folder, depth = stack.pop()
            try:
                for child in folder.iterdir():
                    visited += 1
                    if visited > 500:
                        break
                    if child.is_symlink():
                        continue
                    if child.is_dir() and depth < 8:
                        stack.append((child, depth + 1))
                    elif child.is_file() and child.name.lower() == "sd-cli.exe":
                        executable_candidates.append(child)
            except OSError:
                continue
    if len(executable_candidates) != 1:
        raise VisionGenerationError("No se encontró un único ejecutable Windows administrado.")
    executable = _managed_file(executable_candidates[0], runtime_dir, {".exe"})

    if not isinstance(model_name, str) or not model_name or len(model_name) > 240:
        raise VisionGenerationError("Selecciona un modelo local válido.")
    relative_model = Path(model_name)
    if relative_model.is_absolute() or any(part in {"", ".", ".."} for part in relative_model.parts):
        raise VisionGenerationError("La ruta del modelo no es válida.")
    model_path = _managed_file(models_dir / relative_model, models_dir, ALLOWED_MODEL_SUFFIXES)

    if output_dir.is_symlink():
        raise VisionGenerationError("La carpeta de salida de Vision no puede ser un enlace simbólico.")
    output_dir.mkdir(parents=True, exist_ok=True)
    try:
        output_dir.resolve(strict=True).relative_to(vision_root.resolve(strict=True))
    except (OSError, ValueError):
        raise VisionGenerationError("La carpeta de salida debe permanecer dentro de Vision.") from None
    output = output_dir / f"{uuid.uuid4()}.png"
    try:
        # Capabilities are probed locally at generation time; never trust client-supplied flags.
        capabilities = probe_runtime(root)
    except VisionProbeError as exc:
        raise VisionGenerationError(f"No se pudo verificar el motor local: {exc}") from exc
    command = build_generation_command(
        executable, model_path, output, prompt,
        negative_prompt=negative_prompt, width=width, height=height,
        steps=steps, seed=seed, capabilities=capabilities,
    )
    try:
        process = subprocess.Popen(
            command,
            cwd=str(executable.parent),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            shell=False,
        )
        _wait_for_process(process, cancel_event=cancel_event)
        if process.returncode != 0:
            raise VisionGenerationError("El motor local no pudo completar la generación. Revisa el runtime y el modelo instalado.")
        if output.is_symlink() or not output.is_file():
            raise VisionGenerationError("El motor no produjo un archivo de imagen válido.")
        if output.stat().st_size <= 0 or output.stat().st_size > MAX_OUTPUT_BYTES:
            raise VisionGenerationError("El archivo generado supera los límites permitidos.")
        with Image.open(output) as image:
            if image.format not in ALLOWED_OUTPUT_FORMATS or image.width * image.height > MAX_OUTPUT_PIXELS:
                raise VisionGenerationError("El formato o las dimensiones de la imagen no son válidos.")
            image.verify()
        image_bytes = output.read_bytes()
        return {
            "image_bytes": image_bytes,
            "mime_type": "image/png",
            "filename": output.name,
            "width": width,
            "height": height,
            "seed": seed,
            "engine": "stable-diffusion.cpp",
        }
    except subprocess.TimeoutExpired as exc:
        raise VisionGenerationError("La generación superó el límite de 15 minutos.") from exc
    except (OSError, UnidentifiedImageError) as exc:
        raise VisionGenerationError(f"No se pudo validar la imagen generada: {exc}") from exc
    finally:
        try:
            if output.exists() and not output.is_symlink():
                output.unlink()
        except OSError:
            pass
