# NEXORA Vision — backend decision (implementation gate)

## Decision

Use **stable-diffusion.cpp as the first backend candidate**, built or obtained as a Windows x64 binary with **Vulkan enabled**. NEXORA Core will own its lifecycle and expose only NEXORA's own authenticated localhost API and UI. The user must never need to open a second UI, configure ComfyUI, or manage a separate server.

This is a backend selection, not a claim that image generation is already working in NEXORA.

## Why this candidate

- The upstream project documents Windows support and Vulkan, alongside AMD, NVIDIA, Intel, and CPU backends.
- It is implemented in C/C++ and does not require a separate Python diffusion stack.
- It documents CLI, C API, and server interfaces, plus support for image generation and image editing models.
- The upstream repository is MIT-licensed. **That does not grant rights to model weights**: each model must have its own source, license, attribution, and redistribution review.

Upstream references:
- https://github.com/leejet/stable-diffusion.cpp
- https://github.com/leejet/stable-diffusion.cpp/blob/master/docs/build.md

## Target hardware and proof required

Primary target remains Windows 11 + Radeon RX 7900 XTX 24 GB + 32 GB system RAM.

The upstream project's general AMD/Vulkan support does not prove that a particular binary, driver, model, or sampler works on this exact PC. Before enabling the Generate button, validate all of the following on the target machine:

1. Record Windows build, AMD driver, Vulkan runtime, and GPU identity.
2. Confirm the backend reports the RX 7900 XTX rather than silently falling back to CPU.
3. Load one specifically selected, license-reviewed image model.
4. Generate a small test image, then repeat the test to check stability.
5. Record elapsed time, peak VRAM/RAM, output dimensions, and any warnings.
6. Confirm cancellation and clean shutdown do not leave child processes running.

Until these pass, the UI must continue to say that generation is unavailable.

## NEXORA integration boundary

The first integration should be a **managed local backend**, not a user-facing external application:

- NEXORA resolves the executable from its own managed runtime directory.
- NEXORA starts it with a fixed argument allowlist; never pass shell command strings or execute model-provided scripts.
- Model paths and output paths must resolve inside NEXORA's managed model and media directories.
- Use a private loopback-only transport or a controlled child-process interface; never expose the backend on the LAN.
- Serialize GPU jobs initially, cap prompt length, dimensions, steps, runtime, and output size.
- Track job state and process identity; cancellation must terminate the owned process safely.
- Validate generated files by MIME signature, dimensions, size, and path containment before adding them to the media library.
- Keep prompts and images on-device. No cloud fallback or telemetry.
- Keep normal text chat on the existing llama.cpp provider.
- Keep the legacy ComfyUI bridge until the NEXORA-managed replacement has passed its acceptance tests.

A later in-process C API integration may reduce process overhead, but should follow only after the managed-process prototype proves the model/backend combination. The user experience remains entirely inside NEXORA either way.

## Model management

Model weights stay separate from the application installer. The in-app catalog must display the exact publisher, model identifier, license, download size, expected disk space, supported task, and verified checksum when available. Downloads require an explicit user action, are written to a temporary file, verified, and atomically moved into the local model library. Never auto-run scripts from model repositories.

## Implemented inventory slice

NEXORA Core now exposes authenticated `GET /api/v1/vision/backend`. It checks only the managed `vision/runtime` and `vision/models` folders under NEXORA's application-data directory. It reports whether the expected CLI filename exists and lists recognized non-empty model files with their format and size.

The inventory is read-only: it does not execute the binary, load model weights, download files, or claim that the model is compatible. The Vision panel displays this inventory alongside the existing PyTorch diagnostics. Tests cover missing files, recognized files, ignored file types, authentication, and the permanently false generation flag.

## CLI adapter prototype

The repository now contains `src/nexora_core/vision_runner.py`, a first managed-process adapter based on the upstream CLI form (`sd-cli.exe -m MODEL -p PROMPT -W WIDTH -H HEIGHT --steps N --seed SEED -o OUTPUT`). The seed flag follows the current upstream CLI documentation. It uses an argument array with `shell=False`, bounded prompt/dimensions/steps/seed, a 15-minute timeout, NEXORA-managed input/output folders, and image validation before returning bytes. The adapter now uses `Popen` and polls in short intervals so a caller-provided cancellation event can terminate the owned CLI process; it escalates to killing that process if graceful termination does not finish within five seconds. Model inventory entries expose a relative path so a future UI can select nested files without accepting arbitrary paths.

Unit tests mock the child process and validate command construction, limits, output verification, path traversal rejection, and cancellation signaling. This is **not yet an enabled generation feature**: the API and UI do not launch it, no executable or model weights are packaged, and the real RX 7900 XTX/Vulkan acceptance test remains mandatory.

Upstream CLI reference: https://github.com/leejet/stable-diffusion.cpp/blob/master/examples/cli/README.md (current documentation describes `--seed` and the `-m`, `-p`, `-W`, `-H`, `--steps`, and `-o` interface).

## Serialized job coordinator prototype

The new `src/nexora_core/vision_jobs.py` module provides a thread-safe coordinator with a single active job slot. It reports queued/running/completed/failed/cancelled states, rejects a second simultaneous generation instead of silently queuing GPU work, signals cancellation to the owned runner, and permits the completed image bytes to be consumed once. Failure responses are deliberately generic so local paths and process details are not exposed.

This coordinator is not connected to the HTTP API or UI yet. It does not persist generated media assets; that must be done by a later authenticated API layer after the real runtime has passed the Windows/Vulkan acceptance test. Its unit tests use an injected fake generator and therefore verify coordination behavior, not GPU generation.

## Current status

- Backend candidate selected for investigation: stable-diffusion.cpp + Vulkan.
- NEXORA Vision runtime diagnostics exist.
- No stable-diffusion.cpp binary is bundled or launched by NEXORA yet.
- No image weights are bundled or downloaded by NEXORA.
- No end-to-end image generation test has passed on the target PC.
- Therefore image generation remains **not available** until the hardware proof and integration gates are complete.
