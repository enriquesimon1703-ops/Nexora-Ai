# NEXORA phone pairing — threat model

**Status: pre-implementation review draft. Remote pairing is disabled.**

This document is a security review aid, not evidence that pairing has been implemented or independently audited.

## 1. Scope and security goals

The proposed feature connects an iPhone PWA to a Windows NEXORA desktop through an outbound-only relay. The relay is not trusted with user content or device secrets.

Security goals:

- Only a device explicitly approved by the desktop owner can issue the initially permitted chat operation.
- The relay cannot read prompts, responses, conversation history, files, generated media, local bearer tokens, or private keys.
- A phone cannot turn the Core into a LAN- or Internet-facing service.
- Revocation is enforced by the desktop even when the relay is unavailable.
- Pairing attempts expire, are single-use, and cannot be replayed.
- The user can identify the desktop and phone participating in the handshake before approving.

Out of scope for the first release: file transfer, media generation, remote administration, device management from the phone, multi-user accounts, and public/shared computers.

## 2. Assets to protect

| Asset | Security impact if exposed or modified |
|---|---|
| Local Core bearer token | Full local API access within its permissions |
| Desktop and phone private keys | Device impersonation and session compromise |
| Pairing state and one-time identifier | Unauthorized or substituted pairing |
| Prompts, responses, chat history | Private user content disclosure |
| Documents and generated media | Private data disclosure |
| Device registry and permissions | Unauthorized access or persistent access |
| Relay credentials and routing metadata | Session disruption, correlation, or impersonation attempts |

## 3. Trust boundaries

1. **Windows desktop:** trusted execution boundary; stores its private key and authoritative device registry; connects outbound to relay; remains the only process that can call Core.
2. **iPhone PWA:** partially trusted client; holds its own device key; must not receive the Core bearer token.
3. **Relay:** untrusted transport; sees only the minimum routing metadata and opaque, short-lived ciphertext envelopes.
4. **Core API:** loopback-only; validates local bearer token, host and origin; never accepts remote traffic directly.
5. **Browser and operating system:** local platform boundaries; XSS, malicious extensions, compromised endpoints, and stolen unlocked devices remain relevant risks.

## 4. Adversaries and abuse cases

- **Malicious network observer:** attempts to read or alter traffic. Mitigation: TLS plus end-to-end authenticated encryption.
- **Malicious or compromised relay:** substitutes peers, replays messages, delays or drops traffic, or attempts to inspect content. Mitigation: authenticated key establishment, transcript-bound verification phrase, strict sequence/expiry checks, ciphertext-only forwarding.
- **Nearby person scanning a QR code:** attempts to claim an active pairing. Mitigation: short expiry, single use, explicit desktop approval, matching phrase on both endpoints.
- **Remote attacker guessing pairing identifiers:** attempts brute-force joins. Mitigation: high-entropy random identifiers, rate limits, generic errors, attempt limits, short TTL.
- **Previously approved but revoked device:** attempts to reuse stale credentials. Mitigation: desktop-side authorization on every operation and session invalidation; local revocation must not depend on relay availability.
- **Malicious webpage or injected script:** attempts to steal pairing material or invoke local APIs. Mitigation: strict origin policy, CSP review, no token in URL/storage/QR, narrow bridge surface, output escaping, dependency review.
- **Compromised phone or PC:** reads data available to that endpoint. This cannot be fully mitigated by the relay protocol; communicate this limitation clearly.

## 5. Required protocol decisions before implementation

Do not write custom cryptographic primitives. Select a maintained, independently reviewed protocol/library and document:

- authenticated key-establishment suite and peer identity binding;
- key storage and recovery behavior on Windows and iOS;
- transcript encoding and verification-phrase derivation;
- authenticated-encryption nonce and associated-data rules;
- key rotation and session resumption behavior;
- relay authentication and credential rotation;
- maximum message size, expiry, replay window, and rate limits;
- relay metadata retention and deletion behavior.

A QR code is only an invitation locator. It must never contain a bearer token, private key, long-lived device secret, user content, or authority to approve a device.

## 6. Mandatory negative tests

- Expired, reused, malformed, and guessed pairing identifiers fail closed.
- A QR from another desktop cannot be substituted without a verification mismatch.
- No phone is authorized before desktop approval.
- Different verification phrases block approval.
- Duplicate approvals and replayed/out-of-order messages are rejected.
- Tampered ciphertext and wrong recipient keys are rejected.
- Revocation blocks an already-open session immediately at the desktop.
- Oversized payloads, unknown protocol versions, malformed fields, and rate-limit violations are rejected.
- Relay logs, storage, and traces contain no user content or secret material.
- Core rejects non-loopback bind addresses and no HTTP endpoint can directly register an unverified device.

## 7. Release gates

Remote pairing must remain disabled until all gates are complete:

1. Threat model reviewed and accepted.
2. Protocol and cryptographic library selected and reviewed.
3. Windows and iOS key storage design reviewed.
4. Relay data-flow, retention, operations, and incident response documented.
5. Adversarial tests pass in CI.
6. Independent security review completed.
7. User-facing privacy and security documentation published.

## 8. Current implementation status

Implemented groundwork: local device metadata registry, allowlisted chat permission, permission updates, revocation, authenticated local management API, and desktop UI for viewing/managing existing registry records.

Not implemented: relay, QR invitation, phone scanning/approval, cryptographic handshake, end-to-end encrypted transport, remote authorization agent, or remote session lifecycle. Existing registry entries are not proof that a device completed a handshake. The Core remains loopback-only.
