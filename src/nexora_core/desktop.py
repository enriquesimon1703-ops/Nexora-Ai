"""Optional Windows desktop launcher using pywebview."""
from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .model import LlamaCppProvider, configure_provider
from .server import build_server
from .storage import default_data_dir
from .system_metrics import get_system_metrics
from .relay import RelayConfig, RelayConnector



_GIB = 1024 ** 3

def _available_ram_bytes() -> int | None:
    """Return available physical RAM on Windows, or None when unavailable."""
    if sys.platform != "win32":
        return None
    import ctypes
    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
    memory = MEMORYSTATUSEX()
    memory.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    if not kernel.GlobalMemoryStatusEx(ctypes.byref(memory)):
        return None
    return int(memory.ullAvailPhys)

def _model_ram_preflight(model_size_bytes: int, available_bytes: int | None) -> dict:
    """Conservative guardrail, not an exact forecast of runtime memory."""
    required = (max(0, int(model_size_bytes)) * 115 + 99) // 100 + _GIB
    if available_bytes is None:
        return {"ok": True, "checked": False, "estimated_required_bytes": required, "available_bytes": None}
    if available_bytes < required:
        message = (f"Memoria RAM insuficiente: estimación conservadora de {required / _GIB:.1f} GB; "
                   f"disponibles {available_bytes / _GIB:.1f} GB. Cierra aplicaciones o elige un GGUF más pequeño.")
        return {"ok": False, "checked": True, "estimated_required_bytes": required, "available_bytes": available_bytes, "error": message}
    return {"ok": True, "checked": True, "estimated_required_bytes": required, "available_bytes": available_bytes}

def _check_model_resources(model_path: Path) -> dict:
    try:
        size = model_path.stat().st_size
    except OSError as exc:
        return {"ok": False, "error": f"No se pudo consultar el tamaño del modelo: {exc}"}
    return _model_ram_preflight(size, _available_ram_bytes())


def _media_setup_script_path() -> Path:
    """Locate the bundled read-only ComfyUI setup assistant."""
    bundle_root = getattr(sys, "_MEIPASS", None)
    root = Path(bundle_root) if bundle_root else Path(__file__).resolve().parents[2]
    return root / "scripts" / "setup-media-windows.ps1"


class QuietStaticHandler(SimpleHTTPRequestHandler):
    def log_message(self, fmt: str, *args: object) -> None:
        pass


