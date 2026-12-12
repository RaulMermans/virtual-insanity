# Vision

## North Star

An agent can complete a digital task by choosing the cheapest reliable modality, verifying the result, and switching modality when the current one is blocked — without leaking private runtime data.

## Target users

- The maintainer, completing the Hugging Face AI Agents Course and publishing a credible public artifact.
- Developers who need a local execution engine they can call from another agent.
- A future private IRIS Personal AI OS, consuming Virtual Insanity as an independent capability.

## Core problem

Computer-use systems usually pick one channel (tools, browser, or pixels) and then over-trust the model. Virtual Insanity treats modality as a routing problem bounded by policy, budgets, and verification.

## Differentiation

Not a chatbot with tools bolted on. A hybrid execution engine: programmatic, browser, and visual paths behind one mission contract, with deterministic authorization.

## Local-first

The software may be public. Runs, screenshots, traces, and credentials stay on the operator's machine unless they explicitly export them. No automatic Reeprov or LangSmith export.

## External agents

Other agents should eventually call Virtual Insanity as an execution backend (CLI, library, later SDK). They do not get implicit filesystem, browser, or desktop rights.

## Hugging Face course

Use the public project as the engineering vehicle for the course and the GAIA assignment. Course completion is a milestone on the roadmap, not a claim of general computer-use competence.

## IRIS

IRIS may later consume this engine privately. This repository must not import IRIS, share its data, or assume it exists at runtime.

## Non-goals

AAO. Autonomous skill learning. Hidden telemetry. Multi-agent swarms. Production SaaS. Becoming a browser vendor or OS.
