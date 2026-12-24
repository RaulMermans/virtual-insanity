# ADR 0016 — Live sessions in the SDK and CLI, and a loopback control bridge

- **Status:** Accepted (Sprint 10). Offline tests only; not validated on real hardware.
- **Amends:** 0014 (the SDK was synchronous missions only) and the first consequence of 0015 (nothing exposed the live session).
- **Related:** 0005 (local-first), 0015 (interactive live agent).

## Context

Sprint 9 built the live session, autonomy modes, and host desktop contract, but nothing could reach them. An interface such as an overlay or a hotkey helper will usually be a separate process, possibly not written in Python.

## Decision

1. **One construction path.** `VirtualInsanity.create_live_session` builds every session. The CLI and the bridge call it, so policy is applied in one place.
2. **Options only narrow the policy.** The stricter of the policy mode and the requested mode applies, exclusions are added, and `dry_run` is the default everywhere. A driver other than the in-memory fake needs `allow_host_desktop: true` in the operator's policy file.
3. **A handle owns the thread.** `LiveSessionHandle` runs the session in the background, so a caller can approve or cancel while the model works. The session itself is still the LangGraph graph from 0015.
4. **The bridge is newline-delimited JSON over loopback TCP, using only `asyncio`.** It binds to the literal addresses `127.0.0.1` or `::1` and refuses every other host, including names.
5. **Every connection authenticates first** with a random token made for that process. A wrong, missing, or late token closes the connection.
6. **One session, one owner.** The connection that starts a session owns it. Only the owner can steer, approve, decline, or resume. Any authenticated client may stop or hold the session, so a separate hotkey helper works. If the owner disconnects, the session is canceled and its resources are released.
7. **The operator sets the ceiling when launching the bridge.** A client can choose a stricter mode and more exclusions. It cannot choose the browser, the input files, or the provider.

## Consequences

- An approval needs the exact pending id, from the owning connection. Model output, page text, and steering text have no path to that call.
- The token protects against other users and web pages, not against programs running as the same user, which could read this process's memory anyway.
- Traffic is not encrypted, because it never leaves the machine.
- User takeover holds the session, as in 0015, so the user can hand control back. Resources are released on cancel, disconnect, or shutdown.
- One bridge serves one session at a time. The desktop has one pointer, so more would conflict.

## Alternatives

- WebSocket or HTTP: rejected for now. It adds a dependency or a parser, and makes the port reachable from web pages.
- Unix domain socket: file permissions would replace the token, but Windows support is uneven.
- Durable sessions that survive a disconnect: rejected; nobody would be there to approve or stop them.

## Reconsider if

A browser-based interface is needed, or sessions must run without an attached operator.