class DesktopBridge:
    """Native file picker; the browser never supplies an arbitrary model path."""

    def __init__(self, core) -> None:
        self.core = core
        self._lock = threading.Lock()
        self.config_path = default_data_dir() / "settings.json"
        self.models_dir = default_data_dir() / "models"
        self._load_lock = threading.Lock()
        self._load_status = {"state": "idle", "name": None, "error": None}

    def _create_provider(self, model_path: Path):
        settings = self.core.store.get_settings()
        context_size = int(settings.get("context_size", 4096))
        gpu_layers = int(settings.get("gpu_layers", 0))
        provider = LlamaCppProvider(str(model_path), context_size, gpu_layers=gpu_layers)
        configure_provider(provider, settings)
        return provider

    def select_model(self) -> dict:
        import webview

        selection = webview.windows[0].create_file_dialog(
            webview.OPEN_DIALOG,
            allow_multiple=False,
            file_types=("GGUF model (*.gguf)",),
        )
        if not selection:
            return {"ok": False, "cancelled": True}
        model_path = Path(selection[0]).expanduser().resolve()
        if model_path.suffix.lower() != ".gguf" or not model_path.is_file():
            return {"ok": False, "error": "Selecciona un archivo GGUF válido."}
        resource_check = _check_model_resources(model_path)
        if not resource_check["ok"]:
            return resource_check
        try:
            with self._lock:
                provider = self._create_provider(model_path)
                self.config_path.parent.mkdir(parents=True, exist_ok=True)
                temporary = self.config_path.with_suffix(".tmp")
                temporary.write_text(json.dumps({"model_path": str(model_path)}), encoding="utf-8")
                temporary.replace(self.config_path)
                self.core.model_provider = provider
                self.core.model_error = None
            return {"ok": True, "name": model_path.name}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def select_model_async(self) -> dict:
        """Choose a GGUF file and initialize it in the background without freezing the window."""
        import webview

        selection = webview.windows[0].create_file_dialog(
            webview.OPEN_DIALOG,
            allow_multiple=False,
            file_types=("GGUF model (*.gguf)",),
        )
        if not selection:
            return {"ok": False, "cancelled": True}
        model_path = Path(selection[0]).expanduser().resolve()
        if model_path.suffix.lower() != ".gguf" or not model_path.is_file():
            return {"ok": False, "error": "Selecciona un archivo GGUF válido."}
        resource_check = _check_model_resources(model_path)
        if not resource_check["ok"]:
            return resource_check

        with self._load_lock:
            if self._load_status.get("state") == "loading":
                return {"ok": False, "error": "Ya hay un modelo cargándose."}
            self._load_status = {"state": "loading", "name": model_path.name, "error": None}

        def worker() -> None:
            try:
                with self._lock:
                    provider = self._create_provider(model_path)
                    self.config_path.parent.mkdir(parents=True, exist_ok=True)
                    temporary = self.config_path.with_suffix(".tmp")
                    temporary.write_text(
                        json.dumps({"model_path": str(model_path)}), encoding="utf-8"
                    )
                    temporary.replace(self.config_path)
                    self.core.model_provider = provider
                    self.core.model_error = None
                result = {"state": "ready", "name": model_path.name, "error": None}
            except Exception as exc:
                result = {"state": "error", "name": model_path.name, "error": str(exc)}
            with self._load_lock:
                self._load_status = result

        threading.Thread(target=worker, name="nexora-model-loader", daemon=True).start()
        return {"ok": True, "state": "loading", "name": model_path.name}

    def list_models(self) -> dict:
        """List GGUF files in the managed local models folder without exposing paths."""
        try:
            self.models_dir.mkdir(parents=True, exist_ok=True)
            active = None
            try:
                config = json.loads(self.config_path.read_text(encoding="utf-8"))
                active = str(Path(config.get("model_path", "")).resolve())
            except (OSError, json.JSONDecodeError, TypeError, ValueError, AttributeError):
                pass
            models = []
            for path in sorted(self.models_dir.iterdir(), key=lambda item: item.name.casefold()):
                if path.is_file() and path.suffix.lower() == ".gguf":
                    try:
                        stat = path.stat()
                        models.append({
                            "name": path.name,
                            "size_bytes": stat.st_size,
                            "active": str(path.resolve()) == active,
                        })
                    except OSError:
                        continue
            return {"ok": True, "models": models, "folder": str(self.models_dir)}
        except OSError as exc:
            return {"ok": False, "error": str(exc), "models": []}

    def load_library_model(self, name: str) -> dict:
        """Load only a GGUF file directly inside the managed models folder."""
        if not isinstance(name, str) or not name or Path(name).name != name:
            return {"ok": False, "error": "Nombre de modelo no válido."}
        candidate = (self.models_dir / name).resolve()
        if candidate.parent != self.models_dir.resolve() or candidate.suffix.lower() != ".gguf":
            return {"ok": False, "error": "Modelo fuera de la biblioteca o extensión no válida."}
        if not candidate.is_file():
            return {"ok": False, "error": "Ese modelo ya no está en la biblioteca."}
        resource_check = _check_model_resources(candidate)
        if not resource_check["ok"]:
            return resource_check
        try:
            with self._lock:
                provider = self._create_provider(candidate)
                self.config_path.parent.mkdir(parents=True, exist_ok=True)
                temporary = self.config_path.with_suffix(".tmp")
                temporary.write_text(json.dumps({"model_path": str(candidate)}), encoding="utf-8")
                temporary.replace(self.config_path)
                self.core.model_provider = provider
                self.core.model_error = None
            return {"ok": True, "name": candidate.name}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def start_library_model_load(self, name: str) -> dict:
        """Start model initialization in a background thread and return immediately."""
        with self._load_lock:
            if self._load_status.get("state") == "loading":
                return {"ok": False, "error": "Ya hay un modelo cargándose."}
            self._load_status = {"state": "loading", "name": name, "error": None}

        def worker() -> None:
            try:
                result = self.load_library_model(name)
            except Exception as exc:
                result = {"ok": False, "error": str(exc)}
            with self._load_lock:
                self._load_status = {
                    "state": "ready" if result.get("ok") else "error",
                    "name": result.get("name") if result.get("ok") else name,
                    "error": result.get("error"),
                }

        thread = threading.Thread(target=worker, name="nexora-model-loader", daemon=True)
        thread.start()
        return {"ok": True, "state": "loading", "name": name}

    def get_model_load_status(self) -> dict:
        """Return a snapshot of the latest background model-load operation."""
        with self._load_lock:
            return dict(self._load_status)

    def open_models_folder(self) -> dict:
        """Create and open the local model library folder in the system file manager."""
        try:
            self.models_dir.mkdir(parents=True, exist_ok=True)
            if sys.platform == "win32":
                os.startfile(str(self.models_dir))
            elif sys.platform == "darwin":
                import subprocess
                subprocess.Popen(["open", str(self.models_dir)])
            else:
                import subprocess
                subprocess.Popen(["xdg-open", str(self.models_dir)])
            return {"ok": True, "folder": str(self.models_dir)}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def launch_media_setup(self) -> dict:
        """Launch the bundled, read-only Windows ComfyUI preparation assistant."""
        if sys.platform != "win32":
            return {"ok": False, "error": "El asistente multimedia está disponible en la aplicación Windows."}
        script = _media_setup_script_path()
        if not script.is_file():
            return {"ok": False, "error": "No se encontró el asistente multimedia incluido en esta instalación."}
        try:
            subprocess.Popen(
                ["powershell.exe", "-NoLogo", "-NoProfile", "-File", str(script)],
                creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0),
                close_fds=True,
            )
            return {"ok": True, "launched": True}
        except OSError as exc:
            return {"ok": False, "error": f"No se pudo abrir PowerShell: {exc}"}

    def get_system_metrics(self) -> dict:
        """Return measured local CPU/RAM metrics without guessing GPU usage."""
        return get_system_metrics()

    def get_remote_connection_status(self) -> dict:
        """Expose relay readiness without ever initiating remote networking."""
        try:
            return RelayConnector(RelayConfig.from_env()).start()
        except ValueError:
            return {
                "state": "invalid_configuration",
                "requested": False,
                "configured": False,
                "network_started": False,
                "reason": "La configuración del relay no es válida; la conexión remota permanece bloqueada.",
            }

    def get_model_info(self) -> dict:
        provider = getattr(self.core, "model_provider", None)
        if provider is None:
            return {"ready": False, "name": None, "gpu_offload_supported": False,
                    "gpu_layers": 0, "backend_status": "no_model",
                    "acceleration_status": "not_active", "context_size": None}
        try:
            config = json.loads(self.config_path.read_text(encoding="utf-8"))
            name = Path(config.get("model_path", "")).name or "Modelo local"
        except (OSError, json.JSONDecodeError, TypeError):
            name = "Modelo local"
        return {
            "ready": True,
            "name": name,
            "context_size": getattr(provider, "context_size", 4096),
            "cpu_threads": getattr(provider, "cpu_threads", 0),
            "batch_size": getattr(provider, "batch_size", None),
            "gpu_layers": getattr(provider, "gpu_layers", 0),
            "gpu_layers_requested": getattr(provider, "gpu_layers_requested", getattr(provider, "gpu_layers", 0)),
            "gpu_layer_strategy": getattr(provider, "gpu_layer_strategy", "Configuración manual."),
            "gpu_offload_supported": bool(getattr(provider, "gpu_offload_supported", False)),
            "backend_status": "gpu_backend_available" if getattr(provider, "gpu_offload_supported", False) else "cpu_only",
            "acceleration_status": (
                "gpu_offload_requested" if getattr(provider, "gpu_layers", 0) != 0 and getattr(provider, "gpu_offload_supported", False)
                else "backend_ready_not_requested" if getattr(provider, "gpu_offload_supported", False)
                else "cpu_only"
            ),
        }

    def unload_model(self) -> dict:
        with self._lock:
            try:
                self.config_path.unlink(missing_ok=True)
            except OSError as exc:
                return {"ok": False, "error": str(exc)}
            self.core.model_provider = None
            self.core.model_error = None
        return {"ok": True}


