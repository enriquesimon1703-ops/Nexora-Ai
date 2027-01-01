# Desktop relay connector foundation

## Current behavior

The desktop has a fail-closed relay configuration boundary in
`nexora_core.relay`. It validates an optional relay URL and an explicit
opt-in flag, then reports one of these states:

- `disabled`: remote pairing was not requested (the default).
- `not_configured`: opt-in was requested, but no relay endpoint exists.
- `blocked_by_security_gate`: an endpoint is configured, but transport is
  still deliberately unavailable.

**This is not a working remote connection.** The connector does not create
sockets, resolve DNS, contact a relay, transmit payloads, or read prompts.
Its `send` method rejects every payload.

## Configuration

- `NEXORA_REMOTE_PAIRING_ENABLED`: optional boolean; defaults to false.
- `NEXORA_RELAY_URL`: optional secure `wss://` endpoint. Plain `ws://`,
  credentials embedded in the URL, query strings, and fragments are rejected.

Setting these variables does not activate remote access. The security gate is
not user-overridable.

## Required work before transport

1. Select and independently review a maintained, established cryptographic
   protocol/library; do not implement cryptography in NEXORA.
2. Complete the pairing threat-model review and adversarial protocol tests.
3. Define relay authentication, abuse controls, retention, availability, and
   incident response.
4. Implement device-bound key storage and explicit desktop approval.
5. Ensure the relay receives ciphertext only and cannot invoke the local Core.
6. Complete independent security review and privacy documentation.

The local Core remains loopback-only. Do not expose its HTTP API to a LAN,
Internet, tunnel, or relay.
