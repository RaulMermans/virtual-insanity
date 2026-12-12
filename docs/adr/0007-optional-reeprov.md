# ADR 0007 — Optional Reeprov integration

- **Status:** Accepted (documentation only)
- **Context:** Reeprov may later provide replay and eval, but Virtual Insanity must run alone.
- **Decision:** Document a one-way optional adapter to a private instance. Do not import Reeprov or guess its API.
- **Alternatives:** Hard dependency; duplicate a full observability product here.
- **Consequences:** Integration work is a future sprint with contract inspection.
- **Tradeoffs:** Delayed rich replay versus independence.
- **Reconsider if:** Reeprov becomes the only viable eval store — still keep it optional at runtime.
