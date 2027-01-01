"""Curated, non-executable media workflow blueprints.

These entries describe workflow families only. They deliberately do not ship
ComfyUI API graphs or claim model/node compatibility without a local preflight.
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
