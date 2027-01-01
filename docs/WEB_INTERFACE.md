# NEXORA AI Desktop and Web Interface

NEXORA includes a browser-based interface, persistent local conversation history, and a Windows desktop application powered by pywebview.

## Windows desktop app

Install from the GitHub Actions artifact, or run from source:

```powershell
py -m pip install -e ".[desktop,local-model,documents]"
nexora-desktop
```

The desktop launcher creates a random session token, starts the API and static web interface on loopback addresses, and opens a native window. The token is passed to the interface in memory and is not written to browser storage. Closing the desktop window shuts down both local servers.

Use **Elegir modelo** to select a compatible GGUF file. NEXORA saves its path in `%LOCALAPPDATA%\NEXORA AI\settings.json` and attempts to load it on the next launch. Alternatively, place GGUF files in the managed `models` folder and choose one from **Biblioteca**. Model weights are not included in the installer.

If no model is configured or the local runtime cannot load it, chat remains unavailable and NEXORA displays an error. There is no cloud fallback.

## Build and install the Windows package

The **NEXORA Windows Installer** workflow builds a Windows x64 installer. In GitHub, open **Actions → NEXORA Windows Installer**, select a successful run, and download the `NEXORA-AI-Windows-Installer` artifact. Run `NEXORA-AI-Setup.exe` to install.

The installer includes the desktop UI and llama.cpp runtime, but not model weights. The first release is unsigned, so Windows SmartScreen may display an unknown-publisher warning.

## Browser development mode

Terminal 1 — install and start the local API:

```powershell
py -m pip install -e ".[local-model]"
$env:NEXORA_LOCAL_TOKEN = "your-private-token-of-at-least-32-characters"
$env:NEXORA_ALLOWED_ORIGIN = "http://localhost:5173"
$env:NEXORA_MODEL_PATH = "C:\Models\your-model.gguf"
nexora-core
```

Terminal 2 — serve the interface:

```powershell
py -m http.server 5173 --directory web
```

Open `http://localhost:5173`, choose **Conexión**, enter the same local token, and connect. Keep the token private. Browser mode is intended for local development on the same computer.

## iPhone and remote pairing status

The GitHub Pages interface can be installed as a web app, but it does not yet connect an iPhone to the Windows Core. The Core intentionally accepts loopback requests only. Do not expose its port or reuse its local bearer token over the Internet. The planned outbound-relay and end-to-end encrypted pairing design is documented in [Secure phone-to-desktop pairing](DEVICE_PAIRING.md). This is a design document, not an implemented feature.

## Local data

On Windows, NEXORA stores application data under:

```text
%LOCALAPPDATA%\NEXORA AI
```

This includes the SQLite conversation database, settings, and managed model folder. On other systems, the default data directory is `~/.local/share/nexora-ai`. Set `NEXORA_DATA_DIR` to choose another local directory.

Conversations and memories remain on this computer. Use **Exportar** to create a JSON conversation backup and **Importar** to merge a previously exported backup. Keep backup files private because they may contain conversation content.

## Local document analysis

The desktop chat supports PDF, TXT, and DOCX attachments when the optional document dependencies are installed. Limits: 5 MB per file, 100 PDF pages, and 12,000 extracted text characters. Encrypted PDFs and image-only scans are not supported; OCR is not included. Extracted text is used for the current local inference request and is not saved as an attachment in conversation history.

## Security notes

The core API binds to loopback, validates local Host and browser Origin values, and requires a bearer token for private endpoints. The desktop launcher generates a fresh random token per session. Do not expose the API to a network, share the token, or publish the local database or backups.

NEXORA is a local-first application and runtime for compatible existing models. It is not a foundation model trained from scratch.
