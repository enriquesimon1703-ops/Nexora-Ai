# AMD Vulkan runtime build (Windows)

This is an optional local build path for users with a supported AMD GPU. The normal NEXORA Windows installer remains CPU-safe and is not changed by this procedure.

## Prerequisites

- Windows 10/11 x64.
- A current AMD graphics driver.
- Visual Studio 2022 with the Desktop development with C++ workload (MSVC and Windows SDK).
- CMake and Ninja available on PATH.
- The official [LunarG Vulkan SDK](https://vulkan.lunarg.com/), installed with the Vulkan compiler (`glslc.exe`).
- Python 3.11 or newer.

After installing these tools, open Developer PowerShell for Visual Studio 2022 so the MSVC compiler environment is configured. Confirm `VULKAN_SDK` points to the SDK directory.

## Build

From the repository root:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\build-vulkan.ps1 -CheckOnly
.\scripts\build-vulkan.ps1
```

The script sets `GGML_VULKAN=ON` through CMake, builds `llama-cpp-python` from source, then checks `llama_cpp.llama_supports_gpu_offload()`. It stops if prerequisites are missing or the resulting runtime does not report GPU offload support. It does not download model weights or send data to a cloud service.

If the build succeeds, open NEXORA, select/reload your GGUF model, and set a modest GPU-layer value first. The GPU support check confirms that the package was built with an offload backend; it does not by itself prove that a particular model is running on the AMD GPU. Confirm actual use with Windows Task Manager (GPU compute graphs / dedicated GPU memory) while generating a response.

## Notes

- This is an opt-in developer build, not part of the standard installer yet.
- GitHub-hosted Windows runners can compile software but do not validate performance on your physical AMD GPU. A real-device test is still required.
- If the build fails, keep `gpu_layers` at `0` in NEXORA to use CPU mode.
- See the [llama.cpp Vulkan documentation](https://github.com/ggml-org/llama.cpp/blob/master/docs/build.md#vulkan) and [LunarG Vulkan SDK](https://vulkan.lunarg.com/) for upstream prerequisites and changes.