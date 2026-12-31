"""Lightweight Windows system telemetry for the desktop diagnostics panel."""
from __future__ import annotations

import ctypes
import json
import re
import subprocess
import sys
import threading
import time


_lock = threading.Lock()
_previous_cpu = None
_gpu_lock = threading.Lock()
_gpu_last_check = 0.0
_gpu_cached = None
_gpu_note = "Contador de GPU aún no consultado."


def _parse_gpu_engine_samples(payload: str) -> float | None:
    """Return the busiest measured GPU engine, aggregating processes per engine."""
    try:
        samples = json.loads(payload)
    except (TypeError, json.JSONDecodeError):
        return None
    if isinstance(samples, dict):
        samples = [samples]
    if not isinstance(samples, list):
        return None

    engines: dict[tuple[str, str, str, str], float] = {}
    pattern = re.compile(
        r"luid_([^_]+)_phys_(\d+)_eng_(\d+)_engtype_([^_]+)",
        re.IGNORECASE,
    )
    for sample in samples:
        if not isinstance(sample, dict):
            continue
        match = pattern.search(str(sample.get("InstanceName", "")))
        if not match:
            continue
        try:
            value = float(sample.get("CookedValue"))
        except (TypeError, ValueError):
            continue
        if value < 0:
            continue
        key = match.groups()
        engines[key] = engines.get(key, 0.0) + value
    if not engines:
        return None
    # Windows exposes one counter per process/engine. The busiest engine is
    # the closest equivalent to Task Manager's headline GPU engine percentage.
    return round(min(100.0, max(engines.values())), 1)


def _cpu_percent_from_samples(previous: tuple[int, int, int] | None,
                              current: tuple[int, int, int]) -> float | None:
    """Calculate CPU busy percentage from consecutive Windows system-time samples."""
    if previous is None:
        return None
    idle_delta = current[0] - previous[0]
    total_delta = ((current[1] - previous[1]) +
                   (current[2] - previous[2]))
    if total_delta <= 0:
        return None
    return round(max(0.0, min(100.0,
        100.0 * (1.0 - idle_delta / total_delta))), 1)


def _get_gpu_percent() -> tuple[float | None, str]:
    """Read Windows GPU Engine performance counters, cached to limit overhead."""
    global _gpu_last_check, _gpu_cached, _gpu_note
    with _gpu_lock:
        now = time.monotonic()
        if now - _gpu_last_check < 10:
            return _gpu_cached, _gpu_note
        _gpu_last_check = now
        script = (
            "Get-Counter -Counter '\\GPU Engine(*)\\Utilization Percentage' "
            "-MaxSamples 1 -ErrorAction Stop | "
            "Select-Object -ExpandProperty CounterSamples | "
            "Select-Object InstanceName,CookedValue | ConvertTo-Json -Compress"
        )
        try:
            result = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                capture_output=True, text=True, timeout=4, check=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            value = _parse_gpu_engine_samples(result.stdout)
            if value is None:
                _gpu_cached = None
                _gpu_note = "Windows no devolvió contadores de motor GPU utilizables."
            else:
                _gpu_cached = value
                _gpu_note = "GPU medida mediante contadores de motores gráficos de Windows; se muestra el motor con mayor actividad."
        except (OSError, subprocess.SubprocessError, ValueError):
            _gpu_cached = None
            _gpu_note = "Contadores de GPU no disponibles en este Windows."
        return _gpu_cached, _gpu_note


def get_system_metrics() -> dict:
    """Return measured Windows CPU/RAM/GPU engine metrics without guessing."""
    global _previous_cpu
    if sys.platform != "win32":
        return {
            "available": False, "cpu_percent": None, "ram_used_gb": None,
            "ram_total_gb": None, "gpu_percent": None,
            "note": "La medición de hardware está disponible en Windows.",
        }

    class FILETIME(ctypes.Structure):
        _fields_ = [("dwLowDateTime", ctypes.c_ulong),
                    ("dwHighDateTime", ctypes.c_ulong)]

    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    try:
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        idle, kernel_time, user_time = FILETIME(), FILETIME(), FILETIME()
        if not kernel.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel_time),
                                     ctypes.byref(user_time)):
            raise OSError(ctypes.get_last_error(), "GetSystemTimes failed")

        def ticks(value):
            return (value.dwHighDateTime << 32) | value.dwLowDateTime

        sample = (ticks(idle), ticks(kernel_time), ticks(user_time))
        with _lock:
            previous = _previous_cpu
            _previous_cpu = sample
        cpu_percent = _cpu_percent_from_samples(previous, sample)

        memory = MEMORYSTATUSEX()
        memory.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if not kernel.GlobalMemoryStatusEx(ctypes.byref(memory)):
            raise OSError(ctypes.get_last_error(), "GlobalMemoryStatusEx failed")
        gib = 1024 ** 3
        total = memory.ullTotalPhys / gib
        used = (memory.ullTotalPhys - memory.ullAvailPhys) / gib
        gpu_percent, gpu_note = _get_gpu_percent()
        return {
            "available": True, "cpu_percent": cpu_percent,
            "ram_used_gb": round(used, 2), "ram_total_gb": round(total, 2),
            "gpu_percent": gpu_percent,
            "note": "CPU y RAM medidas por Windows. " + gpu_note,
        }
    except (OSError, AttributeError, ValueError) as exc:
        return {
            "available": False, "cpu_percent": None, "ram_used_gb": None,
            "ram_total_gb": None, "gpu_percent": None,
            "note": "No se pudo consultar el hardware: " + str(exc),
        }
