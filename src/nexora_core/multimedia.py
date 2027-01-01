"""Local ComfyUI bridge for user-supplied image and video workflows.

NEXORA does not bundle generative weights. A local ComfyUI installation and
compatible workflows are required; all network access is restricted to loopback.
"""
from __future__ import annotations

import json
import mimetypes
import os
import secrets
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


def _request_json(path: str, timeout: int = 8) -> Any:
    """Read a bounded JSON value from the local ComfyUI API."""
    request = urllib.request.Request(_base_url() + path, headers={"Accept": "application/json"})
    try:
        with _open_local(request, timeout=timeout) as response:
            raw = response.read(MAX_WORKFLOW_BYTES + 1)
        if len(raw) > MAX_WORKFLOW_BYTES:
            raise MediaEngineError("La respuesta del motor multimedia supera el límite permitido.")
        return json.loads(raw.decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise MediaEngineError("No se pudo consultar ComfyUI local. Comprueba que esté iniciado.") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MediaEngineError("ComfyUI devolvió una respuesta no válida.") from exc


def check_workflow_dependencies(kind: str, workflow: dict[str, Any]) -> dict[str, Any]:
    """Inspect and compare a workflow with local ComfyUI model and node catalogs."""
    report = inspect_workflow(kind, workflow)
    status = engine_status()
    if not status.get("available"):
        return {"available": False, "models": [], "nodes": [],
                "message": "ComfyUI no está disponible; no se pudo comprobar el inventario local."}
    folder_by_input = {
        "ckpt_name": "checkpoints", "checkpoint": "checkpoints",
        "lora_name": "loras", "vae_name": "vae",
        "unet_name": "diffusion_models", "model_name": "checkpoints",
        "control_net_name": "controlnet", "embedding": "embeddings",
        "upscale_model": "upscale_models"
    }
    folders: dict[str, set[str]] = {}
    model_results = []
    for reference in report.get("model_references", [])[:100]:
        input_name = str(reference.get("input", "")).lower()
        folder = folder_by_input.get(input_name)
        if folder is None:
            model_results.append({**reference, "status": "unknown",
                                  "detail": "No se pudo asociar esta entrada a una carpeta estándar."})
            continue
        if folder not in folders:
            try:
                listing = _request_json("/models/" + quote(folder, safe=""))
                folders[folder] = {str(item).replace("\\", "/").split("/")[-1].casefold()
                                   for item in listing if isinstance(item, str)} if isinstance(listing, list) else set()
            except MediaEngineError:
                folders[folder] = set()
        found = str(reference.get("value", "")).replace("\\", "/").split("/")[-1].casefold()
        model_results.append({**reference,
            "status": "available" if found in folders[folder] else "missing_or_unverified",
            "detail": "Encontrado en el catálogo local." if found in folders[folder]
                      else "No aparece en el catálogo consultado; revisa carpeta, subcarpeta o nombre."})
    node_results = []
    for class_type in report.get("node_types", [])[:200]:
        try:
            info = _request_json("/object_info/" + quote(str(class_type), safe=""))
            # ComfyUI versions differ: /object_info/<class> may return either
            # a class-keyed mapping or the node schema directly.
            wrapped = isinstance(info, dict) and str(class_type) in info
            exists = isinstance(info, dict) and (wrapped or "input" in info)
            node_info = info.get(str(class_type), {}) if wrapped else (info if exists else {})
            schema = node_info.get("input", {}) if isinstance(node_info, dict) else {}
            required = schema.get("required") if isinstance(schema, dict) else None
            matching_nodes = [
                (str(node_id), node.get("inputs", {}))
                for node_id, node in workflow.items()
                if isinstance(node, dict) and str(node.get("class_type")) == str(class_type)
            ]
            if isinstance(required, dict) and matching_nodes:
                missing_by_node = {
                    node_id: sorted(str(name) for name in required if name not in inputs)
                    for node_id, inputs in matching_nodes if isinstance(inputs, dict)
                }
                missing_by_node = {node_id: names for node_id, names in missing_by_node.items() if names}
                missing = sorted({name for names in missing_by_node.values() for name in names})
                compatibility = "incompatible" if missing_by_node else "compatible"
            else:
                missing = []
                missing_by_node = {}
                compatibility = "unknown"
            node_results.append({
                "class_type": str(class_type),
                "status": "available" if exists else "unknown",
                "compatibility": compatibility,
                "missing_required_inputs": missing,
                "missing_by_node": missing_by_node,
                "detail": ("Faltan entradas obligatorias: " + ", ".join(missing))
                    if missing else ("Entradas obligatorias presentes." if compatibility == "compatible"
                                     else "ComfyUI no expuso un esquema verificable para este nodo.")
            })
        except MediaEngineError:
            node_results.append({"class_type": str(class_type), "status": "unknown",
                                 "compatibility": "unknown", "missing_required_inputs": [],
                                 "detail": "No se pudo consultar el esquema del nodo."})
    return {
        "available": True, "provider": "ComfyUI", "local_only": True,
        "models": model_results, "nodes": node_results,
        "summary": {
            "models_found": sum(item["status"] == "available" for item in model_results),
            "models_unverified": sum(item["status"] != "available" for item in model_results),
            "nodes_found": sum(item["status"] == "available" for item in node_results),
            "nodes_unverified": sum(item["status"] != "available" for item in node_results),
            "nodes_incompatible": sum(item.get("compatibility") == "incompatible" for item in node_results),
            "nodes_schema_unverified": sum(item.get("compatibility") == "unknown" for item in node_results)
        },
        "limitations": [
            "Un modelo no encontrado puede estar en otra carpeta o usar un nombre distinto; no se descarga automáticamente.",
            "ComfyUI puede no exponer información completa de todos los nodos o catálogos.",
            "La presencia de un nodo o archivo no garantiza compatibilidad de versiones, arquitectura o memoria GPU."
        ]
    }


def build_media_setup_plan(kind: str, workflow: dict[str, Any]) -> dict[str, Any]:
    """Build a read-only, workflow-specific setup plan from local dependency checks."""
    dependencies = check_workflow_dependencies(kind, workflow)
    inspection = inspect_workflow(kind, workflow)
    steps: list[dict[str, str]] = []

    if not dependencies.get("available"):
        steps.append({
            "id": "comfyui",
            "status": "required",
            "title": "Instalar o iniciar ComfyUI local",
            "detail": "NEXORA no pudo consultar ComfyUI en este equipo. Instala ComfyUI siguiendo su documentación oficial y arráncalo en localhost:8188.",
        })
    else:
        steps.append({
            "id": "comfyui",
            "status": "complete",
            "title": "ComfyUI local detectado",
            "detail": "El motor respondió a la API local. Esto no confirma que el workflow pueda generar correctamente.",
        })

    for index, model in enumerate(dependencies.get("models", [])[:100]):
        status = model.get("status")
        if status == "available":
            continue
        value = str(model.get("value", "Referencia de modelo"))[:240]
        steps.append({
            "id": "model-" + str(index),
            "status": "manual_review",
            "title": "Revisar modelo: " + value,
            "detail": str(model.get("detail", "Confirma el modelo y su carpeta en ComfyUI."))[:500]
                + " Añádelo únicamente desde una fuente confiable y vuelve a comprobar el inventario.",
        })

    for index, node in enumerate(dependencies.get("nodes", [])[:200]):
        class_type = str(node.get("class_type", "Nodo desconocido"))[:160]
        if node.get("status") != "available":
            steps.append({
                "id": "node-" + str(index),
                "status": "manual_review",
                "title": "Verificar nodo o extensión: " + class_type,
                "detail": "No se confirmó este tipo de nodo en la API local. Revisa si pertenece a ComfyUI estándar o a una extensión; verifica su fuente, compatibilidad y versión antes de instalar.",
            })
        elif node.get("compatibility") == "incompatible":
            missing = "; ".join(
                "nodo " + node_id + ": " + ", ".join(names)
                for node_id, names in node.get("missing_by_node", {}).items()
            ) or ", ".join(node.get("missing_required_inputs", []))
            steps.append({
                "id": "node-inputs-" + str(index),
                "status": "required",
                "title": "Completar entradas del nodo: " + class_type,
                "detail": "El workflow no incluye estas entradas obligatorias según el esquema local: " + missing + ". Edita el workflow en ComfyUI y vuelve a analizarlo.",
            })
        elif node.get("compatibility") != "compatible":
            steps.append({
                "id": "node-schema-" + str(index),
                "status": "manual_review",
                "title": "Revisar entradas del nodo: " + class_type,
                "detail": "El nodo existe, pero ComfyUI no expuso un esquema verificable de sus entradas obligatorias. Comprueba el workflow en ComfyUI antes de considerarlo listo.",
            })

    for candidate in inspection.get("custom_node_candidates", [])[:100]:
        if not any(candidate == item.get("class_type") for item in dependencies.get("nodes", [])):
            continue
        if not any(candidate in step["title"] for step in steps):
            steps.append({
                "id": "extension-" + str(len(steps)),
                "status": "manual_review",
                "title": "Revisar posible extensión: " + str(candidate)[:160],
                "detail": "El nombre parece corresponder a un nodo externo. La clasificación es heurística; verifica su origen y requisitos antes de instalar.",
            })

    complete = bool(dependencies.get("available")) and not any(
        item.get("status") != "available" for item in dependencies.get("models", [])
    ) and not any(
        item.get("status") != "available" or item.get("compatibility") != "compatible"
        for item in dependencies.get("nodes", [])
    )
    if complete:
        steps.append({
            "id": "validation",
            "status": "next",
            "title": "Probar el workflow en ComfyUI",
            "detail": "Las dependencias visibles están presentes. Ejecuta primero una prueba pequeña en ComfyUI y revisa la salida antes de usar trabajos grandes.",
        })
    else:
        steps.append({
            "id": "recheck",
            "status": "next",
            "title": "Volver a comprobar las dependencias",
            "detail": "Después de resolver las revisiones manuales, ejecuta de nuevo el diagnóstico desde NEXORA.",
        })

    return {
        "kind": kind,
        "available": dependencies.get("available", False),
        "read_only": True,
        "installation_performed": False,
        "status": "ready_to_test" if complete else "setup_required",
        "steps": steps[:202],
        "dependency_summary": dependencies.get("summary", {
            "models_found": 0, "models_unverified": len(dependencies.get("models", [])),
            "nodes_found": 0, "nodes_unverified": len(dependencies.get("nodes", [])),
        }),
        "limitations": [
            "Este plan no instala software, extensiones ni modelos y no ejecuta comandos.",
            "La detección de nombres y nodos no garantiza compatibilidad de versiones, memoria GPU ni calidad de generación.",
            "Las extensiones de ComfyUI ejecutan código local; revisa su procedencia antes de instalarlas.",
            "La comprobación solo ve los catálogos que ComfyUI expone; las rutas alternativas pueden requerir revisión manual.",
        ],
    }


def engine_status() -> dict[str, Any]:
    try:
        _request("/system_stats")
        return {"available": True, "provider": "ComfyUI", "local_only": True,
                "capabilities": ["image", "video"],
                "note": "La disponibilidad real depende de los workflows y modelos instalados."}
    except MediaEngineError as exc:
        return {"available": False, "provider": "ComfyUI", "local_only": True,
                "capabilities": ["image", "video"], "error": str(exc)}



def engine_diagnostics() -> dict[str, Any]:
    """Read local ComfyUI system and common model catalogs without changing them."""
    try:
        stats = _request_json("/system_stats")
    except MediaEngineError as exc:
        return {
            "available": False,
            "provider": "ComfyUI",
            "local_only": True,
            "error": str(exc),
            "devices": [],
            "models": [],
            "limitations": ["ComfyUI no respondió; no se pudo consultar el inventario local."],
        }

    system = stats.get("system", {}) if isinstance(stats, dict) else {}
    raw_devices = stats.get("devices", []) if isinstance(stats, dict) else []
    devices = []
    if isinstance(raw_devices, list):
        for item in raw_devices[:16]:
            if not isinstance(item, dict):
                continue
            device = {"name": str(item.get("name") or "Dispositivo sin nombre")[:160]}
            for source, target in (("type", "type"), ("vram_total", "vram_total_bytes"),
                                   ("vram_free", "vram_free_bytes")):
                value = item.get(source)
                if isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0:
                    device[target] = int(value)
                elif source == "type" and isinstance(value, str):
                    device[target] = value[:80]
            devices.append(device)

    folders = (
        ("checkpoints", "Checkpoints"),
        ("loras", "LoRA"),
        ("vae", "VAE"),
        ("diffusion_models", "Modelos de difusión"),
        ("controlnet", "ControlNet"),
        ("embeddings", "Embeddings"),
        ("upscale_models", "Upscalers"),
    )
    models = []
    for folder, label in folders:
        try:
            listing = _request_json("/models/" + quote(folder, safe=""))
            if isinstance(listing, list):
                names = [str(value)[:240] for value in listing if isinstance(value, str)]
                models.append({"folder": folder, "label": label, "status": "available",
                               "count": len(names), "examples": names[:5]})
            else:
                models.append({"folder": folder, "label": label, "status": "unknown",
                               "count": None, "examples": []})
        except MediaEngineError:
            models.append({"folder": folder, "label": label, "status": "unknown",
                           "count": None, "examples": []})

    return {
        "available": True,
        "provider": "ComfyUI",
        "local_only": True,
        "system": {
            "comfyui_version": str(system.get("comfyui_version", ""))[:80],
            "python_version": str(system.get("python_version", ""))[:80],
        },
        "devices": devices,
        "models": models,
        "limitations": [
            "El inventario muestra solo los catálogos expuestos por ComfyUI; una carpeta alternativa puede no aparecer aquí.",
            "La presencia de un modelo o dispositivo no garantiza que un workflow concreto funcione ni que quepa en la VRAM.",
            "Esta consulta es de solo lectura: no descarga modelos, no instala nodos y no inicia generaciones.",
        ],
    }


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


def inspect_workflow(kind: str, workflow: dict[str, Any]) -> dict[str, Any]:
    """Return a bounded, read-only compatibility report for an API workflow."""
    validation = validate_workflow(kind, workflow)
    node_types: list[str] = []
    model_references: list[dict[str, str]] = []
    possible_components: dict[str, list[str]] = {
        "checkpoint_loaders": [], "samplers": [], "latent_or_image_inputs": [],
        "video_nodes": [], "output_nodes": [],
    }
    linked_inputs = 0
    external_candidates: list[str] = []
    role_patterns = {
        "checkpoint_loaders": ("checkpointloader", "uncheckpointloader", "diffusionmodelload"),
        "samplers": ("ksampler", "sampler", "samplercustom"),
        "latent_or_image_inputs": ("emptylatent", "latentimage", "loadimage", "imagebatch"),
        "video_nodes": ("video", "images_to_video", "videocombine", "vhs_"),
        "output_nodes": ("saveimage", "savevideo", "videocombine", "saveanimated"),
    }
    known_core_prefixes = ("clip", "vae", "ksampler", "checkpoint", "unet",
                           "emptylatent", "latent", "loadimage", "saveimage",
                           "previewimage", "conditioning", "controlnet", "lora",
                           "upscale", "image", "video", "loadvideo", "savevideo")
    for node_id, node in workflow.items():
        class_type = node.get("class_type")
        if isinstance(class_type, str) and class_type:
            if class_type not in node_types:
                node_types.append(class_type)
            lowered = class_type.lower()
            for role, patterns in role_patterns.items():
                if any(pattern in lowered for pattern in patterns):
                    possible_components[role].append(str(node_id) + " · " + class_type)
            compact = lowered.replace("_", "").replace("-", "")
            if not compact.startswith(known_core_prefixes):
                external_candidates.append(class_type)
        inputs = node.get("inputs", {})
        if not isinstance(inputs, dict):
            continue
        for input_name, value in inputs.items():
            if isinstance(value, list) and len(value) == 2 and isinstance(value[0], (str, int)):
                linked_inputs += 1
            if not isinstance(value, str):
                continue
            key = str(input_name).lower()
            extension = value.lower().rsplit(".", 1)[-1] if "." in value else ""
            if (any(token in key for token in ("ckpt", "checkpoint", "lora", "model", "unet", "vae"))
                    or extension in {"safetensors", "ckpt", "pt", "pth", "gguf"}):
                if len(value) <= 240 and not any(item["value"] == value for item in model_references):
                    model_references.append({"node_id": str(node_id), "input": str(input_name),
                                             "value": value})
    return {
        "valid": True, "kind": kind, "node_count": validation["nodes"],
        "prompt_nodes": validation["prompt_nodes"], "node_types": sorted(node_types),
        "linked_inputs": linked_inputs, "model_references": model_references[:100],
        "possible_components": possible_components,
        "custom_node_candidates": sorted(external_candidates),
        "limitations": [
            "Las referencias de modelos son nombres encontrados en el JSON; no confirman que estén instalados.",
            "Los tipos de nodos externos son candidatos heurísticos; no confirman dependencias ni versiones.",
            "La compatibilidad real solo se confirma al cargar el workflow en ComfyUI con sus modelos y extensiones."
        ]
    }


def apply_media_preset(workflow: dict[str, Any], settings: dict[str, Any],
                       node_mapping: dict[str, dict[str, str]]) -> dict[str, Any]:
    """Apply only explicit, validated preset-to-node/input mappings to a copy."""
    validate_workflow("image" if "frames" not in settings else "video", workflow)
    if not isinstance(node_mapping, dict) or len(node_mapping) > 16:
        raise MediaEngineError("El mapa de nodos debe ser un objeto con hasta 16 asignaciones.")
    allowed = {"aspect_ratio", "width", "height", "steps", "cfg", "sampler", "seed", "frames"}
    if set(node_mapping) - allowed or set(node_mapping) - set(settings):
        raise MediaEngineError("El mapa contiene un parámetro que no existe en el preset.")
    updated = json.loads(json.dumps(workflow))
    occupied: set[tuple[str, str]] = set()
    for setting, target in node_mapping.items():
        if not isinstance(target, dict) or set(target) != {"node_id", "input"}:
            raise MediaEngineError(f"La asignación de {setting} debe indicar node_id e input.")
        node_id, input_name = target["node_id"], target["input"]
        if not isinstance(node_id, str) or not isinstance(input_name, str):
            raise MediaEngineError("Los identificadores de nodo y entrada deben ser texto.")
        node = updated.get(node_id)
        if not isinstance(node, dict) or not isinstance(node.get("inputs"), dict):
            raise MediaEngineError(f"No existe el nodo {node_id} o no contiene entradas.")
        inputs = node["inputs"]
        if input_name not in inputs:
            raise MediaEngineError(f"El nodo {node_id} no contiene la entrada {input_name}.")
        destination = (node_id, input_name)
        if destination in occupied:
            raise MediaEngineError("Dos parámetros no pueden modificar la misma entrada.")
        occupied.add(destination)
        current = inputs[input_name]
        value = settings[setting]
        if setting == "seed" and value == -1:
            value = secrets.randbelow(2**64)
        if setting == "sampler" or setting == "aspect_ratio":
            if not isinstance(current, str):
                raise MediaEngineError(f"La entrada {node_id}.{input_name} no es texto.")
        elif isinstance(current, bool) or not isinstance(current, (int, float)):
            raise MediaEngineError(f"La entrada {node_id}.{input_name} no es numérica.")
        inputs[input_name] = value
    return updated


def submit_workflow(kind: str, prompt: str, workflow: dict[str, Any],
                    preset_settings: dict[str, Any] | None = None,
                    node_mapping: dict[str, dict[str, str]] | None = None) -> dict[str, Any]:
    """Queue a caller-provided ComfyUI API workflow with a prompt placeholder."""
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > MAX_PROMPT_CHARS:
        raise MediaEngineError("La descripción debe contener entre 1 y 4000 caracteres.")
    validate_workflow(kind, workflow)
    prepared = workflow
    if preset_settings is not None or node_mapping is not None:
        validated = validate_media_preset(kind, preset_settings)
        mapping = node_mapping if node_mapping is not None else validated["settings"].get("node_mapping", {})
        prepared = apply_media_preset(workflow, validated["settings"], mapping)
    result = _request("/prompt", {"prompt": _replace_prompt(prepared, prompt.strip())}, timeout=20)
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


def _queue_position(job_id: str) -> dict[str, Any]:
    """Return an honest queue state from ComfyUI's queue snapshot."""
    queue = _request("/queue")
    running = queue.get("queue_running", [])
    pending = queue.get("queue_pending", [])
    running = running if isinstance(running, list) else []
    pending = pending if isinstance(pending, list) else []
    for entry in running:
        if isinstance(entry, list) and len(entry) > 1 and entry[1] == job_id:
            return {"status": "running", "queue_position": 0, "queue_total": len(running) + len(pending)}
    for index, entry in enumerate(pending):
        if isinstance(entry, list) and len(entry) > 1 and entry[1] == job_id:
            return {"status": "queued", "queue_position": index + 1, "queue_total": len(running) + len(pending)}
    return {"status": "running", "queue_position": None, "queue_total": len(running) + len(pending)}


def validate_media_preset(kind: str, settings: dict[str, Any]) -> dict[str, Any]:
    """Validate descriptive preferences without editing workflow nodes."""
    if not isinstance(kind, str) or kind not in {"image", "video"} or not isinstance(settings, dict):
        raise MediaEngineError("Preset multimedia no válido.")
    allowed = {"aspect_ratio", "width", "height", "steps", "cfg", "sampler", "seed"}
    if kind == "video":
        allowed.add("frames")
    allowed.add("node_mapping")
    if set(settings) - allowed:
        raise MediaEngineError("El preset contiene parámetros desconocidos.")
    ratio = settings.get("aspect_ratio", "16:9")
    if not isinstance(ratio, str) or ratio not in {"1:1", "4:3", "3:2", "16:9", "9:16", "21:9"}:
        raise MediaEngineError("Relación de aspecto no permitida.")
    clean: dict[str, Any] = {"aspect_ratio": ratio}
    for key in ("width", "height"):
        value = settings.get(key, 1024)
        if isinstance(value, bool) or not isinstance(value, int) or not 256 <= value <= 4096 or value % 64:
            raise MediaEngineError(f"{key} debe ser múltiplo de 64 entre 256 y 4096.")
        clean[key] = value
    steps = settings.get("steps", 30)
    if isinstance(steps, bool) or not isinstance(steps, int) or not 1 <= steps <= 150:
        raise MediaEngineError("steps debe ser un entero entre 1 y 150.")
    clean["steps"] = steps
    cfg = settings.get("cfg", 7.0)
    if isinstance(cfg, bool) or not isinstance(cfg, (int, float)) or not 0 <= cfg <= 30:
        raise MediaEngineError("CFG debe estar entre 0 y 30.")
    clean["cfg"] = float(cfg)
    sampler = settings.get("sampler", "euler")
    if not isinstance(sampler, str) or not sampler.strip() or len(sampler) > 80:
        raise MediaEngineError("Sampler debe contener entre 1 y 80 caracteres.")
    clean["sampler"] = sampler.strip()
    seed = settings.get("seed", -1)
    if isinstance(seed, bool) or not isinstance(seed, int) or not -1 <= seed <= 9007199254740991:
        raise MediaEngineError("Seed debe ser -1 (aleatoria) o un entero no negativo.")
    clean["seed"] = seed
    if kind == "video":
        frames = settings.get("frames", 49)
        if isinstance(frames, bool) or not isinstance(frames, int) or not 1 <= frames <= 240:
            raise MediaEngineError("La cantidad de frames debe estar entre 1 y 240.")
        clean["frames"] = frames
    mapping = settings.get("node_mapping", {})
    mapping_fields = {"aspect_ratio", "width", "height", "steps", "cfg", "sampler", "seed", "frames"}
    if not isinstance(mapping, dict) or len(mapping) > 16 or set(mapping) - mapping_fields:
        raise MediaEngineError("El mapa de nodos del preset no es válido.")
    for field, target in mapping.items():
        if field not in clean or not isinstance(target, dict) or set(target) != {"node_id", "input"}:
            raise MediaEngineError(f"La asignación de {field} no es válida para este preset.")
        if (not isinstance(target["node_id"], str) or not target["node_id"] or len(target["node_id"]) > 64
                or not isinstance(target["input"], str) or not target["input"] or len(target["input"]) > 80):
            raise MediaEngineError(f"La asignación de {field} contiene un nodo o entrada no válidos.")
    clean["node_mapping"] = mapping
    return {"valid": True, "kind": kind, "settings": clean}


def job_status(job_id: str) -> dict[str, Any]:
    if not isinstance(job_id, str) or not job_id or len(job_id) > 128 or any(
            char not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_" for char in job_id):
        raise MediaEngineError("Identificador de tarea no válido.")
    try:
        history = _request("/history/" + quote(job_id, safe=""))
    except MediaEngineError:
        try:
            queue_state = _queue_position(job_id)
        except MediaEngineError:
            queue_state = {"status": "unknown", "queue_position": None, "queue_total": None,
                           "engine_reachable": False}
        return {"job_id": job_id, **queue_state, "outputs": [], "local_only": True}
    item = history.get(job_id)
    if not isinstance(item, dict):
        try:
            queue_state = _queue_position(job_id)
        except MediaEngineError:
            queue_state = {"status": "unknown", "queue_position": None, "queue_total": None,
                           "engine_reachable": False}
        return {"job_id": job_id, **queue_state, "outputs": [], "local_only": True}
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
    if status_text == "success":
        final_status = "completed"
    elif status_text in {"error", "failed", "interrupted"}:
        final_status = "failed"
    else:
        final_status = str(status_text)
    return {"job_id": job_id, "status": final_status,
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
