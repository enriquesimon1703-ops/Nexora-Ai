"""Lightweight Windows system telemetry for the desktop diagnostics panel."""
from __future__ import annotations

import ctypes
import sys
import threading


_lock = threading.Lock()
_previous_cpu = None


def get_system_metrics() -> dict:
    """Return CPU and RAM readings on Windows; never invent unavailable GPU data."""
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
        cpu_percent = None
        with _lock:
            previous = _previous_cpu
            _previous_cpu = sample
        if previous is not None:
            idle_delta = sample[0] - previous[0]
            total_delta = ((sample[1] - previous[1]) +
                           (sample[2] - previous[2]))
            if total_delta > 0:
                cpu_percent = round(max(0.0, min(100.0,
                    100.0 * (1.0 - idle_delta / total_delta))), 1)

        memory = MEMORYSTATUSEX()
        memory.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if not kernel.GlobalMemoryStatusEx(ctypes.byref(memory)):
            raise OSError(ctypes.get_last_error(), "GlobalMemoryStatusEx failed")
        gib = 1024 ** 3
        total = memory.ullTotalPhys / gib
        used = (memory.ullTotalPhys - memory.ullAvailPhys) / gib
        return {
            "available": True, "cpu_percent": cpu_percent,
            "ram_used_gb": round(used, 2), "ram_total_gb": round(total, 2),
            "gpu_percent": None,
            "note": "CPU y RAM medidas por Windows. Uso de GPU no disponible mediante este monitor.",
        }
    except (OSError, AttributeError, ValueError) as exc:
        return {
            "available": False, "cpu_percent": None, "ram_used_gb": None,
            "ram_total_gb": None, "gpu_percent": None,
            "note": "No se pudo consultar el hardware: " + str(exc),
        }
