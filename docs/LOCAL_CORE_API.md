# NEXORA Local Core API (Milestone 2)

Base URL: `http://127.0.0.1:8765`

The service binds to loopback only, rejects non-local Host headers, validates browser Origin values, and requires a bearer token for private API routes.

## Configuration

- `NEXORA_LOCAL_TOKEN`: required secret, at least 32 characters.
- `NEXORA_ALLOWED_ORIGIN`: exact browser origin allowed by CORS; defaults to `http://localhost:5173`.
- `NEXORA_HOST`: optional; only `127.0.0.1` or `localhost` accepted.
- `NEXORA_PORT`: optional; defaults to `8765`.
- `NEXORA_MODEL_PATH`: absolute path to a local GGUF model file. If omitted, chat remains disabled.
- `NEXORA_MODEL_N_CTX`: optional context window, defaults to `4096`, allowed range 512–131072.

Install the optional runtime with `python -m pip install -e ".[local-model]"`. The model file is not included in this repository and must be obtained separately from a source whose model license permits your intended use.

## Endpoints

### GET /health

Unauthenticated process health and model readiness.

### GET /api/v1/status

Requires `Authorization: Bearer <token>`. Reports service and model readiness.

### POST /api/v1/chat

Requires bearer token and JSON body:

```json
{ "message": "Hello, NEXORA" }
```

When configured, the service sends the prompt to the local llama.cpp runtime. If the model is missing, fails to load, or errors during generation, the API returns an explicit error. It never fabricates an answer and never falls back to a cloud provider.

## Run from source

Generate a private random token locally and set it as `NEXORA_LOCAL_TOKEN`. Install with `python -m pip install -e ".[local-model]"`, set `NEXORA_MODEL_PATH` to your local GGUF file, then run `nexora-core` or `python -m nexora_core.server`.

To run diagnostics without the runtime, use `python -m pip install -e .`; chat remains disabled until a model is configured.

Run tests with `python -m unittest discover -s tests -v`.
