"""Safe, offline primitives for installing a pinned NEXORA Vision runtime archive.

This module deliberately does not choose a release URL or download anything.
A caller must provide a reviewed archive and its independently verified SHA-256.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path, PurePosixPath


class VisionInstallError(ValueError):
    """Raised when a runtime archive fails validation."""


MAX_ARCHIVE_BYTES = 2 * 1024 * 1024 * 1024
MAX_UNPACKED_BYTES = 4 * 1024 * 1024 * 1024
MAX_ARCHIVE_FILES = 10_000
REQUIRED_EXECUTABLES = ("sd-cli.exe",)


def sha256_file(path: Path, *, max_bytes: int = MAX_ARCHIVE_BYTES) -> str:
    """Hash a bounded regular file without following symlinks."""
    if path.is_symlink() or not path.is_file():
        raise VisionInstallError("El archivo de instalación no es un archivo regular.")
    size = path.stat().st_size
    if size <= 0 or size > max_bytes:
        raise VisionInstallError("El tamaño del paquete de instalación no es válido.")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_member_name(name: str) -> PurePosixPath:
    """Reject absolute paths, traversal, drive prefixes, and ambiguous names."""
    if not name or "\\" in name or "\x00" in name:
        raise VisionInstallError("El paquete contiene una ruta no válida.")
    member = PurePosixPath(name)
    if member.is_absolute() or any(part in ("", ".", "..") for part in member.parts):
        raise VisionInstallError("El paquete contiene una ruta fuera del destino permitido.")
    if any(":" in part or part.endswith((" ", ".")) for part in member.parts):
        raise VisionInstallError("El paquete contiene un nombre de archivo no permitido en Windows.")
    if member.parts and member.parts[0].startswith("~"):
        raise VisionInstallError("El paquete contiene una ruta de sistema no permitida.")
    return member


def verify_runtime_archive(
    archive_path: Path,
    expected_sha256: str,
    *,
    max_archive_bytes: int = MAX_ARCHIVE_BYTES,
) -> dict[str, int | str]:
    """Verify digest and ZIP structure before any extraction is attempted."""
    if len(expected_sha256) != 64 or any(ch not in "0123456789abcdefABCDEF" for ch in expected_sha256):
        raise VisionInstallError("El SHA-256 esperado no tiene un formato válido.")
    actual = sha256_file(archive_path, max_bytes=max_archive_bytes)
    if actual.lower() != expected_sha256.lower():
        raise VisionInstallError("La huella SHA-256 del paquete no coincide.")
    try:
        with zipfile.ZipFile(archive_path) as bundle:
            infos = bundle.infolist()
            if not infos or len(infos) > MAX_ARCHIVE_FILES:
                raise VisionInstallError("El paquete contiene una cantidad de archivos no permitida.")
            total = 0
            executable_found = False
            for info in infos:
                member = _safe_member_name(info.filename.rstrip("/"))
                mode = info.external_attr >> 16
                if stat.S_ISLNK(mode):
                    raise VisionInstallError("No se permiten enlaces simbólicos en el paquete.")
                if info.flag_bits & 0x1:
                    raise VisionInstallError("No se permiten entradas ZIP cifradas.")
                if info.file_size < 0 or info.file_size > MAX_UNPACKED_BYTES:
                    raise VisionInstallError("Una entrada del paquete supera el límite permitido.")
                total += info.file_size
                if total > MAX_UNPACKED_BYTES:
                    raise VisionInstallError("El tamaño descomprimido supera el límite permitido.")
                if not info.is_dir() and member.name.casefold() in REQUIRED_EXECUTABLES:
                    executable_found = True
            if not executable_found:
                raise VisionInstallError("El paquete no contiene sd-cli.exe.")
            return {"sha256": actual, "files": len(infos), "unpacked_bytes": total}
    except (OSError, zipfile.BadZipFile, RuntimeError) as exc:
        raise VisionInstallError("No se pudo validar el paquete ZIP.") from exc


def install_runtime_archive(
    archive_path: Path,
    expected_sha256: str,
    data_dir: Path,
) -> dict[str, str | int]:
    """Extract a verified ZIP into a fresh managed runtime folder.

    Existing runtime installations are never overwritten automatically.
    """
    archive_path = Path(archive_path)
    data_dir = Path(data_dir)
    vision_root = data_dir / "vision"
    runtime_dir = vision_root / "runtime"
    if vision_root.is_symlink() or runtime_dir.is_symlink():
        raise VisionInstallError("La carpeta de destino no es segura.")
    if runtime_dir.exists():
        raise VisionInstallError("Ya existe un runtime. No se sobrescribió.")
    report = verify_runtime_archive(archive_path, expected_sha256)
    vision_root.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".runtime-install-", dir=vision_root))
    try:
        with zipfile.ZipFile(archive_path) as bundle:
            for info in bundle.infolist():
                if info.is_dir():
                    continue
                member = _safe_member_name(info.filename)
                mode = info.external_attr >> 16
                if stat.S_ISLNK(mode):
                    raise VisionInstallError("No se permiten enlaces simbólicos.")
                destination = staging.joinpath(*member.parts)
                destination.parent.mkdir(parents=True, exist_ok=True)
                resolved_parent = destination.parent.resolve()
                if not resolved_parent.is_relative_to(staging.resolve()):
                    raise VisionInstallError("La extracción intentó salir de la carpeta temporal.")
                with bundle.open(info) as source, destination.open("xb") as target:
                    shutil.copyfileobj(source, target, length=1024 * 1024)
        executables = [p for p in staging.rglob("sd-cli.exe") if p.is_file() and not p.is_symlink()]
        if len(executables) != 1:
            raise VisionInstallError("El paquete debe contener exactamente un sd-cli.exe.")
        if os.name == "nt":
            pass
        shutil.move(str(staging), str(runtime_dir))
        relative_executable = executables[0].relative_to(staging).as_posix()
        return {
            "runtime_directory": "vision/runtime",
            "executable": relative_executable,
            "sha256": str(report["sha256"]),
            "files": int(report["files"]),
        }
    except (OSError, zipfile.BadZipFile, RuntimeError) as exc:
        raise VisionInstallError("La instalación no se completó; no se activó el runtime.") from exc
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
