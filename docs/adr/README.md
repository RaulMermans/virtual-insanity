# ADR index

Three numbers were used more than once: `0009` (2 files), `0010` (2), and `0011` (4). The files keep their names, because sprint reports link to those paths. **Cite a colliding ADR by its canonical ID below**, not by its number alone.

New ADRs take the next free number: `0018`.

| Canonical ID | File | Decision | Status |
| --- | --- | --- | --- |
| 0001 | [0001-langgraph-orchestration.md](0001-langgraph-orchestration.md) | LangGraph as canonical orchestration | Accepted |
| 0002 | [0002-hybrid-execution.md](0002-hybrid-execution.md) | Hybrid execution architecture | Accepted |
| 0003 | [0003-python-uv.md](0003-python-uv.md) | Python 3.12 and uv | Accepted |
| 0004 | [0004-model-provider-abstraction.md](0004-model-provider-abstraction.md) | Model-provider abstraction | Accepted |
| 0005 | [0005-local-first-privacy.md](0005-local-first-privacy.md) | Local-first, private by default | Accepted |
| 0006 | [0006-evaluation-observability.md](0006-evaluation-observability.md) | Evaluation and observability | Accepted |
| 0007 | [0007-optional-reeprov.md](0007-optional-reeprov.md) | Optional Reeprov integration | Accepted (documentation only) |
| 0008 | [0008-public-code-private-data.md](0008-public-code-private-data.md) | Public source, private runtime data | Accepted |
| **0009-A** | [0009-state-persistence.md](0009-state-persistence.md) | State persistence and durable execution | Accepted (implementation deferred) |
| **0009-B** | [0009-sprint-06.1-hybrid-reliability-and-transfer.md](0009-sprint-06.1-hybrid-reliability-and-transfer.md) | Single-modality-first routing, visual outcomes, desktop transfer, runtime evaluation | Accepted (Sprint 6.1) |
| **0010-A** | [0010-huggingface-publication.md](0010-huggingface-publication.md) | Hugging Face publication and certification | Accepted (process) |
| **0010-B** | [0010-sprint-06.2-runtime-owned-completion-and-protocol-repair.md](0010-sprint-06.2-runtime-owned-completion-and-protocol-repair.md) | Runtime-owned verified completion, protocol repair | Accepted |
| **0011-A** | [0011-bounded-agent-graph.md](0011-bounded-agent-graph.md) | Bounded LangGraph agent graph | Accepted (Sprint 1) |
| **0011-B** | [0011-browser-execution.md](0011-browser-execution.md) | Bounded fixture browser execution | Accepted (Sprint 3); amended by 0015 |
| **0011-C** | [0011-plan-execute.md](0011-plan-execute.md) | Optional plan-and-execute | Accepted (Sprint 3.2) |
| **0011-D** | [0011-isolated-visual-desktop.md](0011-isolated-visual-desktop.md) | Isolated visual desktop | Accepted (Sprint 5) |
| 0012 | [0012-workspace-and-verification.md](0012-workspace-and-verification.md) | Workspace isolation, independent verification | Accepted |
| 0013 | [0013-research-gateway.md](0013-research-gateway.md) | Controlled Research Gateway | Accepted |
| 0014 | [0014-restricted-experimental-sdk.md](0014-restricted-experimental-sdk.md) | Restricted experimental Python SDK | Accepted; amended by 0016 |
| 0015 | [0015-interactive-live-agent.md](0015-interactive-live-agent.md) | Interactive live agent: attachment, autonomy, live session, host desktop | Accepted (Sprint 9); not hardware-validated; amended by 0016 |
| 0016 | [0016-live-session-exposure-and-loopback-bridge.md](0016-live-session-exposure-and-loopback-bridge.md) | Live sessions in the SDK and CLI, loopback control bridge | Accepted (Sprint 10); not hardware-validated |
| 0017 | [0017-execution-backends-behind-the-host-contract.md](0017-execution-backends-behind-the-host-contract.md) | Execution backends stay behind the host driver contract | Accepted as direction (Sprint 10.1). Sprint 11.1 added a driver for the isolated display and a proposal for Wayland |
| 0018 | [0018-halo-as-local-inference-authority.md](0018-halo-as-local-inference-authority.md) | HALO is the preferred local inference provider | Accepted in code (Sprint 11.1); tested live in Sprint 12.1; regular use is the owner's decision |

Older text that says only "ADR 0011" means: 0011-A in the Sprint 1 report, 0011-D in Sprint 9 desktop code and documents.