def _load_saved_model(core) -> None:
    config_path = default_data_dir() / "settings.json"
    if not config_path.is_file():
        return
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
        model_path = config.get("model_path")
        if isinstance(model_path, str) and model_path:
            saved_path = Path(model_path)
            resource_check = _check_model_resources(saved_path)
            if not resource_check["ok"]:
                raise RuntimeError(resource_check["error"])
            settings = core.store.get_settings()
            provider = LlamaCppProvider(
                model_path,
                int(settings.get("context_size", 4096)),
                gpu_layers=int(settings.get("gpu_layers", 0)),
            )
            configure_provider(provider, settings)
            core.model_provider = provider
            core.model_error = None
    except Exception as exc:
        core.model_provider = None
        core.model_error = str(exc)


def _web_directory() -> Path:
    bundle_root = getattr(sys, "_MEIPASS", None)
    if bundle_root:
        return Path(bundle_root) / "web"
    return Path(__file__).resolve().parents[2] / "web"


def _stop_server(server, thread: threading.Thread | None) -> None:
    """Stop a serving HTTP server and release its socket, including partial startup."""
    if server is None:
        return
    try:
        if thread is not None and thread.is_alive():
            server.shutdown()
            thread.join(timeout=5)
    finally:
        try:
            server.server_close()
        finally:
            provider = getattr(server, "model_provider", None)
            close_model = getattr(provider, "close", None)
            if callable(close_model):
                close_model()


