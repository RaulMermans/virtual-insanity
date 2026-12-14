"""Official GAIA attachments. Scoring files first; Hub fallback never loads answers."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from virtual_insanity.core.errors import ConfigurationError, ToolError
from virtual_insanity.workspace import FORMAT_LIMITS

OFFICIAL_REPO = "gaia-benchmark/GAIA"
ALLOWED_PREFIX = "2023/validation/"
FORBIDDEN_NAMES = frozenset(
    {
        "metadata.jsonl",
        "metadata.json",
        "answers.json",
        "test.jsonl",
        "validation.jsonl",
    }
)


@dataclass(frozen=True)
class AttachmentBlob:
    data: bytes
    filename: str
    repo_path: str | None
    revision: str | None
    source: str
    sha256: str | None = None
    size_bytes: int = 0


def attachment_source() -> str:
    return (os.environ.get("VI_GAIA_ATTACHMENT_SOURCE") or "auto").strip().lower()


def _safe_name(filename: str) -> str:
    name = Path(filename).name
    lowered = name.lower()
    if not name or lowered in FORBIDDEN_NAMES or "metadata" in lowered:
        raise ToolError("attachment filename is not allowed", code="download_rejected")
    return name


def scoring_download(task_id: str, filename: str | None, timeout_seconds: float) -> bytes:
    from urllib.parse import quote

    from virtual_insanity.research.http import retrieve

    base = (
        os.environ.get("VI_GAIA_SCORING_URL") or "https://agents-course-unit4-scoring.hf.space"
    ).rstrip("/")

    suffix = Path(filename or "").suffix.lower()
    max_bytes = FORMAT_LIMITS.get(suffix, 2_000_000)
    safe = quote(task_id, safe="-_.")
    retrieved = retrieve(
        f"{base}/files/{safe}",
        timeout_seconds=timeout_seconds,
        max_bytes=max_bytes,
        require_complete=True,
        allow_redirects=True,
    )
    if not retrieved.body:
        raise ToolError("GAIA file was empty", code="tool_error")
    return retrieved.body


def _hub_tree(token: str) -> list[str]:
    from huggingface_hub import HfApi

    api = HfApi(token=token)
    paths: list[str] = []
    for item in api.list_repo_tree(OFFICIAL_REPO, repo_type="dataset", recursive=True):
        path = getattr(item, "path", None)
        if isinstance(path, str):
            paths.append(path)
    return paths


def resolve_hub_path(filename: str, tree: list[str]) -> str:
    name = _safe_name(filename)
    if name in FORBIDDEN_NAMES:
        raise ToolError("refusing to fetch answer or metadata tables", code="download_rejected")
    matches = [
        path for path in tree if path == f"{ALLOWED_PREFIX}{name}" or path.endswith(f"/{name}")
    ]
    allowed = [
        path
        for path in matches
        if path.startswith(ALLOWED_PREFIX)
        and not any(part in path.lower() for part in ("metadata", "answers.json"))
    ]
    if len(allowed) != 1:
        raise ToolError("attachment path is missing or ambiguous", code="download_rejected")
    return allowed[0]


def hub_download(filename: str) -> AttachmentBlob:
    import hashlib

    from huggingface_hub import HfApi, hf_hub_download

    name = _safe_name(filename)
    token = os.environ.get("HF_TOKEN") or os.environ.get("HUGGING_FACE_HUB_TOKEN")
    if not token:
        try:
            from huggingface_hub import get_token

            token = get_token()
        except Exception:
            token = None
    if not token:
        token_path = Path.home() / ".cache" / "huggingface" / "token"
        if token_path.is_file():
            token = token_path.read_text(encoding="utf-8").strip()
    if not token:
        raise ConfigurationError("huggingface hub token is unavailable for attachment fallback")
    tree = _hub_tree(token)
    repo_path = resolve_hub_path(name, tree)
    info = HfApi(token=token).dataset_info(OFFICIAL_REPO)
    revision = getattr(info, "sha", None)
    suffix = Path(name).suffix.lower()
    max_bytes = FORMAT_LIMITS.get(suffix, 2_000_000)
    try:
        local = hf_hub_download(
            repo_id=OFFICIAL_REPO,
            filename=repo_path,
            repo_type="dataset",
            revision=revision,
            token=token,
        )
    except Exception as exc:
        name = type(exc).__name__
        if "Gated" in name or "403" in str(exc):
            raise ConfigurationError(
                "GAIA dataset file download is gated; accept the official dataset terms "
                "on Hugging Face, then retry. Scoring remains the official grader."
            ) from None
        raise ToolError("hub attachment download failed", code="download_rejected") from None
    data = Path(local).read_bytes()
    if len(data) > max_bytes:
        raise ToolError("attachment exceeds size limit", code="workspace_limit")
    digest = hashlib.sha256(data).hexdigest()
    return AttachmentBlob(
        data=data,
        filename=name,
        repo_path=repo_path,
        revision=str(revision) if revision else None,
        source="hf-hub",
        sha256=digest,
        size_bytes=len(data),
    )


def fetch_attachment(
    task_id: str, filename: str | None, *, timeout_seconds: float
) -> AttachmentBlob:
    import hashlib

    name = _safe_name(filename or f"{task_id}.bin")
    source = attachment_source()
    if source not in {"scoring", "hf-hub", "auto"}:
        raise ConfigurationError("VI_GAIA_ATTACHMENT_SOURCE must be scoring, hf-hub, or auto")
    scoring_error: Exception | None = None
    if source in {"scoring", "auto"}:
        try:
            data = scoring_download(task_id, name, timeout_seconds)
            return AttachmentBlob(
                data=data,
                filename=name,
                repo_path=None,
                revision=None,
                source="scoring",
                sha256=hashlib.sha256(data).hexdigest(),
                size_bytes=len(data),
            )
        except Exception as exc:
            scoring_error = exc
            if source == "scoring":
                raise
    if source in {"hf-hub", "auto"}:
        return hub_download(name)
    raise ToolError(f"attachment retrieval failed: {scoring_error}", code="tool_error")
