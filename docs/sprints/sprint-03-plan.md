# Sprint 3 plan — Browser Execution

## Goal

Add bounded, DOM-based browser execution with Playwright/Chromium inside the existing LangGraph agent. Default missions stay programmatic-only. LangGraph remains the only orchestrator.

## Starting state

`main` at Sprint 2.2 closure (`2dd922e`), version 0.2.2, working tree clean. Qualified baseline: `qwen3-coder:30b`, digest `06c1097efce0431c…`, protocol `ollama_tools`, temperature 0. Known gap: native adapter treated free-form content as a successful finish; `unsupported-browser` finished instead of `unsupported`.

## Workstreams

1. Explicit finish disposition and trusted capability manifest; enforce requested capabilities before execution.
2. Isolated Playwright session, typed browser tools, workspace downloads.
3. Synthetic fixture site and independently graded live missions, including two hybrid financial portals.
4. Targeted boundary tests; programmatic financial regression; doctor/CLI/docs.

## Non-goals

Open internet, personal profiles, screenshots, GAIA/OSWorld, Reeprov, IRIS/HALO, public deployment, Sprint 4.