def _stop_local_servers(core, core_thread, web_server=None, web_thread=None) -> None:
    """Release both localhost listeners even when desktop startup fails midway."""
    try:
        _stop_server(web_server, web_thread)
    finally:
        _stop_server(core, core_thread)


def main() -> None:
    try:
        import webview
    except ImportError as exc:
        raise SystemExit('Desktop dependencies missing. Install with: pip install -e ".[desktop,local-model]"') from exc

    web_dir = _web_directory()
    if not (web_dir / "index.html").is_file():
        raise SystemExit("NEXORA web interface was not found in this installation.")

    token = secrets.token_urlsafe(40)
    os.environ["NEXORA_LOCAL_TOKEN"] = token
    os.environ["NEXORA_ALLOWED_ORIGIN"] = "http://127.0.0.1:5173"

    core = None
    core_thread = None
    web_server = None
    web_thread = None
    try:
        try:
            core = build_server()
        except OSError as exc:
            raise SystemExit(
                "No se pudo iniciar NEXORA Core en 127.0.0.1:8765. "
                "Comprueba si otra instancia de NEXORA está abierta o si el puerto está ocupado."
            ) from exc
        _load_saved_model(core)
        core_thread = threading.Thread(target=core.serve_forever, name="nexora-core-http", daemon=True)
        core_thread.start()

        handler = partial(QuietStaticHandler, directory=str(web_dir))
        try:
            web_server = ThreadingHTTPServer(("127.0.0.1", 5173), handler)
        except OSError as exc:
            raise SystemExit(
                "No se pudo iniciar la interfaz en 127.0.0.1:5173. "
                "Cierra la aplicación que esté usando ese puerto e inténtalo de nuevo."
            ) from exc
        web_thread = threading.Thread(target=web_server.serve_forever, name="nexora-web-http", daemon=True)
        web_thread.start()

        bridge = DesktopBridge(core)
        window = webview.create_window(
            "NEXORA AI", "http://127.0.0.1:5173",
            width=1280, height=820, min_size=(900, 620), js_api=bridge,
        )

        def provide_token() -> None:
            window.evaluate_js("window.nexoraSetDesktopToken(" + json.dumps(token) + ")")

        window.events.loaded += provide_token
        webview.start()
    finally:
        _stop_local_servers(core, core_thread, web_server, web_thread)


if __name__ == "__main__":
    main()
