# ADR 0018 — HALO is the preferred local inference provider

- **Status:** Accepted in code (Sprint 11.1). Live use waits for the owner to register this application with HALO.
- **Related:** 0004 (model provider abstraction), [HALO handoff](../integrations/halo-inference-handoff.md).

## Context

HALO decides which models run on the EVO X3 and who may use the GPU. Virtual Insanity called Ollama directly, so HALO could not see or limit that load.

Virtual Insanity must also work on machines without HALO.

## Decision

1. **HALO is a provider like any other.** `VI_MODEL_PROVIDER=halo` selects `HaloProvider`. There is no default and no automatic choice.
2. **No fallback.** If HALO refuses, is busy, or lacks a model, the caller gets a typed error. Nothing retries the request on Ollama.
3. **Direct Ollama stays** for machines without HALO and for diagnostics. It must be chosen in the settings.
4. **Same prompts.** `HaloProvider` reuses the prompt and parsing code of the Ollama provider and translates only the transport. Results from both can then be compared.
5. **Only a refused admission is retried,** at most twice, and only when HALO says how long to wait. After a timeout or a lost connection the request may have run, so the provider does not send it again.
6. **The credential is a file** readable by its owner only. It is never a setting value, a log line, or part of an error.
7. **A request HALO cannot carry fails before it is sent.** Examples are a picture, or more than 16 tools. Nothing is dropped silently.

## Consequences

- Pictures cannot go through HALO today, so the grounding model still runs directly on Ollama. This is a known gap in the authority, not a supported design.
- HALO runs `qwen3.6:35b` with reasoning off. Actor results count for HALO only if they were measured that way.
- The agent loop may ask the model again after a provider error. That is a new turn with its own budget, but to HALO it can look like a repeat. The handoff lists it as an open point.

## Reconsider if

HALO accepts local pictures, or needs a streaming connection to cancel work.
