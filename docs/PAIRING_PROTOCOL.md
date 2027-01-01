# NEXORA device pairing protocol — implementation contract

**Status: protocol specification plus local registry groundwork.** This document narrows the design in [DEVICE_PAIRING.md](./DEVICE_PAIRING.md) into implementation requirements. A local SQLite registry now persists verified-device metadata and revocation state, but it is not connected to a pairing flow and cannot verify a cryptographic handshake. No relay, cryptographic handshake, or phone pairing flow is implemented. Remote access remains disabled.

## 1. Security boundary

The companion [pairing threat model](./PAIRING_THREAT_MODEL.md) records assets, trust boundaries, abuse cases, negative tests, and release gates. It is a draft for review, not a completed independent audit.


- NEXORA Core remains bound to loopback and continues to require its local bearer token.
- The relay is an untrusted message forwarder. It must never receive the local bearer token, model prompts, conversation history, uploaded documents, generated media, plaintext responses, or private keys.
- The desktop connector is the only component allowed to call the loopback Core API. It must perform authorization locally before forwarding a request.
- No inbound listener, router port forwarding, LAN binding, wildcard CORS, or public Core endpoint is permitted.
- The first remotely available capability, if approved after review, is chat-only. Other capabilities require separate permissions and explicit product decisions.

## 2. Pairing lifecycle

A pairing record has one of these states:

| State | Meaning | Allowed next states |
|---|---|---|
| `created` | Desktop requested a pairing session; no phone has joined | `phone_pending`, `expired`, `cancelled` |
| `phone_pending` | A phone presented the one-time code and is awaiting approval | `approved`, `rejected`, `expired`, `cancelled` |
| `approved` | Both endpoints confirmed the same verification phrase and completed authenticated key establishment | `revoked` |
| `rejected` | User rejected the request | terminal |
| `expired` | The short-lived session expired | terminal |
| `cancelled` | Desktop cancelled before approval | terminal |
| `revoked` | Previously paired device was explicitly revoked | terminal |

Requirements:

1. Pairing identifiers are generated with a cryptographically secure random generator, are single-use, and expire after at most five minutes.
2. The QR payload contains only the relay origin, protocol version, and opaque one-time pairing identifier. It contains no access token, private key, device secret, or user content.
3. Desktop and phone independently display a short verification phrase derived from the authenticated handshake transcript. Approval is blocked until the user confirms the phrases match on both devices.
4. The desktop must show the requesting device and require explicit approval. A phone-side confirmation alone is insufficient.
5. A successful pairing creates a distinct device identity and a default permission set of `chat:read_write` only.
6. Reject, cancel, expiry, and revoke invalidate outstanding pairing/session credentials. Replays and duplicate approvals must fail closed.
7. Revocation is immediate at the desktop authorization layer, even if the relay is unavailable.

## 3. Control-plane contracts

All control-plane requests use TLS. The relay must validate schema, size, expiry, state transitions, and rate limits. Unknown protocol versions and unknown fields in security-sensitive messages are rejected.

### Create pairing session

Desktop to relay:

```json
{
  "protocol_version": 1,
  "operation": "pairing.create",
  "desktop_label": "NEXORA on this PC"
}
```

Relay response:

```json
{
  "protocol_version": 1,
  "pairing_id": "opaque-random-single-use-value",
  "expires_at": "2027-01-01T00:00:00Z"
}
```

The example values are illustrative, not credentials. The relay must not treat `desktop_label` as an identity claim.

### Phone joins

Phone to relay:

```json
{
  "protocol_version": 1,
  "operation": "pairing.join",
  "pairing_id": "opaque-random-single-use-value",
  "phone_label": "NEXORA on iPhone"
}
```

The relay notifies the desktop that a phone is waiting. It does not approve the phone.

### Approval and rejection

Approval must be bound to the authenticated handshake transcript and both device public keys. A relay message that merely says `approved: true` is never sufficient proof of device identity or user consent. The desktop and phone each confirm the same transcript-derived verification phrase locally.

The implementation must use a vetted, maintained implementation of a reviewed authenticated key-establishment protocol. Do not design custom cryptography, derive keys from the pairing code, or reuse the local Core bearer token as a device credential. The exact protocol suite and library require a separate security review before implementation.

## 4. Data-plane envelope

After pairing, the relay may forward only bounded opaque ciphertext envelopes. The outer envelope is routing metadata; the encrypted inner message is authenticated end-to-end between the paired devices.

