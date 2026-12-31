# NEXORA AI Web Interface

The first browser interface is a static, dependency-free client in `web/`.

## Start on Windows

Open PowerShell in the repository folder.

Terminal 1 — start the local API:

```powershell
$env:NEXORA_LOCAL_TOKEN = "your-private-token-of-at-least-32-characters"
$env:NEXORA_ALLOWED_ORIGIN = "http://localhost:5173"
$env:NEXORA_MODEL_PATH = "C:\Models\your-model.gguf"
py -m pip install -e ".[local-model]"
nexora-core
```

Terminal 2 — serve the web interface:

```powershell
py -m http.server 5173 --directory web
```

Open `http://localhost:5173`, choose **Conexión**, paste the same local token, and connect.

The browser UI talks only to `127.0.0.1` or `localhost`. The token is held in page memory and is not written to local storage. Do not publish or share it.

If no GGUF model is configured, the interface will show the core's real not-configured state; it does not generate sample answers.
