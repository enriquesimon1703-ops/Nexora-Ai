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

The repository contains `src/nexora_core/vision_runner.py`, a managed-process adapter using the simple CLI invocation form (`sd-cli.exe -m MODEL -p PROMPT -W WIDTH -H HEIGHT --steps N --seed SEED -o OUTPUT`). The upstream CLI guide currently documents both direct checkpoint workflows and DGL script workflows (`-M dgl --script ...`). CLI options and model workflows evolve, so NEXORA must validate the selected executable's help output and exact model recipe before pinning a binary. The adapter uses an argument array with `shell=False`, bounded prompt/dimensions/steps/seed, a 15-minute timeout, NEXORA-managed model/output folders, and image validation before returning bytes. It uses `Popen` and polls in short intervals so cancellation can terminate the owned process, escalating to kill if necessary.

Unit tests mock the child process and validate command construction, limits, output verification, path traversal rejection, and cancellation signaling. This is **not an enabled generation feature**: the API keeps the generation gate closed, no verified runtime binary or model weights are installed by NEXORA, and the real RX 7900 XTX/Vulkan acceptance test remains mandatory.

Upstream CLI reference: https://github.com/leejet/stable-diffusion.cpp/blob/master/examples/cli/README.md. Release binaries and command-line behavior must be pinned together, not assumed compatible across arbitrary builds.

## Serialized job coordinator and API integration

The `src/nexora_core/vision_jobs.py` module provides a thread-safe coordinator with a single active job slot. It reports queued/running/completed/failed/cancelled states, rejects a second simultaneous generation instead of silently queuing GPU work, signals cancellation to the owned runner, and permits completed image bytes to be consumed once. The authenticated API exposes job status, cancellation, and a validated save-to-library operation. Local Vision job metadata and saved asset references persist in SQLite media history so a saved image can be reopened from NEXORA after restart. Coordinator tests use an injected fake generator and verify job coordination, not GPU generation.

## Current status

- Backend candidate selected for investigation: stable-diffusion.cpp + Vulkan.
- NEXORA Vision runtime diagnostics now include platform/architecture, managed-folder readiness, available disk space, model count, a concrete next setup step, and the executable's relative path when found. The inventory and installer helpers do not execute discovered binaries.
- `src/nexora_core/vision_installer.py` provides offline ZIP verification and safe extraction primitives: SHA-256 must match a supplied pinned digest; archive entries are bounded, path traversal and symbolic links are rejected, exactly one `sd-cli.exe` is required, and an existing runtime is never overwritten. The helper does not fetch release assets and is not yet exposed as a one-click UI install because the exact official Windows Vulkan asset, digest, and redistribution terms remain unverified.
- The runtime inventory and generation adapter accept the nested `bin/Release/sd-cli.exe` layout commonly used by Windows build archives while keeping execution gated pending hardware validation.
- The upstream releases page currently shows `master-1352-400a530` as the latest visible release in this review (27 December 2026; its source commit is shown as GitHub-verified). This is a candidate reference, **not** an approved NEXORA binary package.
- The exact Windows x64 Vulkan asset, archive contents, checksum, and redistribution terms have not yet been independently verified. NEXORA must not guess an asset URL, download a moving `latest` binary, or install an unverified executable.
- No stable-diffusion.cpp binary is bundled or launched by NEXORA yet. No image weights are bundled or downloaded by NEXORA.
- The API exposes authenticated Vision job status/cancellation and validated save-to-library. Local job metadata and saved asset references persist in the media history.
- No end-to-end image generation test has passed on the target PC. Therefore image generation remains **not available** until the exact binary/model combination and hardware acceptance gates are completed.

## Explicit CLI compatibility probe

The NEXORA UI now offers a manual, authenticated runtime probe. It validates the managed executable as a Windows PE file and runs only `sd-cli.exe --help` with a 10-second timeout; it does not load weights, download content, or enable generation. The probe reports whether the current help text advertises DGL mode. It never treats the help output as proof of Vulkan support or successful image generation. This is important because upstream documents that its CLI is actively changing and now demonstrates DGL script mode alongside legacy command examples.
