# NEXORA AI

NEXORA AI is a local-first conversational assistant for Windows and the web.

## Project principles

- **Local-first inference:** conversations are processed by a model running on the user's own machine.
- **No silent cloud fallback:** if the local runtime or model is unavailable, the application must report that clearly.
- **Privacy by design:** local data storage, explicit permissions, and user-controlled data export and deletion.
- **One product, two clients:** a Windows desktop application and a browser interface connected to an authenticated local runtime.

## Current status

This repository is a clean starting point. No model runtime, chat interface, or production features have been implemented yet.

## Planned architecture

1. **Core service:** conversation orchestration, model sessions, streaming, settings, and permissions.
2. **Local model runtime:** adapter for a locally installed, license-compatible model.
3. **Desktop client:** Windows application and local runtime lifecycle.
4. **Web client:** browser UI that connects securely to the local service on the same computer.
5. **Quality and security:** automated tests, dependency review, threat modeling, and reproducible builds.

## Initial development milestones

- [ ] Define the supported Windows version and minimum hardware.
- [ ] Select a local inference runtime and a model with a compatible license.
- [ ] Implement a minimal local health-check service.
- [ ] Build a basic chat interface with truthful loading and error states.
- [ ] Add streaming responses and conversation persistence.
- [ ] Package and test the Windows application.

## Important

A browser page cannot directly load arbitrary model files from the user's computer. Web mode will require a local service running on that same computer and an explicit, authenticated connection to it.

NEXORA AI will not claim to have its own foundation model until one has actually been trained and evaluated. Early versions may use compatible open-weight models running locally.
