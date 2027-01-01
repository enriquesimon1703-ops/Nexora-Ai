# Secure phone-to-desktop pairing — design

## Current boundary

The current NEXORA Core is deliberately loopback-only. It accepts requests addressed to `localhost` / `127.0.0.1`, checks the browser Origin, and authenticates private API routes with a local bearer token. The public GitHub Pages interface is a separate static frontend.

A phone cannot use `127.0.0.1` to reach the Windows computer: on the phone, that address refers to the phone itself. Do not solve this by opening the Core port on the router, binding the API to all network interfaces, or copying the desktop bearer token into a public website.

## Security review status

A draft threat model is available in [PAIRING_THREAT_MODEL.md](./PAIRING_THREAT_MODEL.md). It identifies assets, trust boundaries, attacker scenarios, required negative tests, and release gates. This is preparation for review, not an independent security approval; remote pairing remains disabled.

## Recommended architecture

Use an authenticated outbound desktop connection to a small pairing relay:

1. **Desktop creates a pairing session.** NEXORA Core asks the relay for a short-lived pairing session. The desktop displays a QR code containing only a random, single-use pairing identifier and relay URL.
2. **Phone approves the pairing.** The user scans the QR code in the NEXORA PWA, reviews the desktop name and a short verification phrase, then explicitly approves.
3. **Both sides establish a device identity.** Each device generates its own key pair. The relay binds the public keys after the one-time approval. Private keys remain on their respective devices.
4. **Desktop keeps an outbound connection.** The Windows app maintains an authenticated outbound WebSocket to the relay. No inbound port is opened on the PC.
5. **End-to-end protected requests.** Phone-to-desktop messages are encrypted for the paired desktop key. The relay forwards opaque envelopes and must not receive prompts, files, model output, local API tokens, or decryption keys.
6. **Local authorization remains local.** The desktop agent validates the paired device identity and maps it to a narrow permission set before forwarding an allowed operation to the loopback API. The local bearer token is never sent to the phone or relay.
7. **Revocation and expiry.** Pairing codes expire quickly and are single-use. The desktop can list paired devices and revoke any device immediately. Revoke also invalidates relay sessions.

## Security requirements

- TLS for all transport connections; authenticated, outbound-only desktop connectivity.
- Cryptographically random pairing identifiers, short expiry, single use, and rate limits.
- Explicit approval on the desktop and phone; show a matching verification phrase to resist relay substitution.
- Per-device keys, authenticated encryption, replay protection, request IDs, and bounded message sizes.
- No wildcard CORS, no public Core listener, no router port forwarding, and no bearer-token reuse.
- Relay stores only routing metadata and short-lived encrypted envelopes; define retention limits and publish the data flow.
- Separate permissions for chat, document upload, media generation, and administrative actions. Start with chat-only access.
- Pairing, authorization, revocation, and failed-attempt events are auditable without logging prompts, files, tokens, or generated content.

## Delivery phases

1. Pairing protocol and threat-model review.
2. Relay service prototype with encrypted opaque message forwarding.
3. Windows desktop connector and device registry.
4. iPhone PWA pairing screen, QR scan, approval, and device management.
5. Automated tests for expiry, replay, revocation, wrong-device approval, rate limits, and relay tampering.
6. Security review before enabling remote access for real users.

## Not implemented yet

This document is an architecture decision, not a working remote-access feature. A local SQLite device-registry foundation now stores device labels, SHA-256 key fingerprints, explicit chat-only permissions, active/revoked state, and revocation timestamps. It is not connected to any pairing flow and does not authenticate a device by itself. The app remains local-only until the relay, reviewed cryptographic protocol, device authorization integration, and adversarial tests are implemented and reviewed. The relay must not be deployed with access to the Core API or user content.
