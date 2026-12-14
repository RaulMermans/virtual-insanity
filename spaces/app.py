"""Public Gradio shell. Hosted inference is not enabled."""

from __future__ import annotations

import json

import gradio as gr

PROFILE = {
    "model": "qwen3-coder:30b",
    "protocol": "ollama_tools",
    "execution_strategy": "react",
    "conversation_continuity": True,
    "progress_recovery": True,
    "working_state": True,
    "hosted_ollama": False,
}


def describe(_: str | None = None) -> str:
    return (
        "Virtual Insanity is a local-first LangGraph agent. "
        "This hosted Space does not execute missions against your laptop's Ollama. "
        "Clone the GitHub repository, run `uv sync --locked --group dev`, and use "
        "`vi-agent run --provider ollama --enable-research` locally.\n\n"
        f"Qualified profile:\n{json.dumps(PROFILE, indent=2)}"
    )


demo = gr.Interface(
    fn=describe,
    inputs=gr.Textbox(label="Note (not executed)", value="local evaluation only"),
    outputs="text",
    title="Virtual Insanity",
    description="Public code and configuration. No remote execution gateway.",
)

if __name__ == "__main__":
    demo.launch()
