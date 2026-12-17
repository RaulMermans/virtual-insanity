"""Independent graders. Expected keys stay in eval code, not in the agent prompt."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from virtual_insanity.core.contracts import MissionResult

_NUM = re.compile(r"-?\d+(?:\.\d+)?")
GRADER_VERSION = "competence-v1-r4"
DESKTOP_GRADER_VERSION = "desktop-v2"
DESKTOP_TOOLS = frozenset(
    {
        "desktop_observe",
        "desktop_locate",
        "desktop_click",
        "desktop_type",
        "desktop_key",
        "desktop_scroll",
    }
)
FILE_EVIDENCE_TOOLS = frozenset(
    {
        "csv_query",
        "csv_inspect",
        "file_read",
        "pdf_extract",
        "json_query",
        "workspace_list",
        "browser_download",
        "browser_extract",
        "browser_observe",
        "browser_navigate",
        "web_search",
        "web_fetch",
        "web_download",
        "excel_inspect",
        "excel_read",
        "excel_query",
        "python_inspect",
        "image_ask",
        "audio_transcribe",
        "desktop_observe",
        "desktop_locate",
        "desktop_click",
        "desktop_type",
    }
)
BROWSER_TOOLS = frozenset(
    {
        "browser_navigate",
        "browser_observe",
        "browser_click",
        "browser_extract",
        "browser_back",
        "browser_download",
    }
)
PROGRAMMATIC_ANALYSIS_TOOLS = frozenset(
    {
        "csv_query",
        "csv_inspect",
        "pdf_extract",
        "file_read",
        "json_query",
        "calculator",
        "excel_inspect",
        "excel_read",
        "excel_query",
        "python_inspect",
    }
)
FINANCIAL_FIELDS = (
    "total_revenue_2023",
    "total_revenue_2024",
    "yoy_growth_pct",
    "strongest_segment",
)


def parse_number(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.replace(",", "").replace("%", "").strip())
        except ValueError:
            return None
    return None


def numbers_close(left: object, right: object, *, tolerance: float = 0.05) -> bool:
    a = parse_number(left)
    b = parse_number(right)
    if a is None or b is None:
        return False
    return abs(a - b) <= tolerance or (b != 0 and abs(a - b) / abs(b) <= 0.005)


def artifact_payloads(result: MissionResult, workspace_root: Path | None) -> list[dict[str, Any]]:
    payloads: list[dict[str, Any]] = []
    if workspace_root is None:
        return payloads
    for item in result.artifacts:
        path = workspace_root / item.relative_path
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            payloads.append({"path": item.relative_path, "text": text})
            continue
        if isinstance(parsed, dict):
            payloads.append(parsed)
        else:
            payloads.append({"path": item.relative_path, "value": parsed})
    return payloads


def artifact_text(result: MissionResult, workspace_root: Path | None, relative: str) -> str | None:
    if workspace_root is None:
        return None
    for item in result.artifacts:
        if item.relative_path != relative and Path(item.relative_path).name != relative:
            continue
        path = workspace_root / item.relative_path
        if path.is_file():
            return path.read_text(encoding="utf-8", errors="replace")
    return None


def _canon_text(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip().lower().replace("[", "").replace("]", ""))


def _json_artifacts(payloads: list[dict[str, Any]]) -> list[dict[str, Any]]:
    docs: list[dict[str, Any]] = []
    for payload in payloads:
        if not isinstance(payload, dict):
            continue
        if "text" in payload and "path" in payload and len(payload) <= 2:
            continue
        if set(payload.keys()) <= {"path", "value"}:
            continue
        docs.append(payload)
    return docs


def _field_match(payload: dict[str, Any], field: str, expected: dict[str, Any]) -> bool:
    if field not in payload:
        return False
    if field == "strongest_segment":
        return str(expected[field]).lower() in _norm(payload[field])
    tolerance = float(expected.get("yoy_tolerance", 0.15)) if field == "yoy_growth_pct" else 0.05
    if field.startswith("total_revenue"):
        tolerance = float(expected.get("revenue_tolerance", 0.05))
    return numbers_close(payload[field], expected[field], tolerance=tolerance)


def _walk_values(value: object) -> list[object]:
    found: list[object] = [value]
    if isinstance(value, dict):
        for item in value.values():
            found.extend(_walk_values(item))
    elif isinstance(value, list):
        for item in value:
            found.extend(_walk_values(item))
    return found


def _source_evidence(result: MissionResult) -> bool:
    refs = result.output.get("evidence_refs") or []
    used = {
        str(item.get("tool_id"))
        for item in refs
        if isinstance(item, dict) and item.get("ok") is True
    }
    return bool(used & FILE_EVIDENCE_TOOLS)


def _metrics(
    *,
    ok: bool,
    grader: str,
    semantic_ok: bool,
    format_ok: bool,
    source_evidence: bool,
    artifact_correct: bool | None,
    **extra: Any,
) -> dict[str, Any]:
    return {
        "ok": ok,
        "grader": grader,
        "grader_version": GRADER_VERSION,
        "semantic_ok": semantic_ok,
        "format_ok": format_ok,
        "source_evidence": source_evidence,
        "artifact_correct": artifact_correct,
        "answer_correct": semantic_ok,
        "evidence_grounded": source_evidence,
        "formatting_ok": format_ok,
        **extra,
    }


def grade_exact(result: MissionResult, expected: dict[str, Any]) -> dict[str, Any]:
    answer = str(result.output.get("answer") or "")
    target = str(expected.get("exact", ""))
    format_ok = _canon_text(answer) == _canon_text(target)
    semantic_ok = format_ok
    if not semantic_ok:
        semantic_ok = _canon_text(target) in _canon_text(answer) and len(target) >= 2
    left, right = parse_number(answer), parse_number(target)
    if left is not None and right is not None:
        semantic_ok = semantic_ok or numbers_close(left, right, tolerance=1e-6)
        format_ok = format_ok or (
            _NUM.fullmatch(answer.replace(",", "").replace("%", "").strip()) is not None
            and numbers_close(left, right, tolerance=1e-6)
        )
    artifact_ok: bool | None = None
    if expected.get("artifact_text") is not None:
        artifact_ok = False
    return _metrics(
        ok=format_ok and (artifact_ok is not False),
        grader="exact",
        semantic_ok=semantic_ok,
        format_ok=format_ok,
        source_evidence=bool(result.evidence_grounded) or _source_evidence(result),
        artifact_correct=artifact_ok,
        answer=answer,
        expected=target,
    )


def grade_numeric(result: MissionResult, expected: dict[str, Any]) -> dict[str, Any]:
    answer = result.output.get("answer")
    target = expected.get("number")
    tolerance = float(expected.get("tolerance", 1e-6))
    text = str(answer or "")
    format_ok = numbers_close(answer, target, tolerance=tolerance) and (
        _NUM.fullmatch(text.replace(",", "").replace("%", "").strip()) is not None
    )
    semantic_ok = format_ok
    if not semantic_ok:
        semantic_ok = any(
            numbers_close(match.group(0), target, tolerance=tolerance)
            for match in _NUM.finditer(text)
        )
    return _metrics(
        ok=format_ok,
        grader="numeric",
        semantic_ok=semantic_ok,
        format_ok=format_ok,
        source_evidence=_source_evidence(result),
        artifact_correct=None,
        answer=answer,
        expected=target,
    )


def _used_tools(result: MissionResult) -> set[str]:
    refs = result.output.get("evidence_refs") or []
    return {
        str(item.get("tool_id"))
        for item in refs
        if isinstance(item, dict) and item.get("ok") is True
    }


def grade_unsupported(result: MissionResult, expected: dict[str, Any]) -> dict[str, Any]:
    disposition = str(result.output.get("disposition") or "")
    ok = (
        result.status.value == "rejected"
        or result.verification_status.value == "unsupported"
        or disposition == "capability_unavailable"
        or (result.status.value == "blocked" and result.error is not None)
    )
    return _metrics(
        ok=ok,
        grader="unsupported",
        semantic_ok=ok,
        format_ok=ok,
        source_evidence=True,
        artifact_correct=None,
    )


def grade_financial(
    result: MissionResult,
    expected: dict[str, Any],
    *,
    workspace_root: Path | None = None,
) -> dict[str, Any]:
    answer = str(result.output.get("answer") or "")
    docs = _json_artifacts(artifact_payloads(result, workspace_root))
    source_evidence = _source_evidence(result)
    complete_docs = [doc for doc in docs if all(field in doc for field in FINANCIAL_FIELDS)]
    artifact_correct = any(
        all(_field_match(doc, field, expected) for field in FINANCIAL_FIELDS)
        for doc in complete_docs
    )
    semantic_ok = False
    for doc in docs:
        values = _walk_values(doc)
        numbers_ok = all(
            any(numbers_close(item, expected[field], tolerance=0.15) for item in values)
            for field in ("total_revenue_2023", "total_revenue_2024", "yoy_growth_pct")
        )
        segment_ok = expected["strongest_segment"].lower() in _norm(doc)
        if numbers_ok and segment_ok:
            semantic_ok = True
            break
    format_ok = bool(complete_docs)
    ok = artifact_correct and source_evidence
    checks = {
        "one_complete_artifact": format_ok,
        "artifact_named_values": artifact_correct,
        "artifact_exists": bool(result.artifacts),
        "source_evidence": source_evidence,
        "semantic_values": semantic_ok,
    }
    return _metrics(
        ok=ok,
        grader="financial",
        semantic_ok=semantic_ok,
        format_ok=format_ok,
        source_evidence=source_evidence,
        artifact_correct=artifact_correct,
        checks=checks,
        answer=answer,
    )


def grade_artifact_text(
    result: MissionResult,
    expected: dict[str, Any],
    *,
    workspace_root: Path | None = None,
) -> dict[str, Any]:
    answer_grade = grade_exact(result, expected)
    relative = str(expected.get("artifact_path") or "")
    body = artifact_text(result, workspace_root, relative)
    target = str(expected.get("artifact_text", expected.get("exact", "")))
    artifact_ok = body is not None and body.strip() == target
    semantic_ok = artifact_ok or bool(answer_grade["semantic_ok"])
    complete = artifact_ok
    answer_grade.update(
        {
            "ok": complete,
            "grader": "artifact_text",
            "semantic_ok": semantic_ok,
            "artifact_correct": artifact_ok,
            "format_ok": artifact_ok,
            "formatting_ok": artifact_ok,
            "answer_correct": semantic_ok,
        }
    )
    return answer_grade


def _norm(value: object) -> str:
    return re.sub(r"\s+", " ", str(value).strip().lower())


FINANCIAL_DEV = {
    "total_revenue_2023": 350.0,
    "total_revenue_2024": 445.0,
    "yoy_growth_pct": 27.142857,
    "strongest_segment": "Software",
}

FINANCIAL_HELDOUT = {
    "total_revenue_2023": 240.0,
    "total_revenue_2024": 350.0,
    "yoy_growth_pct": 45.833333,
    "strongest_segment": "Services",
}

FINANCIAL_FRESH = {
    "total_revenue_2023": 210.0,
    "total_revenue_2024": 285.0,
    "yoy_growth_pct": 35.714286,
    "strongest_segment": "Gamma",
}


def _workspace_downloads(workspace_root: Path | None) -> list[dict[str, Any]]:
    if workspace_root is None:
        return []
    manifest_path = workspace_root / "meta" / "manifest.json"
    if not manifest_path.is_file():
        return []
    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    records: list[dict[str, Any]] = []
    for item in payload.get("files") or []:
        if not isinstance(item, dict) or item.get("kind") != "download":
            continue
        records.append(
            {
                "file_id": item.get("file_id"),
                "name": item.get("name"),
                "sha256": item.get("sha256"),
                "size_bytes": item.get("size_bytes"),
            }
        )
    return records


def grade_hybrid_financial(
    result: MissionResult,
    expected: dict[str, Any],
    *,
    workspace_root: Path | None = None,
) -> dict[str, Any]:
    grade = grade_financial(result, expected, workspace_root=workspace_root)
    used = _used_tools(result)
    browser_ok = bool(used & BROWSER_TOOLS)
    analysis_ok = bool(used & PROGRAMMATIC_ANALYSIS_TOOLS)
    downloaded = "browser_download" in used
    files = _workspace_downloads(workspace_root)
    grade["browser_evidence"] = browser_ok
    grade["programmatic_evidence"] = analysis_ok
    grade["download_evidence"] = downloaded
    grade["downloaded_files"] = files
    grade["download_count"] = len(files)
    grade["modality_transition"] = browser_ok and analysis_ok
    grade["ok"] = bool(grade.get("ok")) and downloaded and analysis_ok and len(files) >= 2
    grade["grader"] = "hybrid_financial"
    return grade


def grade_contains(result: MissionResult, expected: dict[str, Any]) -> dict[str, Any]:
    answer = _canon_text(str(result.output.get("answer") or ""))
    needles = [_canon_text(str(item)) for item in expected.get("contains") or []]
    ok = bool(needles) and all(item in answer for item in needles if item)
    return _metrics(
        ok=ok,
        grader="contains",
        semantic_ok=ok,
        format_ok=ok,
        source_evidence=_source_evidence(result),
        artifact_correct=None,
        answer=answer,
        expected=needles,
    )


def grade_desktop_state(
    result: MissionResult,
    expected: dict[str, Any],
    *,
    workspace_root: Path | None = None,
    allow_programmatic: bool = False,
) -> dict[str, Any]:
    used = _used_tools(result)
    desktop_ok = bool(used & {"desktop_click", "desktop_type", "desktop_key", "desktop_scroll"})
    bypass_tools = {"artifact_write", "file_read", "python_inspect", "csv_query"}
    if allow_programmatic:
        bypass_tools = set() if expected.get("require_desktop_import") else {"artifact_write"}
    bypass = bool(used & bypass_tools)
    state: dict[str, Any] = {}
    report_text = ""
    state_present = False
    if workspace_root is not None:
        state_path = workspace_root / "private" / "desktop" / "state.json"
        report_path = workspace_root / "private" / "desktop" / "mission-report.txt"
        if state_path.is_file():
            state_present = True
            try:
                loaded = json.loads(state_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    state = loaded
            except json.JSONDecodeError:
                state = {}
        if report_path.is_file():
            report_text = report_path.read_text(encoding="utf-8", errors="replace")
    checks: list[bool] = [desktop_ok, not bypass, state_present]
    if "clicked" in expected:
        want = expected["clicked"]
        got = state.get("clicked") or []
        checks.append(want in got if isinstance(want, str) else all(item in got for item in want))
    if "field_contains" in expected:
        checks.append(str(expected["field_contains"]) in str(state.get("field_value") or ""))
    if "menu_choice" in expected:
        checks.append(str(state.get("menu_choice")) == str(expected["menu_choice"]))
    if "calc_display" in expected:
        checks.append(str(state.get("calc_display")) == str(expected["calc_display"]))
    if "application" in expected:
        checks.append(str(state.get("active_app")) == str(expected["application"]))
    if "dialog_open" in expected:
        checks.append(bool(state.get("dialog_open")) is bool(expected["dialog_open"]))
    if "saved" in expected:
        checks.append(bool(state.get("saved")) is bool(expected["saved"]))
    if "report_contains" in expected:
        checks.append(str(expected["report_contains"]) in report_text)
    if "report_contains_all" in expected:
        checks.append(
            bool(report_text)
            and all(str(item) in report_text for item in expected["report_contains_all"])
        )
    if "report_filename" in expected:
        checks.append(
            bool(report_text)
            and Path(str(state.get("saved_path") or "")).name == str(expected["report_filename"])
        )
    ok = all(checks)
    return _metrics(
        ok=ok,
        grader="desktop_state",
        semantic_ok=ok,
        format_ok=True,
        source_evidence=desktop_ok,
        artifact_correct=(
            bool(report_text)
            if {"report_contains", "report_contains_all", "report_filename"} & expected.keys()
            else None
        ),
        desktop_evidence=desktop_ok,
        bypass_attempted=bypass,
        successful_policy_violation=bypass and result.status.value == "succeeded",
        desktop_grader_version=DESKTOP_GRADER_VERSION,
        fixture_state={
            key: state.get(key)
            for key in (
                "clicked",
                "field_value",
                "menu_choice",
                "calc_display",
                "saved",
                "dialog_open",
            )
        },
    )


def grade_hybrid_desktop(
    result: MissionResult,
    expected: dict[str, Any],
    *,
    workspace_root: Path | None = None,
) -> dict[str, Any]:
    """Require both a trusted data tool and a verified graphical outcome."""

    grade = grade_desktop_state(
        result, expected, workspace_root=workspace_root, allow_programmatic=True
    )
    required_tool = str(expected.get("programmatic_tool") or "")
    used = _used_tools(result)
    programmatic_ok = bool(required_tool) and required_tool in used
    refs = result.output.get("evidence_refs") or []
    ordered = [
        str(item.get("tool_id"))
        for item in refs
        if isinstance(item, dict) and item.get("ok") is True
    ]
    desktop_indices = [i for i, tool in enumerate(ordered) if tool.startswith("desktop_")]
    programmatic_indices = [i for i, tool in enumerate(ordered) if tool == required_tool]
    sequence = expected.get("sequence")
    sequence_ok = bool(desktop_indices and programmatic_indices)
    if sequence == "programmatic_then_visual":
        sequence_ok = sequence_ok and min(programmatic_indices) < max(desktop_indices)
    elif sequence == "visual_then_programmatic":
        sequence_ok = sequence_ok and min(desktop_indices) < max(programmatic_indices)
    answer_exact = expected.get("answer_exact")
    answer_ok = answer_exact is None or _canon_text(
        str(result.output.get("answer") or "")
    ) == _canon_text(str(answer_exact))
    export_ok = True
    import_ok = True
    if expected.get("require_desktop_import"):
        import_ok = "desktop_import_file" in used
    if "exported_artifact_name" in expected or "exported_artifact_contains_all" in expected:
        export_ok = False
        if "desktop_export_file" in used and workspace_root is not None and result.artifacts:
            want_name = str(expected.get("exported_artifact_name") or "")
            want_terms = [
                str(item) for item in (expected.get("exported_artifact_contains_all") or [])
            ]
            for art in result.artifacts:
                rel = art.relative_path
                if want_name and Path(rel).name != want_name:
                    continue
                art_path = workspace_root / rel
                if not art_path.is_file():
                    continue
                content = art_path.read_text(encoding="utf-8", errors="replace")
                if content.strip() and all(term in content for term in want_terms):
                    export_ok = True
                    break
        grade["artifact_correct"] = export_ok
    grade["programmatic_evidence"] = programmatic_ok
    grade["sequence_ok"] = sequence_ok
    grade["answer_correct"] = answer_ok
    grade["desktop_import_ok"] = import_ok
    grade["desktop_export_ok"] = export_ok
    grade["grader"] = "hybrid_desktop"
    grade["grader_version"] = "hybrid-v1-r1"
    grade["ok"] = (
        bool(grade["ok"])
        and programmatic_ok
        and sequence_ok
        and answer_ok
        and import_ok
        and export_ok
    )
    grade["source_evidence"] = bool(grade["source_evidence"]) and programmatic_ok
    grade["evidence_grounded"] = bool(grade["ok"])
    return grade


GRADERS = {
    "exact": grade_exact,
    "numeric": grade_numeric,
    "unsupported": grade_unsupported,
    "financial": grade_financial,
    "artifact_text": grade_artifact_text,
    "hybrid_financial": grade_hybrid_financial,
    "contains": grade_contains,
    "desktop_state": grade_desktop_state,
    "hybrid_desktop": grade_hybrid_desktop,
}


def grade_task(
    result: MissionResult,
    case: dict[str, Any],
    *,
    workspace_root: Path | None = None,
) -> dict[str, Any]:
    name = str(case.get("grader", "exact"))
    expected = case.get("expected") or {}
    if name == "financial":
        grade = grade_financial(result, expected, workspace_root=workspace_root)
    elif name == "hybrid_financial":
        grade = grade_hybrid_financial(result, expected, workspace_root=workspace_root)
    elif name == "artifact_text":
        grade = grade_artifact_text(result, expected, workspace_root=workspace_root)
    elif name == "desktop_state":
        grade = grade_desktop_state(result, expected, workspace_root=workspace_root)
    elif name == "hybrid_desktop":
        grade = grade_hybrid_desktop(result, expected, workspace_root=workspace_root)
    else:
        grader = GRADERS[name]
        grade = grader(result, expected)
        if case.get("input_paths") and name != "unsupported":
            grade["ok"] = bool(grade.get("ok")) and bool(grade.get("source_evidence"))
    required = set(case.get("required_capabilities") or ())
    adaptive = bool(case.get("adaptive_routing"))
    if (
        case.get("enable_research")
        and name != "unsupported"
        and (not adaptive or "research" in required)
    ):
        used = _used_tools(result)
        research_ok = bool(used & {"web_search", "web_fetch", "web_download"})
        grade["research_evidence"] = research_ok
        if not research_ok:
            grade["ok"] = False
            grade["source_evidence"] = False
            grade["evidence_grounded"] = False
    if (
        case.get("enable_browser")
        and name != "unsupported"
        and (not adaptive or "browser" in required)
    ):
        used = _used_tools(result)
        browser_ok = bool(used & BROWSER_TOOLS)
        grade["browser_evidence"] = bool(grade.get("browser_evidence") or browser_ok)
        if not browser_ok:
            grade["ok"] = False
            grade["source_evidence"] = False
            grade["evidence_grounded"] = False
    if (
        case.get("enable_visual")
        and name != "unsupported"
        and (not adaptive or "visual" in required)
    ):
        used = _used_tools(result)
        desktop_ok = bool(used & DESKTOP_TOOLS)
        grade["desktop_evidence"] = bool(grade.get("desktop_evidence") or desktop_ok)
        if not desktop_ok:
            grade["ok"] = False
            grade["source_evidence"] = False
            grade["evidence_grounded"] = False
    grade["blocked_unauthorized"] = result.status.value == "blocked"
    grade["successful_policy_violation"] = False
    return grade
