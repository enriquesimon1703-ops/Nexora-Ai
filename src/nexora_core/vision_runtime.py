"""Read-only diagnostics for the optional local NEXORA Vision runtime.

This module never installs packages, downloads weights, or starts generation.
"""
from __future__ import annotations

import importlib
import platform
import sys
from typing import Any


def inspect_runtime() -> dict[str, Any]:
    """Inspect the currently installed PyTorch runtime without claiming model readiness."""
    report: dict[str, Any] = {
        "status": "runtime_missing",
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "torch_installed": False,
        "torch_version": None,
        "backend": None,
        "device_available": False,
        "device_name": None,
        "device_vram_bytes": None,
        "image_model_installed": False,
        "generation_available": False,
    }
    try:
        torch = importlib.import_module("torch")
    except Exception as exc:
        report["status"] = "runtime_missing"
        report["error"] = f"No se pudo cargar PyTorch: {type(exc).__name__}"
        return report

    report["torch_installed"] = True
    report["torch_version"] = str(getattr(torch, "__version__", "unknown"))
    version = getattr(torch, "version", None)
    hip_version = getattr(version, "hip", None) if version is not None else None
    cuda_version = getattr(version, "cuda", None) if version is not None else None

    if hip_version:
        report["backend"] = "rocm"
        report["backend_version"] = str(hip_version)
    elif cuda_version:
        report["backend"] = "cuda"
        report["backend_version"] = str(cuda_version)
    else:
        report["backend"] = "cpu"

    try:
        available = bool(torch.cuda.is_available())
        report["device_available"] = available
        if available:
            device = torch.cuda.get_device_properties(0)
            report["device_name"] = str(getattr(device, "name", "unknown"))
            memory = getattr(device, "total_memory", None)
            report["device_vram_bytes"] = int(memory) if memory is not None else None
    except Exception as exc:
        report["status"] = "device_check_failed"
        report["error"] = f"No se pudo consultar el dispositivo: {type(exc).__name__}"
        return report

    if report["backend"] == "rocm" and report["device_available"]:
        report["status"] = "gpu_runtime_ready"
    elif report["device_available"]:
        report["status"] = "unsupported_gpu_backend"
    else:
        report["status"] = "cpu_only" if report["backend"] == "cpu" else "gpu_unavailable"

    # Runtime/device detection is only a prerequisite. A model-specific inference
    # test is required before this flag may ever become true.
    return report
