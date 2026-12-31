# NEXORA Local Core API (Milestone 1)

Base URL: `http://127.0.0.1:8765`

The service binds to loopback only. It rejects non-local Host headers, validates browser Origin values, and requires a bearer token for private API routes.

## Configuration

- `NEXORA_LOCAL_TOKEN`: required secret, at least 32 characters.
- `NEXORA_ALLOWED_ORIGIN`: exact browser origin allowed by CORS; defaults to `http://localhost:5173`.
- `NEXORA_HOST`: optional; only `127.0.0.1` or `localhost` accepted.
- `NEXORA_PORT`: optional; defaults to `8765`.

Keep the token private. Do not commit it, place it in frontend source, or expose it to other machines.

## Endpoints

### GET /health

Unauthenticated process health. Does not disclose user data.

### GET /api/v1/status

Requires `Authorization: Bearer <token>`. Reports service and model readiness.

### POST /api/v1/chat

Requires bearer token and JSON body:

```json
{ "message": "Hello, NEXORA" }
```

Until a real local model adapter is integrated, this endpoint returns HTTP 503 with `MODEL_NOT_CONFIGURED`. It never fabricates an answer and never falls back to a cloud provider.

## Run from source

Generate a private random token locally, then set it as `NEXORA_LOCAL_TOKEN`. Install the project in editable mode with `python -m pip install -e .`, then run `nexora-core` or `python -m nexora_core.server`.

Run tests with `python -m unittest discover -s tests -v`.
