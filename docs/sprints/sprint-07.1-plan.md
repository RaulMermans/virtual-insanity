# Sprint 7.1 Plan — External Consumer Integration Qualification (`0.6.0a1`)

## Objective

Qualify the `virtual-insanity==0.6.0a1` public Python SDK wheel (`restricted-preview` profile) when consumed by an external host application in a dedicated isolated Python 3.12+ subprocess, preserving strict repository independence.

## Validation Criteria

1. Wheel installs cleanly into a standalone isolated Python virtual environment.
2. Consumer interacts exclusively through the public `virtual_insanity` SDK surface (`VirtualInsanity`, `MissionRequest`, `AnswerAcceptance`, `artifacts`, `read_artifact`, `telemetry`, `capabilities`).
3. Profile remains pinned to `restricted-preview` with experimental visual execution disabled.
4. All 5 supported capability workflows pass live independent verification (local CSV, structured document, SHA-256 workspace artifact, controlled browser fixture, browser-to-programmatic hybrid).
5. Unsupported graphical workflows are rejected with 0 Docker workers started.
6. Unverifiable missions are surfaced truthfully as unverified rather than verified successes.
7. Virtual Insanity remains independently operable with zero consumer code or data inside this repository.
