# NEXORA AI — Product Scope and Roadmap

## Product goal

Build a polished Windows assistant whose inference, conversation history, memories, and user settings stay on the user's computer. The browser interface is a local client; the desktop app bundles the local service and interface into one Windows experience.

## Implemented foundation

- Local Python core with loopback-only HTTP API and bearer-token authentication.
- Optional llama.cpp adapter for compatible local GGUF models.
- Explicit error states when the model is missing or fails to load; no cloud inference fallback.
- Windows desktop launcher with native model picker and persistent model selection.
- Managed local GGUF library and background model loading.
- Browser/desktop chat UI with local conversation history, search, rename, and delete.
- Explicitly managed persistent memories and model personality/settings.
- Local PDF, TXT, and DOCX text extraction for the current inference request.
- Versioned JSON conversation export and merge-style import.
- Windows x64 installer workflow and automated core tests.

## Product boundaries

- NEXORA is an application and local runtime integration, not a foundation model trained from scratch.
- Model weights are selected by the user and are not bundled with the installer.
- The application does not provide cloud model fallback.
- Remote access, plugin execution, and arbitrary computer control are outside the current release scope.
- Document OCR for image-only scans is not currently included.

## Next release priorities

1. **Installer and startup reliability:** verify clean-machine installation, app startup/shutdown, occupied-port behavior, and recovery after an interrupted launch.
2. **Model compatibility guidance:** document supported model formats, practical RAM/VRAM expectations, and model-license checks without automatically downloading weights.
3. **Privacy controls:** provide clear controls and explanations for local data location, backup handling, and deletion.
4. **Release quality:** add repeatable smoke tests for the packaged Windows app and maintain a concise release checklist.

## Acceptance criteria

1. The desktop app starts without requiring the user to configure a cloud account.
2. The app clearly distinguishes service readiness from model readiness.
3. A missing or invalid GGUF model produces an explicit error, never a simulated response.
4. Inference is performed by the configured local runtime only.
5. Conversations, memories, and settings are stored locally.
6. The Windows installer can be built reproducibly by the repository's CI workflow.
