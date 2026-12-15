# ADR 0011 — Isolated visual desktop modality

- **Status:** Accepted (Sprint 5)
- **Context:** Visual computer use was a contract ID only. Adding it must not create a second agent or control the host GUI.
- **Decision:** Visual execution is an authorized LangGraph modality. A host-controlled Docker worker provides Xvfb + Openbox. The primary model proposes `desktop_*` tools; Qwen2.5-VL observes; deterministic code maps coordinates and talks to xdotool via fixed argv templates.
- **Alternatives:** Host X11 socket; a separate desktop agent; OSWorld; treating mouse as read-only.
- **Consequences:** Requires Docker and a built worker image. Visual stays off unless `--enable-visual`. Mouse/keyboard use `desktop_interaction`, not workspace write.
- **Tradeoffs:** Container GUI is slower and less diverse than a real desktop. Isolation is model-facing, not a secure enclave.
- **Reconsider if:** Isolation cannot be demonstrated, or a later sprint needs a different display server under the same authorization boundary.
