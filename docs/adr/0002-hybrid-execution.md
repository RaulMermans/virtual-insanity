# ADR 0002 — Hybrid execution architecture

- **Status:** Accepted as target; programmatic adapter expanded in Sprint 2; browser/visual unimplemented
- **Context:** Tasks differ in whether APIs, DOM, or pixels are the right interface.
- **Decision:** Three stable modality IDs (`programmatic`, `browser`, `visual`) behind one mission contract and one policy gate.
- **Alternatives:** Single-modality product; implicit tool soup without IDs.
- **Consequences:** Identifiers exist before adapters. Exposing a mode as implemented requires a working adapter and tests.
- **Tradeoffs:** Earlier schema stability versus unused fields today.
- **Reconsider if:** Evidence shows two modalities always collapse into one, or a fourth modality is required.
