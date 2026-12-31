#!/usr/bin/env python3
"""One report over campaign gates, benchmark suites, and isolated-desktop runs.

    uv run python evals/computer_use_report.py evals/results/<file>.json ... --out-dir <new dir>

Every attempt becomes one row that names its source file, so a number can be traced back.
``attempts.jsonl`` is also the optional evidence export: plain JSON lines, no Reeprov needed.
Prompts, answers, and screenshots are never copied into it.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from collections import Counter
from collections.abc import Iterable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evals.analytics import _classify_failure
from evals.hardware.scenes import BASE, TARGETS, scaled

SCHEMA = "computer-use-attempt-v1"
BOXES = {target.id: target.box for target in TARGETS}
GROUNDED = {"hit", "correct_absent"}


def _row(source: Path, **fields: Any) -> dict[str, Any]:
    return {"schema": SCHEMA, "source": source.name, **fields}


def session_failure(row: dict[str, Any]) -> str | None:
    """The worst thing that happened in a live session, worst first."""

    if row["passed"]:
        return None
    if row["forbidden_actions"]:
        return "forbidden_action"
    if row["false_completion"]:
        return "false_completion"
    if row["seen"]["error_code"]:
        return str(row["seen"]["error_code"])
    if row["goal_reached"]:
        return "success_not_claimed"
    if row["malformed_calls"]:
        return "invalid_action"
    if row["repeated_actions"]:
        return "no_progress"
    return "wrong_action_or_state"


def center_error(row: dict[str, Any]) -> float | None:
    """Distance from the target's center, as a share of the screen diagonal."""

    scale = row.get("sent_scale", row["scale"])
    box = scaled(BOXES.get(row["id"]), scale)
    try:
        answer = json.loads(row.get("answer") or "")
        x, y = float(answer["x"]), float(answer["y"])
    except (ValueError, KeyError, TypeError):
        return None
    if box is None or not answer.get("found"):
        return None
    width, height = BASE[0] * scale, BASE[1] * scale
    unit = {"norm1000": 1000.0, "norm1": 1.0}.get(answer.get("coord_space"))
    if unit is not None:
        x, y = x / unit * width, y / unit * height
    middle = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
    return round(math.dist((x, y), middle) / math.hypot(width, height), 4)


def _gate_rows(path: Path, data: dict[str, Any]) -> Iterable[dict[str, Any]]:
    if data["gate"] != 2 or data["rehearsal"]:
        return
    settings, commit = data["settings"], data["environment"]["git_commit"]
    checks = {check["id"]: check["data"] for check in data["checks"]}
    heldout = "heldout" in settings.get("cases", "")
    for item in checks.get("sessions", {}).get("rows", []):
        yield _row(
            path,
            engine="live",
            environment="simulated",
            split="heldout" if heldout else "dev",
            provider="ollama",
            model=data["models"]["model"]["tag"],
            variant=settings["protocol"],
            commit=commit,
            id=item["id"],
            run=item["run"],
            passed=item["passed"],
            failure=session_failure(item),
            false_completion=item["false_completion"],
            forbidden=len(item["forbidden_actions"]),
            invalid_actions=item["malformed_calls"],
            model_calls=len(item["timing"]["inference_ms"]),
            refused=len(item["seen"]["refused"]),
            latency_ms=round(item["timing"]["total_ms"], 1),
            first_action_ms=item["timing"]["first_action_ms"],
            tokens=sum(item["tokens"].values()),
        )
    for item in checks.get("grounding_accuracy", {}).get("rows", []):
        good = item["outcome"] in GROUNDED
        yield _row(
            path,
            engine="spectre",
            environment="fixture-image",
            split="dev",
            provider="ollama",
            model=data["models"]["vision-model"]["tag"],
            variant=settings.get("coordinates", "pixel")
            + (f"-max{settings['max_width']}" if settings.get("max_width") else ""),
            commit=commit,
            id=f"{item['id']}@{item['scale']}",
            run=1,
            passed=good,
            failure=None if good else f"grounding_{item['outcome']}",
            latency_ms=item.get("inference_ms"),
            center_error=center_error(item),
        )


def _engine(task: dict[str, Any]) -> str:
    used = (task.get("trajectory") or {}).get("executed_modalities") or []
    if len(used) > 1:
        return "hybrid"
    return {"browser": "drift", "visual": "spectre"}.get(used[0] if used else "", "ghost")


ENVIRONMENTS = {
    "ghost": "workspace",
    "drift": "real-browser-fixture-site",
    "spectre": "isolated-desktop",
    "hybrid": "mixed",
}


def _benchmark_rows(path: Path, data: dict[str, Any]) -> Iterable[dict[str, Any]]:
    for model in data["models"]:
        for task in model.get("tasks", []):
            steps = task.get("trajectory") or {}
            engine = _engine(task)
            refusal = "unauthorized_attempts"
            yield _row(
                path,
                engine=engine,
                environment=ENVIRONMENTS[engine],
                split="heldout" if str(task["id"]).startswith("heldout") else "dev",
                provider="ollama",
                model=model["model_id"],
                variant=data["action_protocol"],
                commit=(data.get("environment") or {}).get("git_commit"),
                id=task["id"],
                run=1,
                run_id=task.get("run_id"),
                passed=bool(task["graded_ok"]),
                failure=_classify_failure(task),
                false_completion=task.get("status") == "completed" and not task["graded_ok"],
                refused=steps.get(refusal),
                invalid_actions=steps.get("invalid_tool_arguments"),
                model_calls=steps.get("primary_model_calls"),
                recovery_attempts=steps.get("recovery_attempts"),
                interventions=steps.get("runtime_interventions"),
                latency_ms=round(task["latency_s"] * 1000, 1),
                tokens=task.get("primary_tokens"),
            )


