# NEXORA Vision — native local engine plan

## Product decision

NEXORA Vision is a first-party feature inside the NEXORA desktop application. The user describes an image in the normal chat or opens the built-in creation panel; NEXORA runs an image model on this computer and displays the result in the same conversation/library.

The product must not require the user to install, open, or operate ComfyUI or another graphical generation application. A model runtime may be packaged as an internal NEXORA component, but it must be started and managed by NEXORA itself. No prompt or image is sent to a cloud service.

## Hardware target

Primary validation target: Windows 11, AMD Radeon RX 7900 XTX (24 GB VRAM), 32 GB system RAM. CPU fallback may be offered only when practical and clearly identified.

AMD's current Windows PyTorch documentation lists the RX 7900 XTX in the supported GPU matrix for ROCm 7.2.1 / PyTorch 2.9 / Python 3.12. AMD also notes that the complete ROCm stack is not yet supported on Windows. Therefore, the first implementation must use only the documented Windows PyTorch path and must run a real device-detection and small inference test before claiming GPU acceleration. Do not assume Linux ROCm packages or generic CUDA wheels work on Windows AMD.

References:
- AMD Windows compatibility matrix: https://rocm.docs.amd.com/projects/radeon-ryzen/en/latest/docs/compatibility/compatibilityrad/windows/windows_compatibility.html
- AMD Windows PyTorch installation: https://rocm.docs.amd.com/projects/radeon-ryzen/en/latest/docs/install/installrad/windows/install-pytorch.html
- AMD ROCm on Radeon overview: https://rocm.docs.amd.com/projects/radeon-ryzen/en/latest/index.html

## First implemented slice: runtime diagnostics

The Core API now exposes authenticated `GET /api/v1/vision/runtime`. It inspects the Python environment and, when PyTorch is installed, checks whether its device interface is available and reports the backend (ROCm, CUDA, or CPU), device name, and VRAM value exposed by PyTorch. It does not install PyTorch, download model weights, run inference, or start a generation job.

Possible states include `runtime_missing`, `device_check_failed`, `cpu_only`, `gpu_unavailable`, `unsupported_gpu_backend`, and `gpu_runtime_ready`. The last state means only that a ROCm-backed PyTorch device is visible; it is **not** proof that a particular image model can load or render. `generation_available` remains false until a model-specific local inference test passes on the target PC. Diagnostics require the NEXORA local bearer token and remain loopback-only.

## Architecture

1. **Vision API inside NEXORA Core**
   - Authenticated localhost endpoints for runtime status, model inventory, generation jobs, job status, and generated asset retrieval.
   - Reuse the existing local SQLite media library and conversation association.
   - Validate prompts, dimensions, output formats, request sizes, and job concurrency.
   - Store outputs in NEXORA's own application-data directory and return them through authenticated Core routes.

2. **In-process model adapter**
   - A Python adapter loaded by NEXORA Core; no separate user-facing application and no remote provider.
   - Lazy-load a supported image pipeline only after the user installs/selects a compatible model.
   - Detect PyTorch version, supported device, available VRAM, model architecture, and required dependencies.
   - Expose honest states: not installed, model missing, CPU mode, GPU ready, loading, generating, failed.
   - Release model memory on shutdown and serialize GPU jobs initially.

3. **Model management**
   - Keep model weights outside the installer; they are large and have individual licenses.
   - Provide an in-app model manager with source, license, size, architecture, and compatibility notes.
   - Download only after explicit user action, use verified publisher URLs and checksums where available, write to a temporary file, verify, then atomically move into the model library.
   - Never execute model repositories' arbitrary setup scripts or custom extensions automatically.

4. **Chat integration**
   - Detect an explicit image-creation intent and offer a clear Generate Image action.
   - Keep normal text chat on the existing GGUF model.
   - Send the image prompt to Vision only after the user confirms generation; show progress and a useful error if the runtime/model is unavailable.
   - Display the generated image inline in the same conversation and save it to the local media library.

5. **Later: NEXORA Motion**
   - Separate video adapter and job limits; do not promise video until a compatible local pipeline is tested on the target PC.
   - Reuse the local library and project interface, not the image pipeline's assumptions.

## Implementation gates

### Gate 1 — hardware/runtime proof
- Confirm Windows version and AMD driver.
- Create an isolated Vision runtime environment with the exact AMD-supported Python/PyTorch versions.
- Verify the PyTorch device check and confirm the reported device is RX 7900 XTX.
- Run a small, license-compatible image pipeline with a tiny test prompt.
- Record peak VRAM/RAM, startup time, generation time, and whether repeated runs are stable.
- If this gate fails, do not ship a GPU-ready status or bundle the runtime.

### Gate 2 — native Core adapter
- Add the adapter behind a feature flag and unit-test its lifecycle with a mocked pipeline.
- Keep the existing chat and GGUF model unaffected if Vision is unavailable.
- Add API tests for authentication, validation, cancellation, job status, and output containment.

### Gate 3 — integrated UI
- Add prompt, aspect ratio/resolution choices supported by the selected model, generation status, preview, save, and retry.
- Add an inline image response type in chat.
- Test the Windows installer on a clean Windows environment and on the target PC.

### Gate 4 — remove legacy bridge
- Only after Vision passes all gates, migrate the UI and retire the ComfyUI-specific workflow screens and endpoints.
- Do not remove the existing bridge before the replacement is working, to avoid breaking the current build.

## Non-goals and honest limits

- NEXORA is not training a new foundation image model in this phase; it runs compatible pretrained weights locally.
- A local engine does not mean the model weights are included in the installer.
- GPU compatibility is not considered proven until the exact model pipeline renders successfully on the target PC.
- No cloud fallback, hidden telemetry, public network listener, or automatic execution of third-party model code.
- Video generation is a later milestone and may have substantially higher memory and performance requirements.
