# NEXORA desktop operation authorization

**Status: local policy prototype only.** This document describes a process-local approval gate. It is not a pairing implementation, security audit, or production remote-access feature.

## Implemented boundary

The desktop authorization module provides:

- A single supported permission: chat read/write. Unknown permissions fail closed.
- A request queue containing only opaque request metadata (device, session, permission, expiry). It does not retain prompts, messages, files, or operation payloads.
- Explicit approval or rejection through a desktop-local method.
- A short approval lifetime (at most 60 seconds), bounded pending queue, and one-time consumption.
- A fresh check of the paired-device registry and active session when the approval is consumed. Revocation therefore blocks a previously approved but not yet consumed request.
- Binding of approval to the exact device, session, and permission.

The gate returns an authorization decision only. It does not execute an operation, call the Core API, open a socket, authenticate a peer, decrypt a message, or provide an HTTP endpoint.

## Required call order for a future adapter

1. Authenticate the peer and decrypt/validate the request using the separately selected and reviewed protocol implementation.
2. Verify that the authenticated device identity is the sender identity bound to the active session.
3. Call request_operation with the verified device, session, and requested permission.
4. Present the request in the local desktop UI. The user must make an explicit decision; phone-side approval is not sufficient.
5. Call approve only from the trusted desktop UI interaction.
6. Before dispatch, call consume_approval and re-check device status, permission, session, and exact request context.
7. Validate the operation payload independently, then call the loopback-only Core API using the desktop-held local credential.

Never expose approve or consume_approval as unauthenticated network endpoints. Never accept a client-supplied boolean as proof of desktop approval. The adapter must not treat this module as peer authentication or as a substitute for cryptographic verification.

## Not implemented

- QR pairing, relay transport, cryptographic handshake, key storage, or end-to-end encryption.
- A desktop approval window or user interface.
- A remote request adapter or connection to the Core API.
- Persistent approvals, audit log, or production rate limiting.
- Image/video permissions or device-management permissions.

Remote pairing remains disabled. Do not connect this prototype to an untrusted network or advertise remote phone control as available.
