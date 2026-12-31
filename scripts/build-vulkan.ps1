[CmdletBinding()]
param([switch]$CheckOnly)
$ErrorActionPreference = "Stop"
Write-Host "NEXORA AI - Vulkan runtime setup for Windows" -ForegroundColor Cyan
if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    throw "Python was not found. Install Python 3.11 or newer and reopen PowerShell."
}
python --version
if ($CheckOnly) {
    Write-Host "Python is available. The Vulkan wheel compatibility check happens during installation." -ForegroundColor Green
    exit 0
}
$index = "https://abetlen.github.io/llama-cpp-python/whl/vulkan"
python -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw "Could not upgrade pip." }
python -m pip install --upgrade --force-reinstall --no-cache-dir --only-binary=:all: --extra-index-url $index llama-cpp-python
if ($LASTEXITCODE -ne 0) {
    throw "No compatible prebuilt Vulkan wheel was found for this Python/platform. The existing NEXORA runtime was not verified for GPU offload; keep gpu_layers at 0."
}
@'
import llama_cpp
supported = bool(callable(getattr(llama_cpp, "llama_supports_gpu_offload", None)) and llama_cpp.llama_supports_gpu_offload())
print(f"llama.cpp GPU offload support: {supported}")
if not supported:
    raise SystemExit("The installed package does not report GPU offload support.")
'@ | python -
if ($LASTEXITCODE -ne 0) {
    throw "The installed runtime did not confirm GPU offload support. Do not enable GPU layers in NEXORA."
}
Write-Host "Vulkan-enabled llama.cpp runtime verified. Restart NEXORA and reload the GGUF model." -ForegroundColor Green
