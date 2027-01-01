# HALO inference handoff

What Virtual Insanity needs from HALO, and what already works. Written for the HALO maintainers. HALO was read, not changed.

- **Checked:** 2026-12-31 and 2027-01-01 against the running HALO Core 0.1.0 and its source.
- **Client:** `src/virtual_insanity/models/halo.py`, decision in [ADR 0018](../adr/0018-halo-as-local-inference-authority.md).

## Requests, in order

### 1. Register the application: done

Virtual Insanity has its own application id and token, and may use `x3-ollama-qwen36-35b` through `POST /inference/chat`. Real use on 2027-01-01: 9 calls, and later 145 test calls, none of which was refused or failed.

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

### 4. Stop an answer that is running

On `POST /inference/chat` a disconnect only removes a request that still waits. Once the model has started, HALO lets it finish and keeps the turn occupied. An operator who cancels therefore waits for the GPU as long as the answer lasts. Virtual Insanity needs:

- a disconnect, or an explicit call with the request id, that ends the generation;
- an answer that says whether the model really stopped, so that the client never guesses;
- the turn free for the next request within 5 seconds.

Measured with 8 cancels of answers of up to 200 tokens: by HALO's records all 8 had started, ran to their limit, and ended 1.5 to 2.3 seconds after the disconnect. They are recorded as succeeded, although nobody received them. On direct Ollama, closing the connection made the model ready again within 0.8 seconds (20 cancels). HALO's streaming route and its jobs can be cancelled, but the request names a capability instead of a model. A qualified actor is tied to one exact model, so they are not used.

## What the client already does

| Topic | Behavior | Checked with |
| --- | --- | --- |
| Identity | Reads the model's digest from `/models/:id`, and refuses a reply that names another model | Live HALO; the refusal with the stand-in |
| Refusal | Reports `401` as `halo_unauthorized` and stops | Live HALO |
| Deadline | Sends `x-halo-deadline-ms` | Stand-in |
| Busy | Retries a refused admission at most twice, after `Retry-After` | Stand-in |
| Uncertain result | Never sends again after a timeout or a lost connection | Stand-in |
| No fallback | Never calls Ollama | Stand-in |
| Tool history | Gives every call an id, and turns results of tools no longer offered into plain text, because HALO refuses them | Stand-in |

The stand-in is a small local server that copies the documented contract. It proves how the client behaves, not how HALO does.

Each request also carries an `x-request-id` that starts with `vi-`, so a request can be found in HALO's records.

## Open points

- **Repeats.** After a provider error the agent loop may ask the model again as a new turn. HALO counts that as a repeat if it asks for the same step, because the first request may have run. The session must decide, not the client.
- **Tool calling** is marked experimental in HALO's model record.
- **No streaming.** A live turn is a short JSON action that is checked as a whole before it runs, so streaming would not make it faster. It is not requested.

## Acceptance test after registration

1. A text request with tools returns a call, the right model id, and token counts.
2. A wrong token is refused.
3. A client that disconnects while its request is waiting is removed from the queue. On `POST /inference/chat` a disconnect does not stop a model that has already started, so the time until the GPU is free is recorded, not judged. The 5-second target stays open until HALO can stop a running request.
4. The development sessions give the same result through HALO as through Ollama with thinking off. **Not met on 2027-01-01:** 45 of 50 against 50 of 50. One case got another final label in all five runs.
