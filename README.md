# NEXORA AI

NEXORA AI is a local-first assistant project for Windows desktop and browser-based interfaces.

## Principles

- **Local-first inference:** prompts and responses are processed by a model running on the user's machine.
- **No silent cloud fallback:** if the local model is unavailable, NEXORA reports an error instead of sending data to a cloud model.
- **Privacy by design:** the local API binds to loopback and requires a private bearer token for chat routes.
- **Model flexibility:** the first runtime adapter supports local GGUF models through llama.cpp. Model weights are not stored in Git.

## Current milestone

The Python core exposes a localhost API and can load a GGUF model through the optional `llama-cpp-python` runtime. See [Local Core API](docs/LOCAL_CORE_API.md) for setup and configuration.

The web/desktop user interface and conversation history are later milestones. This project does not claim to have trained its own foundation model; the initial product uses a compatible local model runtime.

## Quick start (Windows PowerShell)

1. Install Python 3.11 or newer.
2. Create a private token and keep it out of source control:

   ```powershell
   $bytes = New-Object byte[] 32
   [System.Security.Cryptography.RandomNumberGenerator]::Fill($bytes)
   $env:NEXORA_LOCAL_TOKEN = [Convert]::ToBase64String($bytes)
   ```

3. Install the core and optional local runtime:

   ```powershell
   py -m pip install -e ".[local-model]"
   ```

4. Set the full path to a GGUF model file already on your computer:

   ```powershell
   $env:NEXORA_MODEL_PATH = "C:\Models\your-model.gguf"
   ```

5. Start the service with `nexora-core`.

If you omit `NEXORA_MODEL_PATH`, the service starts in diagnostics-only mode and chat remains disabled. No model is downloaded automatically.

## Development

Run tests with `py -m unittest discover -s tests -v`.

GitHub Actions runs the standard-library test suite on pushes and pull requests.


## Windows installer

A Windows x64 installer is built by the **NEXORA Windows Installer** GitHub Actions workflow. In GitHub, open **Actions → NEXORA Windows Installer → Run workflow**. When the run finishes, download the `NEXORA-AI-Windows-Installer` artifact; it contains `NEXORA-AI-Setup.exe`.

The installer bundles the desktop application and local GGUF runtime, but does not bundle a language model. In the desktop app, use **Elegir modelo** to open the Windows file picker and select a compatible `.gguf` file. NEXORA loads the model and saves its local file path in `%LOCALAPPDATA%\\NEXORA AI\\settings.json`, so it is loaded again on the next launch. The model file stays on your computer and is not uploaded with the installer. The environment variable `NEXORA_MODEL_PATH` remains available for manual/service setups.

This is an unsigned first release build. Windows SmartScreen may show an unknown-publisher warning until the application has a code-signing certificate.

## Local document analysis

The desktop chat can analyze user-selected PDF, TXT, and DOCX files without a cloud service. Install the optional readers with:

```powershell
py -m pip install -e ".[local-model,desktop,documents]"
```

Attach a file in the chat and enter a question or leave the prompt asking for a summary. Files are limited to 5 MB; PDFs are limited to 100 pages and extracted text to 120,000 characters. Encrypted PDFs and image-only scans are not supported (OCR is not included). Document contents are sent only to the local NEXORA Core process for inference and are not saved in conversation history or on disk by this feature. Text inside a document is treated as untrusted input.
