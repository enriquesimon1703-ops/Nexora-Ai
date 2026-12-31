# Local model compatibility guide

NEXORA runs compatible GGUF models through llama.cpp. Model files are selected by the user and remain on the computer; NEXORA does not download model weights or send prompts to a cloud service.

## Choosing a model

- Prefer an instruction-tuned chat model (not a base/completion-only model).
- Choose a GGUF quantization such as Q4_K_M as a practical starting point. Q5 variants use more memory and may improve quality; Q3 variants use less memory but can reduce quality.
- Check the model publisher's license and intended use before downloading.
- Use the model publisher's chat template when available. Different models can vary in how well they follow instructions and format conversations.

Approximate weight-file sizes (actual sizes vary by architecture and quantization):

| Model size | Q4-class GGUF estimate |
| --- | ---: |
| 7B–8B | 4–6 GB |
| 12B–14B | 8–11 GB |
| 27B–32B | 17–22 GB |
| 65B–70B | 38–45 GB |

These are estimates for the model weights only. Runtime memory is higher because context/KV cache, application overhead, and other processes also use RAM or VRAM. Leave headroom; do not choose a model solely because its file size is below installed memory.

## Windows setup

1. Obtain a GGUF file from the model publisher or its official distribution page.
2. Review the model card, license, quantization, and recommended context length.
3. In NEXORA, choose **Elegir modelo** and select the `.gguf` file.
4. Alternatively, place GGUF files in the local **Biblioteca** folder and load one from the app.
5. Wait for the model status to report ready, then send a short test prompt.
6. If loading fails, check the displayed error and try a smaller quantization or model. NEXORA intentionally does not fall back to a cloud model.

## Performance and GPU support

NEXORA now passes a validated GPU-layer offload setting to llama.cpp. The default is `NEXORA_GPU_LAYERS=0`, which preserves CPU-only behavior. Set `NEXORA_GPU_LAYERS=1` through `200` to request that many layers on the GPU, or `-1` to request all layers supported by the model/runtime. The setting is read when the model is loaded, so restart NEXORA and reload the model after changing it. The local API status reports the configured `gpu_layers` value; this is the requested setting, not proof that the backend successfully used the GPU.

On Windows PowerShell, set the variable for the current terminal before launching NEXORA:

```powershell
$env:NEXORA_GPU_LAYERS = "20"
nexora-desktop
```

For the installed desktop application, launch it from a terminal with that variable set, or configure a Windows user environment variable and start NEXORA again. Begin with a modest value rather than `-1`, and monitor VRAM use and stability.

**Important:** requesting GPU layers does not install or enable a GPU backend. The installed `llama-cpp-python` package must have been built for a backend supported by the computer (for example CUDA for a compatible NVIDIA GPU). The current automated Windows installer installs the standard package and does not build or guarantee a CUDA-enabled runtime. If the backend is CPU-only, setting GPU layers will not provide GPU acceleration and may cause model initialization to fail. NEXORA does not silently claim GPU acceleration based on the setting.

For now, start with a smaller Q4 model, close memory-heavy applications, and evaluate response speed and system memory use before trying a larger model. Increasing context length also increases memory use.

## Troubleshooting

- **Model not configured:** select a GGUF file in the app.
- **File not found:** confirm the file still exists and has a `.gguf` extension.
- **Model fails to load:** try a smaller model/quantization and verify that the file is a valid GGUF.
- **Out of memory or very slow responses:** use a smaller model and avoid increasing context length.
- **Unexpected response formatting:** check that the model is instruction-tuned and that its chat template is supported by the model/runtime combination.

## Important limitations

- NEXORA does not train a foundation model.
- Model weights are not included in the installer or repository.
- NEXORA does not automatically download model files.
- GPU acceleration is not currently configurable through the NEXORA interface.
- Model licenses and usage terms are the user's responsibility.
