# NEXORA AI Desktop and Web Interface

NEXORA now includes a browser client, persistent local conversation history, and an optional Windows desktop window.

## Recommended: Windows desktop app

From PowerShell in the repository folder:

```powershell
py -m pip install -e ".[desktop,local-model]"
$env:NEXORA_MODEL_PATH = "C:\Models\your-model.gguf"
nexora-desktop
```

The desktop launcher creates a random local access token for that session, starts the API and web interface on loopback only, and opens a native window. The token is passed to the local UI in memory; it is not written to browser storage. Closing the desktop window shuts down both local servers.

If you have not downloaded a compatible GGUF model, you can omit the `local-model` extra and launch the app, but chat will remain disabled until a local model is configured. NEXORA does not use cloud fallback.

## Build the Windows installer

In GitHub, open **Actions → NEXORA Windows Installer → Run workflow**. Wait for the Windows job to finish, then download the `NEXORA-AI-Windows-Installer` artifact. It contains `NEXORA-AI-Setup.exe`.

The installer includes the desktop UI and local inference runtime, but not model weights. Set `NEXORA_MODEL_PATH` to a compatible local GGUF model before starting the app. The installer is not code-signed, so Windows may display a SmartScreen warning.

## Browser mode

Terminal 1 — start the local API:

```powershell
$env:NEXORA_LOCAL_TOKEN = "your-private-token-of-at-least-32-characters"
$env:NEXORA_ALLOWED_ORIGIN = "http://localhost:5173"
$env:NEXORA_MODEL_PATH = "C:\Models\your-model.gguf"
py -m pip install -e ".[local-model]"
nexora-core
```

Terminal 2 — serve the interface:

```powershell
py -m http.server 5173 --directory web
```

Open `http://localhost:5173`, choose **Conexión**, paste the same local token, and connect.

## Local conversation storage

Conversations and messages are stored in SQLite on this computer:
- Windows: `%LOCALAPPDATA%\NEXORA AI\conversations.sqlite3`
- Other systems: `~/.local/share/nexora-ai/conversations.sqlite3`

Set `NEXORA_DATA_DIR` to choose another local folder. The web sidebar loads saved conversations from the local API. The database is not synchronized to a cloud service. Back it up yourself if you want to preserve conversations when moving computers.

## Privacy and security

The API binds only to `127.0.0.1` / `localhost`, requires a local bearer token for private endpoints, and validates the browser origin. The browser client only accepts localhost API addresses. Do not publish or share your token or local database.

The local model is an optional GGUF runtime using llama.cpp. NEXORA is not yet a foundation model trained from scratch; it is the local-first application and model runtime foundation.
