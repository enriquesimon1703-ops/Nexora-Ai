# AMD Vulkan runtime setup (Windows)

This is an optional local setup for a supported AMD GPU. The standard NEXORA Windows installer remains CPU-safe and is not changed by this procedure.

## Setup

1. Install or update your AMD graphics driver.
2. Install Python 3.11 or newer (64-bit).
3. From the repository root, run the PowerShell script:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\build-vulkan.ps1 -CheckOnly
.\scripts\build-vulkan.ps1
```

The script installs the official prebuilt `llama-cpp-python` Vulkan wheel from the project's documented Vulkan wheel index, then checks `llama_cpp.llama_supports_gpu_offload()`. It uses binary wheels only; if no compatible wheel exists for the installed Python/platform, it stops instead of silently compiling a CPU-only package.

If setup succeeds, restart NEXORA and reload your GGUF model. Start with a modest GPU-layer setting. The support check confirms that the package reports GPU offload support; it does not by itself prove that a particular model is running on the AMD GPU. Confirm actual use with Windows Task Manager (GPU compute graphs / dedicated GPU memory) while generating a response.

## Notes

- This is opt-in and not part of the standard installer yet.
- GitHub-hosted runners cannot validate performance on your physical AMD GPU. A real-device test is still required.
- If the wheel is unavailable or setup fails, keep `gpu_layers` at `0` in NEXORA to use CPU mode.
- The upstream project documents the Windows Vulkan wheel at [llama-cpp-python](https://github.com/abetlen/llama-cpp-python) and the backend at [llama.cpp build documentation](https://github.com/ggml-org/llama.cpp/blob/master/docs/build.md#vulkan).