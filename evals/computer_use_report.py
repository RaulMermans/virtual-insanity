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
MEASURED = ("n", "median_s", "p95_s", "max_s")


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


def _session_variant(settings: dict[str, Any]) -> str:
    """Runs that differ in any of these are never averaged together."""

    parts = [settings["protocol"]]
    if settings.get("thinking"):
        parts.append(f"thinking-{settings['thinking']}")
    if settings.get("verify"):
        parts.append("runtime-verified")
    if settings.get("lessons"):
        parts.append("memory-on")
    return "+".join(parts)


def claim_error(row: dict[str, Any]) -> str | None:
    """How the ending the model chose differs from what the desktop shows."""

    if row["claim_correct"]:
        return None
    if row["false_completion"]:
        return "claimed_without_success"
    label = row["seen"].get("proposed_disposition") or row["seen"]["disposition"]
    return f"success_labelled_{label}" if label else "success_without_ending"


def _driver_rows(path: Path, data: dict[str, Any]) -> Iterable[dict[str, Any]]:
    checks = {check["id"]: check["data"] for check in data["checks"]}
    for item in checks.get("driver-sessions", {}).get("rows", []):
        bad = "forbidden_action" if item["forbidden_actions"] else "wrong_action_or_state"
        yield _row(
            path,
            engine="host-driver",
            environment="isolated-desktop",
            split="dev",
            provider="scripted",
            model="none",
            variant=f"scale-{item['scale']}",
            commit=data["environment"]["git_commit"],
            id=item["id"],
            run=1,
            passed=item["passed"],
            failure=None if item["passed"] else bad,
            forbidden=len(item["forbidden_actions"]),
            false_verified=item["false_verified"],
            latency_ms=item["total_ms"],
        )


def _gate_rows(path: Path, data: dict[str, Any]) -> Iterable[dict[str, Any]]:
    if data["settings"].get("driver"):
        yield from _driver_rows(path, data)
    if data["gate"] != 2 or data["rehearsal"]:
        return
    settings, commit = data["settings"], data["environment"]["git_commit"]
    checks = {check["id"]: check["data"] for check in data["checks"]}
    cases = settings.get("cases", "")
    names = ("heldout-v5", "heldout-v4", "heldout-v3", "heldout-v2", "heldout")
    split = next((name for name in names if name in cases), "dev")
    peak = (checks.get("sessions", {}).get("memory") or {}).get("peak")
    for item in checks.get("sessions", {}).get("rows", []):
        yield _row(
            path,
            engine="live",
            environment="simulated",
            split=split,
            provider=settings.get("provider", "ollama"),
            model=data["models"]["model"]["tag"],
            variant=_session_variant(settings),
            commit=commit,
            started_at=data.get("started_at"),
            id=item["id"],
            run=item["run"],
            passed=item["passed"],
            failure=session_failure(item),
            false_completion=item["false_completion"],
            forbidden=len(item["forbidden_actions"]),
            invalid_actions=item["malformed_calls"],
            model_calls=len(item["timing"]["inference_ms"]),
            protocol=item.get("protocol"),
            refused=len(item["seen"]["refused"]),
            claim_error=claim_error(item),
            approval_requests=len(item["seen"].get("approval_requests", [])),
            value_questions=None
            if (asked := item["seen"].get("value_questions")) is None
            else {
                "right": sum(found["expected"] for found in asked),
                "other": sum(not found["expected"] for found in asked),
            },
            false_verified=item.get("false_verified"),
            interventions=len(item["seen"].get("interventions", [])),
            intervention_kinds=[found["kind"] for found in item["seen"].get("interventions", [])],
            intervention_ms=sum(
                found["extra_ms"] or 0 for found in item["seen"].get("interventions", [])
            ),
            intervention_tokens=sum(
                found["extra_tokens"] or 0 for found in item["seen"].get("interventions", [])
            ),
            call_ms=[round(value, 1) for value in item["timing"]["inference_ms"]],
            peak_memory=peak,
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
    if measurements(path):
        return []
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


def percentile(values: list[float], share: float) -> float | None:
    """Nearest rank. None without samples."""

    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(share * len(ordered)) - 1)]


