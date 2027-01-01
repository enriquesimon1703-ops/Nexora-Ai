# NEXORA AI

NEXORA AI is a local-first AI assistant for Windows. It combines a desktop interface, a localhost Python core, persistent conversation storage, and optional local GGUF inference through llama.cpp.

## Privacy principles

- **Local inference:** prompts and responses are processed by a model running on this computer.
- **No cloud fallback:** if the local model is unavailable, NEXORA reports an error rather than sending data to a cloud provider.
- **Loopback-only services:** the API and desktop web interface bind to localhost, not the local network.
- **Local storage:** conversations, memories, and settings are stored under the user's local application-data directory.
- **Model files stay local:** GGUF weights are not included in Git or in the Windows installer.

## Current features

- Windows desktop application with a native window.
- Local GGUF model selection and persistent model configuration.
- Local model library for GGUF files, including asynchronous model loading.
- Chat interface with saved conversation history, search, rename, and delete.
- Explicitly managed persistent memories and configurable model personality.
- PDF, TXT, and DOCX document analysis using local inference.
- Conversation backup export and import using versioned JSON files.
- Local API with bearer-token authentication, origin checks, and health/status endpoints.
- Windows x64 installer built by GitHub Actions.
- Early local image/video generation bridge for ComfyUI API workflows (requires separate installation and models; see multimedia guide).

## Windows installation

1. Open the repository's **Actions** tab on GitHub.
2. Select **NEXORA Windows Installer** and open the latest successful run.
3. Download the `NEXORA-AI-Windows-Installer` artifact.
4. Run `NEXORA-AI-Setup.exe`.
5. Launch **NEXORA AI** from the Start menu or desktop shortcut.
6. Select **Elegir modelo** and choose a compatible `.gguf` file, or copy GGUF files into the local model library and use **Biblioteca**.

The installer includes the desktop application and llama.cpp runtime, but does not include model weights. You must provide a compatible GGUF model separately. The first release is unsigned, so Windows SmartScreen may show an unknown-publisher warning.

## Run from source (Windows PowerShell)

Install Python 3.11 or newer, then run:

```powershell
py -m pip install -e ".[desktop,local-model,documents]"
nexora-desktop
```

NEXORA opens its desktop window and creates a random private token for the local session. Use **Elegir modelo** to select a GGUF model. The selected model path is saved locally and reused on later launches.

To run only the core service for browser development, create a private token of at least 32 characters and configure `NEXORA_LOCAL_TOKEN`, `NEXORA_ALLOWED_ORIGIN`, and optionally `NEXORA_MODEL_PATH`. See [Local Core API](docs/LOCAL_CORE_API.md).

## iPhone pairing status

The static web interface can be hosted independently, but secure iPhone-to-Windows pairing is not implemented yet. NEXORA Core remains loopback-only; do not expose its API to a network. See [the pairing architecture](docs/DEVICE_PAIRING.md) for the planned design and security requirements.

## Local model guide

See [Local Model Compatibility Guide](docs/LOCAL_MODEL_GUIDE.md) for GGUF selection, approximate memory requirements, setup, troubleshooting, and GPU configuration. GPU offload is opt-in through `NEXORA_GPU_LAYERS` (default `0`); actual acceleration requires a matching GPU-enabled llama.cpp runtime.

## Local documents

The chat can analyze PDF, TXT, and DOCX files with the optional document readers. Current limits are 5 MB per file, 100 pages per PDF, and 12,000 extracted text characters. Encrypted PDFs and image-only scans are not supported; OCR is not included. Document text is sent to the local model for the current request and is not stored as a document attachment in conversation history.

## Development and tests

Run the standard-library test suite:

```powershell
py -m unittest discover -s tests -v
```

GitHub Actions runs core tests and builds the Windows installer on pushes to `main` and version tags. Check the Actions tab for the status of each run.

## Project status

NEXORA is an application that runs compatible existing local models; it is not a foundation model trained from scratch. Model compatibility, performance, and memory requirements depend on the selected GGUF model and the computer's hardware.

## Image and video generation (early integration)

See [Multimedia Engine](docs/MULTIMEDIA_ENGINE.md) for the local ComfyUI bridge, workflow requirements, API endpoints, and current limitations. NEXORA does not yet bundle image/video models or a visual generation studio.
