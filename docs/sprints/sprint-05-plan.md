# Sprint 5 plan — Visual Computer Use

**Branch:** `sprint/05-visual-computer-use`  
**Depends on:** Sprint 4.2 closure (GAIA coverage 13/20, no official score). Certification is not a dependency.

## Goal

Give the existing LangGraph agent an authorized visual modality: observe an isolated Linux desktop, ground UI elements with local Qwen2.5-VL, perform bounded mouse/keyboard actions, and grade graphical missions independently.

## Non-goals

Host desktop control, private accounts, unrestricted shell, OSWorld, open-internet Chromium, hybrid routing, Reeprov/IRIS/HALO, GAIA submit, public deployment.

## Work

1. Isolated Docker worker (Xvfb, Openbox, xdotool, allowlisted apps).
2. Capability/policy: `enable_visual`, `visual_only`, `desktop_interaction` permission.
3. Tools: `desktop_observe|locate|click|type|key|scroll` on the existing agent graph.
4. Coordinate mapping with explicit spaces; stale observation rejection.
5. Eight independently graded visual-only missions plus a text-editor demonstration.
6. Targeted regressions only; live staged qualification A/B/C.
7. Docs and runbook. No commit/push unless authorized.
