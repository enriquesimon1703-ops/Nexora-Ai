# NEXORA multimedia engine (early integration)

NEXORA's first generative-media bridge targets **ComfyUI running locally**. It does not download models or include model weights.

## Requirements

- Windows desktop running a local ComfyUI installation at `http://127.0.0.1:8188`.
- A compatible ComfyUI API workflow exported from ComfyUI.
- Image-generation workflows for still images; video workflows and their required custom nodes/models for video.
- Each workflow must contain the literal placeholder `{{PROMPT}}` in its positive text prompt field.

Optional environment variable: `NEXORA_COMFYUI_URL`. The first release intentionally accepts only loopback HTTP addresses; remote hosts are rejected so prompts are not silently sent to a cloud service.

## Core API

All routes require the NEXORA bearer token:

- `GET /api/v1/media/status` checks whether local ComfyUI is reachable.
- `POST /api/v1/media/jobs` accepts JSON: `{"kind":"image","prompt":"...","workflow":{...}}` (or `"video"`). The workflow is a ComfyUI API-format graph with `{{PROMPT}}` in its positive prompt node.
- `GET /api/v1/media/jobs/{job_id}` checks task status and returns local output metadata.
- `GET /api/v1/media/jobs/{job_id}/outputs/{index}` streams one validated output through the authenticated NEXORA API. The UI previews supported image/video formats and offers a download.

The UI now includes a basic creation panel, checks local engine availability, polls jobs, previews supported outputs, and offers downloads. It still does not provide a polished visual editor, workflow/model manager, built-in model installer, or bundled generation models. A successful queue response is not proof that a model finished rendering.

## Important limits

- Image and video quality depend on the workflow, checkpoint, LoRA/custom nodes, VRAM, and ComfyUI version.
- Video generation can require substantial GPU memory and time.
- NEXORA does not claim to train its own image/video foundation models.
- Requests to ComfyUI do not follow HTTP redirects, preventing a local endpoint from redirecting prompts or generated-file requests to another host.
- No remote API provider is enabled in this stage. Any future cloud provider must be opt-in, disclose data transfer and cost, and keep credentials out of the repository.
