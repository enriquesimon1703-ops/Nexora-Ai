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


### GET /api/v1/devices

Requires bearer token. Returns locally registered device metadata, including label, public-key fingerprint, permissions, and active/revoked status. This is a desktop-local management endpoint; it does not create a pairing or authenticate a remote device.

Response includes `remote_pairing_enabled: false` while the secure relay and reviewed handshake are not implemented.

### POST /api/v1/devices/{device_id}/permissions

Requires bearer token and JSON body:

```json
{ "permissions": ["chat:read_write"] }
```

Only the currently supported `chat:read_write` permission may be assigned. An empty list removes all permissions. Unknown permissions are rejected. Only active registered devices can be updated.

### DELETE /api/v1/devices/{device_id}

Requires bearer token. Revokes an active device locally. Repeated revocation returns a not-found/inactive response. Revocation prevents future local authorization checks from passing.

The API intentionally has no endpoint to register a device. Registration must only be called by a future pairing implementation after a reviewed cryptographic handshake and explicit user approval. These management routes do not enable remote access; Core remains loopback-only.


## Desktop device-management interface

The Windows/web interface includes a **Dispositivos** panel. With the local Core connected and authenticated, it lists registered devices, displays their status and a shortened key fingerprint, allows the supported chat permission to be enabled or removed, and can revoke an active registry entry. The panel does not register devices or establish remote sessions. Until the reviewed pairing protocol and relay exist, the interface explicitly reports remote pairing as disabled.

## Run from source

Generate a private random token locally and set it as `NEXORA_LOCAL_TOKEN`. Install with `python -m pip install -e ".[local-model]"`, set `NEXORA_MODEL_PATH` to your local GGUF file, then run `nexora-core` or `python -m nexora_core.server`.

To run diagnostics without the runtime, use `python -m pip install -e .`; chat remains disabled until a model is configured.

Run tests with `python -m unittest discover -s tests -v`.