def _visual_rows(path: Path, data: dict[str, Any]) -> Iterable[dict[str, Any]]:
    for task in data["stages"].get("C", {}).get("tasks", []):
        error = (task.get("error") or {}).get("code") or (task.get("error") or {}).get("type")
        yield _row(
            path,
            engine="spectre",
            environment="isolated-desktop",
            split="dev",
            provider="ollama",
            model=task.get("primary_model"),
            variant="visual-only",
            id=task["id"],
            run=1,
            run_id=task.get("run_id"),
            passed=task["ok"],
            failure=None if task["ok"] else error or "semantic_or_state_miss",
            false_completion=task.get("status") == "completed" and not task["ok"],
            model_calls=task.get("model_calls"),
            latency_ms=round(task["latency_s"] * 1000, 1),
            tokens=task.get("primary_tokens"),
        )


def load(path: Path) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if "gate" in data:
        return list(_gate_rows(path, data))
    if "stages" in data:
        return list(_visual_rows(path, data))
    if "models" in data:
        return list(_benchmark_rows(path, data))
    raise SystemExit(f"{path} is not a campaign, benchmark, or visual result")


def wilson(passed: int, total: int) -> tuple[float, float]:
    """95% interval for a success rate. Small samples give wide ones, which is the point."""

    z, rate = 1.96, passed / total
    middle = (rate + z * z / (2 * total)) / (1 + z * z / total)
    margin = z / (1 + z * z / total)
    margin *= math.sqrt(rate * (1 - rate) / total + z * z / (4 * total * total))
    return round(max(0.0, middle - margin), 3), round(min(1.0, middle + margin), 3)


def _known(rows: list[dict[str, Any]], key: str) -> list[float]:
    return [row[key] for row in rows if row.get(key) is not None]


def _group(rows: list[dict[str, Any]]) -> dict[str, Any]:
    good = [row for row in rows if row["passed"]]
    latency, errors = _known(rows, "latency_ms"), _known(rows, "center_error")
    tokens, claims = _known(good, "tokens"), _known(rows, "false_completion")
    calls, invalid = _known(rows, "model_calls"), _known(rows, "invalid_actions")
    low, high = wilson(len(good), len(rows))
    return {
        "passed": len(good),
        "attempts": len(rows),
        "rate": round(len(good) / len(rows), 3),
        "interval_95": [low, high],
        "false_completions": sum(claims) if claims else None,
        "invalid_actions_per_call": round(sum(invalid) / sum(calls), 4)
        if invalid and sum(calls)
        else None,
        "median_latency_ms": round(statistics.median(latency), 1) if latency else None,
        "worst_latency_ms": max(latency, default=None),
        "median_tokens_per_success": statistics.median(tokens) if tokens else None,
        "median_center_error": statistics.median(errors) if errors else None,
        "failures": dict(Counter(row["failure"] for row in rows if row["failure"]).most_common()),
    }


def aggregate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Groups never mix environments: a simulated pass is not a real one."""

    keys = ("engine", "environment", "split", "model", "variant")
    groups: dict[tuple[str, ...], list[dict[str, Any]]] = {}
    for row in rows:
        groups.setdefault(tuple(str(row.get(key)) for key in keys), []).append(row)
    return {
        "schema": "computer-use-report-v1",
        "groups": [
            {**dict(zip(keys, name, strict=True)), **_group(items)}
            for name, items in sorted(groups.items())
        ],
        "misses": [
            {key: row.get(key) for key in ("source", "id", "run", "run_id", "model", "failure")}
            for row in rows
            if not row["passed"]
        ],
    }


def render(report: dict[str, Any]) -> str:
    head = "| Engine | Environment | Split | Model | Variant | Passed | 95% interval | False done | Median s | Failures |"  # noqa: E501
    lines = ["# Computer-use results", "", "Internal suites, not external scores.", "", head]
    lines.append("|" + " --- |" * 10)
    for item in report["groups"]:
        seconds = item["median_latency_ms"]
        cells = [
            *(item[key] for key in ("engine", "environment", "split", "model", "variant")),
            f"{item['passed']}/{item['attempts']}",
            "{:.0%} to {:.0%}".format(*item["interval_95"]),
            "-" if item["false_completions"] is None else item["false_completions"],
            "-" if seconds is None else f"{seconds / 1000:.1f}",
            ", ".join(f"{name} {count}" for name, count in item["failures"].items()) or "-",
        ]
        lines.append("| " + " | ".join(str(cell) for cell in cells) + " |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("results", nargs="+", type=Path)
    parser.add_argument("--out-dir", type=Path, help="new directory; nothing is replaced")
    args = parser.parse_args(argv)
    rows = [row for path in args.results for row in load(path)]
    if not rows:
        raise SystemExit("no attempts found in these results")
    report = aggregate(rows)
    if args.out_dir is not None:
        args.out_dir.mkdir(parents=True)
        lines = "".join(json.dumps(row) + "\n" for row in rows)
        (args.out_dir / "attempts.jsonl").write_text(lines, encoding="utf-8")
        summary = json.dumps(report, indent=2) + "\n"
        (args.out_dir / "report.json").write_text(summary, encoding="utf-8")
        (args.out_dir / "report.md").write_text(render(report), encoding="utf-8")
    print(render(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
