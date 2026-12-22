---
title: Virtual Insanity
emoji: 🌀
colorFrom: purple
colorTo: green
sdk: gradio
sdk_version: "4.44.1"
app_file: app.py
pinned: false
license: other
---

# Virtual Insanity (Space)

This Space is a **public code snapshot**, not a hosted inference service.

| Surface | Reality |
| --- | --- |
| Public code verification | This Space / git snapshot |
| Local inference | Operator machine + Ollama; `qwen3.6:35b` for GAIA |
| Hosted inference | Not available; this Space cannot reach localhost Ollama |

Do not tunnel the X3 or open a public inference gateway.

Live evaluation is local. The qualified default is `qwen3-coder:30b` (`evals/profiles/qualified-react.json`). The certifying GAIA run used `qwen3.6:35b` (`evals/profiles/candidate-qwen36.json`) with a loopback-only SearXNG search provider. Both use protocol `ollama_tools` and strategy `react`.

## Hugging Face Agents Course

The official Unit 4 GAIA evaluation scored **30% (6/20)** on 22 December 2026, the course's certification threshold. Details are in `docs/sprints/sprint-08b-implementation-report.md`.

<p align="center">
  <img src="docs/assets/hf-agents-course-certificate.webp" alt="Hugging Face Agents Course certificate of excellence, 22 December 2026" width="640" />
</p>

Official GAIA submission is an operator action, not an automatic Space side effect.

License remains pending owner approval; do not treat this project as Apache-licensed until that approval exists.
