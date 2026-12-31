"""Local ComfyUI bridge for user-supplied image and video workflows.

NEXORA does not bundle generative weights. A local ComfyUI installation and
compatible workflows are required; all network access is restricted to loopback.
"""
from __future__ import annotations

import json
import mimetypes
import os
import urllib.error
import urllib.request
from typing import Any
from urllib.parse import quote, urlencode

MAX_WORKFLOW_BYTES = 2 * 1024 * 1024
MAX_PROMPT_CHARS = 4000
DEFAULT_URL = "http://127.0.0.1:8188"


class MediaEngineError(RuntimeError):
    """A safe, user-displayable media engine error."""


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Never allow a local ComfyUI endpoint to redirect requests elsewhere."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _open_local(request: urllib.request.Request, timeout: int):
    opener = urllib.request.build_opener(_NoRedirectHandler())
    return opener.open(request, timeout=timeout)


def _base_url() -> str:
    value = os.environ.get("NEXORA_COMFYUI_URL", DEFAULT_URL).strip().rstrip("/")
    # Deliberately disallow remote hosts, credentials, paths, query strings and HTTPS
    # to keep this first integration local-only and avoid forwarding prompts remotely.
    from urllib.parse import urlsplit
    parsed = urlsplit(value)
    if (parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}
            or parsed.username or parsed.password or parsed.path not in {"", "/"}
            or parsed.query or parsed.fragment):
        raise MediaEngineError("El motor multimedia debe estar en localhost (127.0.0.1:8188).")
    return value