Illustrative outer envelope:

```json
{
  "protocol_version": 1,
  "session_id": "opaque-session-reference",
  "message_id": "unique-random-message-reference",
  "sender_device_id": "opaque-device-reference",
  "recipient_device_id": "opaque-device-reference",
  "sequence": 42,
  "expires_at": "2027-01-01T00:00:30Z",
  "ciphertext": "base64url-encoded-authenticated-ciphertext"
}
```

The envelope must not include plaintext operation names, prompts, file names, content types, model output, or local API tokens. Use authenticated encryption from the selected reviewed protocol; enforce nonce uniqueness and bind protocol version, session, sender, recipient, sequence, and expiry as authenticated associated data where supported.

Initial limits:
- Maximum encoded envelope size: 256 KiB.
- Maximum lifetime in transit: 30 seconds.
- Strict per-device and per-session rate limits.
- Monotonically increasing per-session sequence numbers; reject duplicates and out-of-window messages.
- The relay stores ciphertext only in short-lived queues and deletes it on delivery, expiry, or session revocation.

The desktop decrypts and validates the inner request, checks device status and permission, applies local request-size limits, and only then calls the loopback API. The phone verifies the response belongs to the active paired session before displaying it.

### In-memory mailbox prototype boundary

`nexora_core.relay_sessions.InMemoryRelaySessionRegistry` and `nexora_core.relay_mailbox.InMemoryRelayMailbox` are volatile, bounded primitives only; they are not a deployed relay or network endpoint. A reviewed adapter must call `register_verified_session` only after cryptographic peer authentication and desktop approval. The mailbox then requires an active session, an authenticated sender identity matching the envelope, and a sender/recipient pair registered to that session. It rejects non-increasing per-session sender sequence numbers, limits queued messages and bytes, expires messages and sessions, and purges queued messages immediately on session revocation. Session IDs cannot be re-registered within the process. Neither component performs a handshake, cryptographic authentication, session-key verification, distributed replay protection, durable state, transport, or authorization. Their state is process-local and must not be treated as production replay protection. Do not connect them to an untrusted network or enable remote pairing.

### Current implementation boundary

`nexora_core.relay_envelope.validate_opaque_envelope` performs strict structural checks on the outer envelope: exact field allowlist, protocol version, opaque identifier shape, distinct sender/recipient, positive sequence, timezone-aware expiry within 30 seconds, base64url ciphertext shape, and a 256 KiB serialized-size ceiling. It does **not** authenticate the sender, decrypt ciphertext, prevent replay by itself, enforce device permissions, or transmit data. Those checks require the reviewed cryptographic/session layer and desktop authorization agent; this validator must never be treated as proof of trust.

## 5. Authorization model

Permissions are explicit, versioned, and evaluated on the desktop for every operation.

| Permission | Initial release |
|---|---|
| `chat:read_write` | Allowed only after pairing and desktop approval |
| `documents:upload` | Denied |
| `media:generate` | Denied |
| `media:read` | Denied |
| `devices:manage` | Denied to phone; desktop-local only |
| `core:admin` | Denied |

No client-supplied permission claim is trusted. The desktop stores the authoritative permission set and can revoke it without contacting the relay. Any permission expansion requires a new explicit approval and audit event.

## 6. Audit and privacy

Record only security metadata: event type, timestamp, opaque device reference, outcome, and coarse failure code. Never log message plaintext, prompts, documents, media, keys, QR payloads, pairing codes, authorization headers, or ciphertext contents. Define retention and deletion behavior before operating a relay.

## 7. Required tests before enabling the feature

- Expired, reused, malformed, and guessed pairing identifiers are rejected.
- Pairing code cannot be used to derive or impersonate a device key.
- Wrong verification phrase, wrong desktop, and unapproved phone are rejected.
- Duplicate approval, duplicate message ID, replayed sequence, expired envelope, and altered ciphertext are rejected.
- Revocation blocks requests immediately while online and offline.
- Unknown protocol versions, oversized payloads, rate-limit violations, and malformed JSON fail closed.
- Relay inspection confirms that it cannot read prompts, documents, responses, local tokens, or private keys.
- Core remains loopback-only and its existing host, origin, and bearer-token checks remain unchanged.

## 8. Release gate

Do not enable remote pairing until the protocol suite and implementation library are selected, the threat model is reviewed, automated adversarial tests pass, relay data handling is documented, and an independent security review has addressed the implementation. Until then, NEXORA remains local-only.