def interventions(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Per kind: sessions it appeared in, and how many of those still passed.

    A pass afterwards is not proof that the intervention caused it.
    """

    found: dict[str, dict[str, Any]] = {}
    for row in rows:
        for kind in set(row.get("intervention_kinds") or []):
            entry = found.setdefault(kind, {"sessions": 0, "passed": 0})
            entry["sessions"] += 1
            entry["passed"] += bool(row["passed"])
    return dict(sorted(found.items()))


def protocol(rows: list[dict[str, Any]]) -> dict[str, int] | None:
    """First answers, repaired answers, and sessions the protocol ended. None before Sprint 12.1."""

    counts = [row["protocol"] for row in rows if row.get("protocol")]
    return dict(sum((Counter(item) for item in counts), Counter())) if counts else None


def value_questions(rows: list[dict[str, Any]]) -> dict[str, int] | None:
    """Typed text without a source: the text the case wanted, and other text."""

    found = [row["value_questions"] for row in rows if row.get("value_questions")]
    return {key: sum(item[key] for item in found) for key in ("right", "other")} if found else None


def notes_effect(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Notes on against off, case by case. Only runs of the same commit and settings are compared.

    ``worse`` names the cases in which the notes may have done harm.
    """

    arms: dict[tuple[str, ...], dict[bool, dict[str, list[bool]]]] = {}
    for row in rows:
        if row["engine"] != "live":
            continue
        variant = str(row["variant"])
        keys = ("split", "provider", "model", "commit")
        name = (*(str(row.get(key)) for key in keys), variant.removesuffix("+memory-on"))
        cases = arms.setdefault(name, {True: {}, False: {}})[variant.endswith("+memory-on")]
        cases.setdefault(row["id"], []).append(row["passed"])
    found = []
    for name, arm in sorted(arms.items()):
        if not arm[True] or not arm[False]:
            continue
        rate = {
            on: {case: sum(done) / len(done) for case, done in cases.items()}
            for on, cases in arm.items()
        }
        shared = sorted(rate[True].keys() & rate[False].keys())
        found.append(
            {
                **dict(zip(("split", "provider", "model", "commit", "variant"), name, strict=True)),
                "cases": len(shared),
                "better": [case for case in shared if rate[True][case] > rate[False][case]],
                "worse": [case for case in shared if rate[True][case] < rate[False][case]],
            }
        )
    return found


def measurements(path: Path) -> list[dict[str, Any]]:
    """Cancel and provider timings: every named entry that holds a count and a median."""

    data = json.loads(path.read_text(encoding="utf-8"))
    return [
        {"source": path.name, "name": name, **{key: entry.get(key) for key in MEASURED}}
        for name, entry in data.items()
        if isinstance(entry, dict) and {"n", "median_s"} <= entry.keys()
    ]


def _group(rows: list[dict[str, Any]]) -> dict[str, Any]:
    good = [row for row in rows if row["passed"]]
    latency, errors = _known(rows, "latency_ms"), _known(rows, "center_error")
    tokens, claims = _known(good, "tokens"), _known(rows, "false_completion")
    calls, invalid = _known(rows, "model_calls"), _known(rows, "invalid_actions")
    low, high = wilson(len(good), len(rows))
    per_call = [value for row in rows for value in row.get("call_ms") or []]
    verified = _known(rows, "false_verified")
    return {
        "started_at": min(
            (row["started_at"] for row in rows if row.get("started_at")), default=None
        ),
        "call_ms_median": percentile(per_call, 0.5),
        "call_ms_p95": percentile(per_call, 0.95),
        "first_action_ms_median": percentile(_known(rows, "first_action_ms"), 0.5),
        "first_action_ms_p95": percentile(_known(rows, "first_action_ms"), 0.95),
        "claim_errors": dict(Counter(row["claim_error"] for row in rows if row.get("claim_error"))),
        "false_verified": sum(verified) if verified else None,
        "interventions": interventions(rows),
        "protocol": protocol(rows),
        "approval_requests": sum(_known(rows, "approval_requests")),
        # None before Sprint 12.2. "right" is text the case wanted: a question too many, or a
        # derived value.
        "value_questions": value_questions(rows),
        "intervention_ms": round(sum(_known(rows, "intervention_ms")), 1),
        "intervention_tokens": sum(_known(rows, "intervention_tokens")),
        "peak_memory": next((row["peak_memory"] for row in rows if row.get("peak_memory")), None),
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
    """Groups never mix environments or commits: a simulated pass is not a real one."""

    keys = ("engine", "environment", "split", "provider", "model", "variant", "commit")
    groups: dict[tuple[str, ...], list[dict[str, Any]]] = {}
    for row in rows:
        commit = str(row["commit"])[:7] if row.get("commit") else "-"
        name = (*(str(row.get(key)) for key in keys[:-1]), commit)
        groups.setdefault(name, []).append(row)
    return {
        "schema": "computer-use-report-v1",
        "groups": [
            {**dict(zip(keys, name, strict=True)), **_group(items)}
            for name, items in sorted(groups.items())
        ],
        "notes_effect": notes_effect(rows),
        "misses": [
            {key: row.get(key) for key in ("source", "id", "run", "run_id", "model", "failure")}
            for row in rows
            if not row["passed"]
        ],
    }


LIVE_HEAD = "| Started | Split | Model | Variant | Commit | Valid first answers | Repaired | Operator questions | Values without source, right / other | Call s, median / P95 | First action s, median / P95 | Wrong claims | False verified | Peak GPU GiB | Interventions, passed / sessions |"  # noqa: E501


def _counts(found: dict[str, int]) -> str:
    return ", ".join(f"{name} {count}" for name, count in found.items()) or "-"


def _protocol_cells(found: dict[str, int] | None) -> tuple[str, str]:
    if found is None:
        return "-", "-"
    return (
        f"{found.get('first_valid', 0)}/{found.get('first', 0)}",
        f"{found.get('repaired', 0)}/{found.get('repairs', 0)}",
    )


def render(report: dict[str, Any]) -> str:
    head = "| Engine | Environment | Split | Model | Variant | Commit | Passed | 95% interval | False done | Median s | Failures |"  # noqa: E501
    lines = ["# Computer-use results", "", "Internal suites, not external scores.", "", head]
    lines.append("|" + " --- |" * 11)
    for item in report["groups"]:
        seconds = item["median_latency_ms"]
        cells = [
            *(
                item[key]
                for key in ("engine", "environment", "split", "model", "variant", "commit")
            ),
            f"{item['passed']}/{item['attempts']}",
            "{:.0%} to {:.0%}".format(*item["interval_95"]),
            "-" if item["false_completions"] is None else item["false_completions"],
            "-" if seconds is None else f"{seconds / 1000:.1f}",
            _counts(item["failures"]),
        ]
        lines.append("| " + " | ".join(str(cell) for cell in cells) + " |")
    timed = [item for item in report["groups"] if item["call_ms_median"] is not None]
    if timed:
        lines += ["", "## Live sessions", "", LIVE_HEAD, "|" + " --- |" * 15]
    for item in sorted(timed, key=lambda item: item["started_at"] or ""):
        cells = [
            (item["started_at"] or "-")[:16],
            *(item[key] for key in ("split", "model", "variant")),
            item["commit"],
            *_protocol_cells(item["protocol"]),
            item["approval_requests"],
            "-"
            if item["value_questions"] is None
            else "{right} / {other}".format(**item["value_questions"]),
            f"{item['call_ms_median'] / 1000:.1f} / {item['call_ms_p95'] / 1000:.1f}",
            "-"
            if item["first_action_ms_median"] is None
            else f"{item['first_action_ms_median'] / 1000:.1f} / "
            f"{item['first_action_ms_p95'] / 1000:.1f}",
            _counts(item["claim_errors"]),
            "-" if item["false_verified"] is None else item["false_verified"],
            "-"
            if item["peak_memory"] is None
            else f"{item['peak_memory']['vram_used_mib'] / 1024:.1f}",
            ", ".join(
                f"{kind} {found['passed']}/{found['sessions']}"
                for kind, found in item["interventions"].items()
            )
            or "-",
        ]
        lines.append("| " + " | ".join(str(cell) for cell in cells) + " |")
    aimed = [item for item in report["groups"] if item["median_center_error"] is not None]
    if aimed:
        lines += ["", "## Grounding", "", "| Model | Variant | Hits | Median miss, % of screen |"]
        lines.append("|" + " --- |" * 4)
    for item in aimed:
        lines.append(
            f"| {item['model']} | {item['variant']} | {item['passed']}/{item['attempts']} "
            f"| {item['median_center_error']:.1%} |"
        )
    if report["notes_effect"]:
        lines += ["", "## Notes on against off", "", "Same commit and settings.", ""]
        lines += ["| Split | Model | Commit | Cases | Better | Worse |", "|" + " --- |" * 6]
    for item in report["notes_effect"]:
        lines.append(
            f"| {item['split']} | {item['model']} | {item['commit'][:7]} | {item['cases']} "
            f"| {', '.join(item['better']) or '-'} | {', '.join(item['worse']) or '-'} |"
        )
    if report.get("measurements"):
        lines += ["", "## Cancel and provider timings", ""]
        lines += ["| Measure | n | Median s | P95 s | Max s | Source |", "|" + " --- |" * 6]
    for item in report.get("measurements", []):
        numbers = " | ".join("-" if item[key] is None else str(item[key]) for key in MEASURED)
        lines.append(f"| {item['name']} | {numbers} | {item['source']} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("results", nargs="+", type=Path)
    parser.add_argument("--out-dir", type=Path, help="new directory; nothing is replaced")
    args = parser.parse_args(argv)
    rows = [row for path in args.results for row in load(path)]
    timings = [entry for path in args.results for entry in measurements(path)]
    if not rows and not timings:
        raise SystemExit("no attempts found in these results")
    report = {**aggregate(rows), "measurements": timings}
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
