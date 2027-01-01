"""Curated media workflow blueprints and a standard-node starter graph.

The starter graph is generated only for a checkpoint verified in the local
ComfyUI catalog; runtime compatibility still requires a real local test.
"""
from __future__ import annotations

def list_workflow_blueprints(kind: str | None = None) -> list[dict]:
    """Return bounded metadata for workflow families supported by the studio."""
    entries = [
        {
            "id": "image-sdxl-standard",
            "kind": "image",
            "title": "Imagen SDXL · calidad general",
            "description": "Blueprint para generación de imagen de propósito general con un checkpoint SDXL.",
            "model_family": "SDXL",
            "typical_resolution": "1024 px en el lado corto; ajustar según VRAM y workflow",
            "node_families": ["CheckpointLoaderSimple", "CLIPTextEncode", "EmptyLatentImage", "KSampler", "VAEDecode", "SaveImage"],
            "requirements": ["Checkpoint SDXL con licencia revisada", "VAE si el checkpoint no lo integra", "Workflow API exportado desde ComfyUI"],
            "hardware_notes": "En AMD Radeon RX 7900 XTX, verificar backend AMD/ROCm y memoria disponible; empezar con resolución moderada.",
            "verification": "blueprint_only",
        },
        {
            "id": "image-sd15-light",
            "kind": "image",
            "title": "Imagen SD 1.5 · ligero",
            "description": "Blueprint de menor resolución para pruebas iniciales y equipos con menor presupuesto de memoria.",
            "model_family": "Stable Diffusion 1.5",
            "typical_resolution": "512 × 512 como punto de partida",
            "node_families": ["CheckpointLoaderSimple", "CLIPTextEncode", "EmptyLatentImage", "KSampler", "VAEDecode", "SaveImage"],
            "requirements": ["Checkpoint SD 1.5 con licencia revisada", "Workflow API exportado desde ComfyUI"],
            "hardware_notes": "No garantiza mayor velocidad; depende del modelo, backend, sampler y configuración.",
            "verification": "blueprint_only",
        },
        {
            "id": "video-comfyui-extension",
            "kind": "video",
            "title": "Vídeo · workflow de extensión",
            "description": "Blueprint para vídeo mediante una arquitectura de nodos de vídeo instalada en ComfyUI.",
            "model_family": "Modelo de vídeo compatible con la extensión elegida",
            "typical_resolution": "Empezar con pocos frames y resolución reducida",
            "node_families": ["Load diffusion/video model", "Text/image conditioning", "Sampler", "Video combine/save"],
            "requirements": ["Workflow API real de la extensión", "Custom nodes y dependencias verificadas", "Pesos de modelo y licencia revisados"],
            "hardware_notes": "La generación de vídeo puede exigir mucha VRAM y almacenamiento; validar primero con un clip corto.",
            "verification": "blueprint_only",
        },
    ]
    if kind is not None:
        if kind not in {"image", "video"}:
            raise ValueError("El tipo debe ser image o video.")
        entries = [item for item in entries if item["kind"] == kind]
    return [dict(item) for item in entries]

def build_starter_image_workflow(checkpoint: str) -> dict:
    """Build a standard-node ComfyUI API graph for a confirmed local checkpoint."""
    if (not isinstance(checkpoint, str) or not checkpoint.strip() or len(checkpoint) > 240
            or checkpoint.startswith("/") or chr(92) in checkpoint
            or any(part in {"", ".", ".."} for part in checkpoint.split("/"))
            or any(ord(char) < 32 for char in checkpoint)):
        raise ValueError("Selecciona un nombre de checkpoint válido, sin rutas.")
    return {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": checkpoint}},
        "2": {"class_type": "CLIPTextEncode", "inputs": {"text": "{{PROMPT}}", "clip": ["1", 1]}},
        "3": {"class_type": "CLIPTextEncode", "inputs": {
            "text": "low quality, blurry, distorted, text artifacts, watermark", "clip": ["1", 1]}},
        "4": {"class_type": "EmptyLatentImage", "inputs": {
            "width": 1024, "height": 1024, "batch_size": 1}},
        "5": {"class_type": "KSampler", "inputs": {
            "seed": 0, "steps": 30, "cfg": 7.0, "sampler_name": "euler",
            "scheduler": "normal", "denoise": 1.0, "model": ["1", 0],
            "positive": ["2", 0], "negative": ["3", 0], "latent_image": ["4", 0]}},
        "6": {"class_type": "VAEDecode", "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
        "7": {"class_type": "SaveImage", "inputs": {"filename_prefix": "NEXORA", "images": ["6", 0]}},
    }


def starter_image_mapping() -> dict:
    """Explicit preset mappings for the built-in standard image graph."""
    return {
        "width": {"node_id": "4", "input": "width"},
        "height": {"node_id": "4", "input": "height"},
        "steps": {"node_id": "5", "input": "steps"},
        "cfg": {"node_id": "5", "input": "cfg"},
        "sampler": {"node_id": "5", "input": "sampler_name"},
        "seed": {"node_id": "5", "input": "seed"},
    }

