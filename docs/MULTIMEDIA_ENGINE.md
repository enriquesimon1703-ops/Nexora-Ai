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

The UI includes a local workflow-profile manager: users can save, list, load, filter by image/video type, and delete their own ComfyUI API workflows in the local SQLite database. Profiles are validated before saving and again before submission; the graph must contain 1–500 nodes, each with an inputs object, and the prompt placeholder must be inside node inputs. The creation panel checks engine availability, polls jobs, previews supported outputs, and offers downloads. It is not a visual graph editor and does not install models or custom nodes. A successful queue response is not proof that a model finished rendering.

## Workflow profiles

Profiles are stored on the same computer in NEXORA's local SQLite database. The profile name is limited to 80 characters and each workflow to 2 MB. Image and video profiles are kept separate. NEXORA validates the JSON graph shape and prompt placeholder, but cannot guarantee that every ComfyUI node, custom node, checkpoint, or model is installed or compatible. Only import workflows from sources you trust: ComfyUI custom nodes execute locally and are outside NEXORA's ability to sandbox.

## Important limits

- Image and video quality depend on the workflow, checkpoint, LoRA/custom nodes, VRAM, and ComfyUI version.
- Video generation can require substantial GPU memory and time.
- NEXORA does not claim to train its own image/video foundation models.
- Requests to ComfyUI do not follow HTTP redirects, preventing a local endpoint from redirecting prompts or generated-file requests to another host.
- No remote API provider is enabled in this stage. Any future cloud provider must be opt-in, disclose data transfer and cost, and keep credentials out of the repository.
