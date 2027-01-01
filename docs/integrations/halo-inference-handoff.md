# HALO inference handoff

What Virtual Insanity needs from HALO, and what already works. Written for the HALO maintainers. HALO was read, not changed.

- **Checked:** 2026-12-31 against the running HALO Core 0.1.0 (commit `bda2c62`) and its source.
- **Client:** `src/virtual_insanity/models/halo.py`, decision in [ADR 0018](../adr/0018-halo-as-local-inference-authority.md).

## Requests, in order

### 1. Register the application (blocks everything else)

Every request is refused today with `401 APPLICATION_UNAUTHORIZED`. Virtual Insanity needs:

- an application id, for example `virtual-insanity`;
- its own token, handed over as a file readable by its owner only;
- access to `x3-ollama-qwen36-35b` through `POST /inference/chat`.

### 2. A workload profile

| Value | Needed | Default today |
| --- | --- | --- |
| Request size | 65,536 bytes is enough for live sessions | 65,536 |
| Tools per request | 8 for live sessions, up to 24 for the agent | 16 |
| Output | 1,024 tokens, reasoning off | 1,200 |
| Longest wait | 60 s for a live session, 240 s for the agent | set by HALO |
| Requests at once | 1 | - |

A live session sends one request at a time, about 1,300 input tokens each, and usually gets an answer in 1 to 2 seconds on the warm model.

### 3. Local pictures

HALO accepts only pictures at approved HTTPS addresses. Screenshots are private and exist only on this machine, so they cannot be sent that way. Virtual Insanity needs:

- one PNG inside the request, up to 2 MB, at most 1920 pixels wide;
- a promise that the picture is neither stored nor logged;
- no resizing, or the size that was used in the reply. Ollama shrinks large pictures without saying so, which moves every coordinate;
- JSON schema output in the same request, up to 450 tokens;
- `qwen2.5vl:7b` registered (digest starts with `5ced39df`).

Until then the grounding model runs directly on Ollama, outside HALO's control.

## What the client already does

| Topic | Behavior | Checked with |
| --- | --- | --- |
| Identity | Reads the model's digest from `/models/:id`, and refuses a reply that names another model | Live HALO (digest), stand-in (reply) |
| Refusal | Reports `401` as `halo_unauthorized` and stops | Live HALO |
| Deadline | Sends `x-halo-deadline-ms` | Stand-in |
| Busy | Retries a refused admission at most twice, after `Retry-After` | Stand-in |
| Uncertain result | Never sends again after a timeout or a lost connection | Stand-in |
| No fallback | Never calls Ollama | Stand-in |
| Tool history | Gives every call an id, and turns results of tools no longer offered into plain text, because HALO refuses them | Stand-in |

The stand-in is a small local server that copies the documented contract. **No answer from a model has been received through HALO.**

## Open points

- **Cancellation.** Corrected on 2027-01-01 by the HALO maintainers: on `POST /inference/chat` a disconnect only cancels a request that is still waiting. Once the model has started, HALO lets it finish and keeps the turn occupied. A cancel can therefore not free the GPU early on this route.
- **Repeats.** After a provider error the agent loop may ask the model again as a new turn. HALO asks clients not to repeat a request that may have run. Answer from HALO: a new turn counts as a repeat if it asks for the same step, because the first request may have run. The session must decide, not the client.
- **Tool calling** is marked experimental in HALO's model record.

## Acceptance test after registration

1. A text request with tools returns a call, the right model id, and token counts.
2. A wrong token is refused.
3. A client that disconnects while its request is waiting is removed from the queue. On `POST /inference/chat` a disconnect does not stop a model that has already started, so the time until the GPU is free is recorded, not judged. The 5-second target stays open until HALO can stop a running request.
4. The development sessions give the same result through HALO as through Ollama with thinking off.