def _request(path: str, payload: dict[str, Any] | None = None, timeout: int = 8) -> dict[str, Any]:
    url = _base_url() + path
    data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(url, data=data, headers={"Accept": "application/json",
        **({"Content-Type": "application/json"} if data is not None else {})})
    try:
        with _open_local(request, timeout=timeout) as response:
            raw = response.read(MAX_WORKFLOW_BYTES + 1)
        if len(raw) > MAX_WORKFLOW_BYTES:
            raise MediaEngineError("La respuesta del motor multimedia supera el límite permitido.")
        value = json.loads(raw.decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise MediaEngineError("No se pudo conectar con ComfyUI local. Comprueba que esté iniciado.") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MediaEngineError("ComfyUI devolvió una respuesta no válida.") from exc
    if not isinstance(value, dict):
        raise MediaEngineError("ComfyUI devolvió un formato inesperado.")
    return value


def engine_status() -> dict[str, Any]:
    try:
        _request("/system_stats")
        return {"available": True, "provider": "ComfyUI", "local_only": True,
                "capabilities": ["image", "video"],
                "note": "La disponibilidad real depende de los workflows y modelos instalados."}
    except MediaEngineError as exc:
        return {"available": False, "provider": "ComfyUI", "local_only": True,
                "capabilities": ["image", "video"], "error": str(exc)}


def _replace_prompt(value: Any, prompt: str) -> Any:
    if isinstance(value, dict):
        return {key: _replace_prompt(item, prompt) for key, item in value.items()}
    if isinstance(value, list):
        return [_replace_prompt(item, prompt) for item in value]
    if isinstance(value, str):
        return value.replace("{{PROMPT}}", prompt)
    return value


def validate_workflow(kind: str, workflow: dict[str, Any]) -> dict[str, Any]:
    """Validate the portable API graph before saving or submitting it."""
    if kind not in {"image", "video"}:
        raise MediaEngineError("El tipo debe ser image o video.")
    if not isinstance(workflow, dict) or not workflow or len(workflow) > 500:
        raise MediaEngineError("El workflow debe ser un grafo API JSON con entre 1 y 500 nodos.")
    encoded = json.dumps(workflow, ensure_ascii=False).encode("utf-8")
    if len(encoded) > MAX_WORKFLOW_BYTES:
        raise MediaEngineError("El workflow supera el límite de 2 MB.")
    prompt_nodes = []
    for node_id, node in workflow.items():
        if not isinstance(node_id, str) or not node_id or len(node_id) > 64 or not isinstance(node, dict):
            raise MediaEngineError("El workflow contiene un nodo no válido.")
        inputs = node.get("inputs")
        if not isinstance(inputs, dict):
            raise MediaEngineError("Cada nodo del workflow debe contener un objeto inputs.")
        if any("{{PROMPT}}" in item for item in _walk_strings(inputs)):
            prompt_nodes.append(node_id)
    if not prompt_nodes:
        raise MediaEngineError("El workflow debe incluir {{PROMPT}} dentro de inputs del prompt positivo.")
    return {"valid": True, "kind": kind, "nodes": len(workflow),
            "prompt_nodes": prompt_nodes, "size_bytes": len(encoded)}


def submit_workflow(kind: str, prompt: str, workflow: dict[str, Any]) -> dict[str, Any]:
    """Queue a caller-provided ComfyUI API workflow with a prompt placeholder."""
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > MAX_PROMPT_CHARS:
        raise MediaEngineError("La descripción debe contener entre 1 y 4000 caracteres.")
    validate_workflow(kind, workflow)
    result = _request("/prompt", {"prompt": _replace_prompt(workflow, prompt.strip())}, timeout=20)
    prompt_id = result.get("prompt_id")
    if not isinstance(prompt_id, str) or not prompt_id or len(prompt_id) > 128:
        raise MediaEngineError("ComfyUI no confirmó la creación de la tarea.")
    return {"job_id": prompt_id, "kind": kind, "status": "queued",
            "provider": "ComfyUI", "local_only": True}


def _walk_strings(value: Any):
    if isinstance(value, dict):
        for item in value.values():
            yield from _walk_strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _walk_strings(item)
    elif isinstance(value, str):
        yield value


def job_status(job_id: str) -> dict[str, Any]:
    if not isinstance(job_id, str) or not job_id or len(job_id) > 128 or any(
            char not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_" for char in job_id):
        raise MediaEngineError("Identificador de tarea no válido.")
    history = _request("/history/" + quote(job_id, safe=""))
    item = history.get(job_id)
    if not isinstance(item, dict):
        return {"job_id": job_id, "status": "running", "outputs": []}
    status = item.get("status", {})
    status_text = status.get("status_str", "completed") if isinstance(status, dict) else "completed"
    outputs = []
    for node in (item.get("outputs") or {}).values():
        if not isinstance(node, dict):
            continue
        for group in ("images", "gifs", "videos"):
            for output in node.get(group, []) if isinstance(node.get(group, []), list) else []:
                if isinstance(output, dict):
                    outputs.append({"type": group, "filename": output.get("filename"),
                                    "subfolder": output.get("subfolder", ""),
                                    "type_hint": output.get("type", "output")})
    return {"job_id": job_id, "status": "completed" if status_text == "success" else status_text,
            "outputs": outputs[:100], "local_only": True}


def fetch_output(job_id: str, output_index: int) -> tuple[bytes, str, str]:
    """Fetch only an output already listed in this job's ComfyUI history."""
    if not isinstance(output_index, int) or isinstance(output_index, bool) or not 0 <= output_index < 100:
        raise MediaEngineError("Índice de archivo no válido.")
    job = job_status(job_id)
    outputs = job.get("outputs", [])
    if job.get("status") != "completed" or output_index >= len(outputs):
        raise MediaEngineError("El archivo generado todavía no está disponible.")
    output = outputs[output_index]
    filename = output.get("filename")
    subfolder = output.get("subfolder", "")
    type_hint = output.get("type_hint", "output")
    if (not isinstance(filename, str) or not filename or filename in {".", ".."}
            or "/" in filename or "\\" in filename or "\x00" in filename):
        raise MediaEngineError("Nombre de archivo de salida no válido.")
    if (not isinstance(subfolder, str) or subfolder.startswith(("/", "\\\\"))
            or "\\" in subfolder or any(part in {".", ".."} for part in subfolder.split("/") if part)):
        raise MediaEngineError("Carpeta de salida no válida.")
    if type_hint != "output":
        raise MediaEngineError("Solo se permiten archivos de salida generados.")
    query = urlencode({"filename": filename, "subfolder": subfolder, "type": "output"})
    request = urllib.request.Request(_base_url() + "/view?" + query, headers={"Accept": "*/*"})
    try:
        with _open_local(request, timeout=30) as response:
            raw = response.read(100 * 1024 * 1024 + 1)
            content_type = response.headers.get_content_type()
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise MediaEngineError("No se pudo recuperar el archivo desde ComfyUI local.") from exc
    if len(raw) > 100 * 1024 * 1024:
        raise MediaEngineError("El archivo generado supera el límite de descarga de 100 MB.")
    if not raw:
        raise MediaEngineError("El archivo generado está vacío.")
    if content_type == "application/octet-stream":
        content_type = mimetypes.guess_type(filename)[0] or content_type
    allowed = {"image/png", "image/jpeg", "image/webp", "image/gif", "video/mp4", "video/webm"}
    if content_type not in allowed:
        raise MediaEngineError("El formato del archivo generado no está permitido para vista previa.")
    return raw, content_type, filename
