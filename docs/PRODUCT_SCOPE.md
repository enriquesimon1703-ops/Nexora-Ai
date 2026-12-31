# NEXORA AI — Initial Product Scope

## Product goal

Build a conversational assistant for Windows and the browser, with inference performed locally on the user's computer.

## First release boundary

The first release is deliberately small:

- A local service that starts and stops reliably.
- A health endpoint that reports whether the service and model are ready.
- A chat interface that can submit a message and display a response.
- Clear error states when no model is installed or the runtime is unavailable.
- No cloud inference fallback.

## Web connection model

The browser client connects only to a local service on the same computer. The service must validate the browser origin and use a secure pairing flow or equivalent authentication. It must not expose an unauthenticated network listener.

## Model policy

Before selecting a model, verify:
- The model's license permits the intended use and distribution.
- The runtime supports the target Windows hardware.
- Memory and disk requirements are documented.
- The model can be obtained from a trusted source and its checksum verified.

## Not in the first milestone

- Training a foundation model from scratch.
- Remote access from other devices.
- Plugin execution or arbitrary computer control.
- Cloud-based model fallback.
- Automatic collection of conversation content.

## Acceptance criteria for the first milestone

1. The app can report whether the local service is running.
2. The app clearly distinguishes service-ready from model-ready.
3. Missing model files produce a clear error, not a simulated answer.
4. No conversation is sent to a cloud inference provider.
5. The setup instructions can be followed on a clean Windows machine.
