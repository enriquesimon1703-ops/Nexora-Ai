[CmdletBinding()]
param([switch]$CheckOnly)
$ErrorActionPreference = "Stop"
Write-Host "NEXORA AI - llama.cpp Vulkan build for Windows" -ForegroundColor Cyan
if (-not $env:VULKAN_SDK) { throw "VULKAN_SDK is not set. Install the official Vulkan SDK from https://vulkan.lunarg.com/ and reopen a Visual Studio Developer PowerShell." }
$glslc = Join-Path $env:VULKAN_SDK "Bin\glslc.exe"
if (-not (Test-Path $glslc)) { throw "Vulkan SDK compiler not found at $glslc. Verify the SDK installation." }
foreach ($tool in @("python", "cmake", "ninja", "cl")) {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
        throw "$tool was not found. Run this script from Visual Studio 2022 Developer PowerShell with the C++ desktop workload, CMake, and Ninja available."
    }
}
Write-Host "Vulkan SDK: $env:VULKAN_SDK"
python --version
cmake --version
ninja --version
if ($CheckOnly) { Write-Host "Build prerequisites found. No packages were changed." -ForegroundColor Green; exit 0 }
$env:CMAKE_ARGS = "-DGGML_VULKAN=ON"
$env:FORCE_CMAKE = "1"
try {
    python -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) { throw "Could not upgrade pip." }
    python -m pip install --upgrade --force-reinstall --no-cache-dir --no-binary=llama-cpp-python llama-cpp-python
    if ($LASTEXITCODE -ne 0) { throw "llama-cpp-python Vulkan build failed." }
    @'
import llama_cpp
supported = bool(callable(getattr(llama_cpp, "llama_supports_gpu_offload", None)) and llama_cpp.llama_supports_gpu_offload())
print(f"llama.cpp GPU offload support: {supported}")
if not supported:
    raise SystemExit("The installed package does not report GPU offload support.")
'@ | python -
    if ($LASTEXITCODE -ne 0) { throw "The installed runtime did not confirm GPU offload support. Do not enable GPU layers in NEXORA." }
    Write-Host "Vulkan-enabled llama.cpp runtime verified. Restart NEXORA and reload the GGUF model." -ForegroundColor Green
}
finally {
    Remove-Item Env:CMAKE_ARGS -ErrorAction SilentlyContinue
    Remove-Item Env:FORCE_CMAKE -ErrorAction SilentlyContinue
}
