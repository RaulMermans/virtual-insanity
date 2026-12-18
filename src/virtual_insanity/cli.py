"""vi-agent command-line interface."""

from __future__ import annotations

import json
import os
import sys
from importlib import import_module
from typing import Annotated, Any

import typer

from virtual_insanity import __version__
from virtual_insanity.config import load_settings
from virtual_insanity.core.agent import compile_agent_graph
from virtual_insanity.core.contracts import parse_mission_request
from virtual_insanity.core.errors import (
    AuthorizationError,
    ConfigurationError,
    MissionValidationError,
    TraceStorageError,
    UnsupportedExecutionError,
    VirtualInsanityError,
)
from virtual_insanity.core.graph import compile_graph, run_mission
from virtual_insanity.models.factory import provider_from_settings
from virtual_insanity.observability.local_sink import LocalJsonlSink
from virtual_insanity.privacy import apply_external_telemetry_restrictions

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    help="Virtual Insanity — Intelligence in motion.",
)


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(__version__)
        raise typer.Exit()


@app.callback()
def _root(
    version: Annotated[
        bool,
        typer.Option("--version", callback=_version_callback, is_eager=True, help="Show version"),
    ] = False,
) -> None:
    """Virtual Insanity CLI."""

    apply_external_telemetry_restrictions()


class DoctorCheck:
    def __init__(self, name: str, ok: bool, required: bool, detail: str) -> None:
        self.name = name
        self.ok = ok
        self.required = required
        self.detail = detail

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "ok": self.ok,
            "required": self.required,
            "detail": self.detail,
        }


def run_doctor_checks() -> list[DoctorCheck]:
    apply_external_telemetry_restrictions()
    checks: list[DoctorCheck] = []
    py_ok = sys.version_info >= (3, 12)
    checks.append(
        DoctorCheck(
            "python",
            py_ok,
            True,
            f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        )
    )
    for module in ("langgraph", "pydantic", "pydantic_settings", "typer", "langchain_core"):
        try:
            import_module(module)
            checks.append(DoctorCheck(f"dependency:{module}", True, True, "available"))
        except Exception as exc:
            checks.append(DoctorCheck(f"dependency:{module}", False, True, str(exc)))
    try:
        settings = load_settings()
        checks.append(
            DoctorCheck(
                "configuration",
                True,
                True,
                f"env={settings.env.value} log_level={settings.log_level}",
            )
        )
    except Exception as exc:
        checks.append(DoctorCheck("configuration", False, True, str(exc)))
        return checks
    try:
        compiled = compile_graph()
        checks.append(DoctorCheck("langgraph_compile", True, True, type(compiled).__name__))
        compile_agent_graph()
        checks.append(DoctorCheck("langgraph_agent_compile", True, True, "CompiledStateGraph"))
    except Exception as exc:
        checks.append(DoctorCheck("langgraph_compile", False, True, str(exc)))
    data_dir = settings.resolved_data_dir()
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
        probe = data_dir / ".doctor-write-probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        checks.append(DoctorCheck("data_dir", True, True, str(data_dir)))
    except OSError as exc:
        checks.append(DoctorCheck("data_dir", False, True, str(exc)))
    traces_dir = settings.traces_dir()
    if not settings.trace_enabled:
        checks.append(
            DoctorCheck("trace_storage", False, False, "tracing disabled via VI_TRACE_ENABLED")
        )
    else:
        try:
            traces_dir.mkdir(parents=True, exist_ok=True)
            checks.append(DoctorCheck("trace_storage", True, True, str(traces_dir)))
        except OSError as exc:
            checks.append(DoctorCheck("trace_storage", False, True, str(exc)))
    tracing_flag = os.environ.get("LANGCHAIN_TRACING_V2", "false").lower()
    privacy_ok = tracing_flag in {"false", "0", "no"}
    checks.append(
        DoctorCheck(
            "privacy_defaults",
            privacy_ok,
            True,
            "LangChain/LangSmith tracing disabled" if privacy_ok else "external tracing is enabled",
        )
    )
    try:
        provider = provider_from_settings(settings)
        descriptor = provider.describe()
        detail = (
            f"configured={descriptor.configured} reachable={descriptor.reachable} "
            f"operational={descriptor.operational} provider={descriptor.provider}"
        )
        checks.append(DoctorCheck("model_provider", True, False, detail))
    except ConfigurationError as exc:
        checks.append(DoctorCheck("model_provider", False, False, str(exc)))
    try:
        from virtual_insanity.execution.policy import load_policy

        policy = load_policy(settings.resolved_policy_path())
        checks.append(
            DoctorCheck(
                "policy",
                True,
                True,
                f"path={settings.resolved_policy_path()} write={policy.allow_workspace_write}",
            )
        )
    except Exception as exc:
        checks.append(DoctorCheck("policy", False, True, str(exc)))
    try:
        import shutil
        import uuid

        from virtual_insanity.workspace import WorkspaceLimits, create_workspace

        workspace_probe = create_workspace(
            f"doctor-{uuid.uuid4().hex[:16]}",
            settings.resolved_data_dir(),
            [],
            limits=WorkspaceLimits(**settings.workspace_limits()),
        )
        shutil.rmtree(workspace_probe.root, ignore_errors=True)
        checks.append(
            DoctorCheck("workspace", True, True, f"ready id={workspace_probe.mission_id}")
        )
    except Exception as exc:
        checks.append(DoctorCheck("workspace", False, True, str(exc)))
    from virtual_insanity.sandbox import inspect_sandbox

    sandbox = inspect_sandbox()
    checks.append(
        DoctorCheck(
            "python_execute",
            True,
            False,
            f"{sandbox['python_execute']}: {sandbox['reason']}",
        )
    )
    from virtual_insanity.core.capabilities import inspect_browser_runtime
    from virtual_insanity.execution.policy import load_policy as _load_policy
    from virtual_insanity.research.gateway import configured_provider

    browser_probe = inspect_browser_runtime()
    checks.append(
        DoctorCheck(
            "browser_dependency",
            bool(browser_probe.get("installed")),
            False,
            "playwright installed"
            if browser_probe.get("installed")
            else str(browser_probe.get("reason")),
        )
    )
    checks.append(
        DoctorCheck(
            "chromium_executable",
            bool(browser_probe.get("chromium_executable") or browser_probe.get("chromium")),
            False,
            "chromium executable discovered"
            if browser_probe.get("chromium")
            else str(browser_probe.get("reason")),
        )
    )
    checks.append(
        DoctorCheck(
            "chromium_launch",
            bool(browser_probe.get("launch") or browser_probe.get("operational")),
            False,
            "chromium launched"
            if browser_probe.get("operational")
            else str(browser_probe.get("reason")),
        )
    )
    checks.append(
        DoctorCheck(
            "fixture_restrictions",
            bool(browser_probe.get("fixture_isolation") or browser_probe.get("isolation")),
            False,
            "fixture origin allowlist is implemented in the session worker; "
            "doctor is not a live mission",
        )
    )
    checks.append(
        DoctorCheck(
            "network_isolation",
            False,
            False,
            "open-internet isolation is not claimed; DNS mapping plus route abort only, "
            "no OS netns",
        )
    )
    provider_name = configured_provider()
    from virtual_insanity.research.gateway import search_provider_status
    from virtual_insanity.tools.audio import audio_status
    from virtual_insanity.tools.vision import vision_status

    search = search_provider_status()
    checks.append(
        DoctorCheck(
            "research_provider",
            provider_name in {"wikipedia", "mediawiki", "brave"},
            False,
            f"provider={provider_name} availability={search.get('availability')} "
            f"brave_key={search.get('brave_key')} authorized={search.get('brave_authorized')}; "
            f"tools remain off until --enable-research",
        )
    )
    vision = vision_status()
    checks.append(
        DoctorCheck(
            "vision_model",
            bool(vision.get("ready")),
            False,
            str(vision.get("model_id") or vision.get("reason")),
        )
    )
    audio = audio_status()
    checks.append(
        DoctorCheck(
            "audio_engine",
            bool(audio.get("ready")),
            False,
            str(audio.get("engine") or audio.get("reason")),
        )
    )
    checks.append(
        DoctorCheck(
            "browser_runtime",
            bool(browser_probe.get("operational")),
            False,
            "chromium launch succeeded"
            if browser_probe.get("operational")
            else str(browser_probe.get("reason")),
        )
    )
    try:
        policy_now = _load_policy(settings.resolved_policy_path())
        authorized = bool(getattr(policy_now, "allow_browser", False))
    except Exception:
        authorized = False
    from virtual_insanity.core.capabilities import inspect_desktop_runtime

    desktop = inspect_desktop_runtime(live_probe=False)
    checks.append(
        DoctorCheck(
            "desktop_image",
            bool(desktop.get("image")),
            False,
            str(desktop.get("reason") or desktop.get("image") or "worker image missing"),
        )
    )
    checks.append(
        DoctorCheck(
            "desktop_isolation",
            bool(desktop.get("isolation")),
            False,
            "network=none, cap-drop ALL, no-new-privileges, read-only root"
            if desktop.get("isolation")
            else str(desktop.get("reason")),
        )
    )
    checks.append(
        DoctorCheck(
            "browser_authorized",
            False,
            False,
            (
                "not authorized for the current mission (doctor has no mission); "
                f"policy.allow_browser={authorized}; enable with --enable-browser"
            ),
        )
    )
    return checks


@app.command()
def doctor(
    json_output: Annotated[bool, typer.Option("--json", help="Machine-readable output")] = False,
) -> None:
    """Validate local runtime health."""

    checks = run_doctor_checks()
    required_failed = [check for check in checks if check.required and not check.ok]
    payload = {
        "ok": not required_failed,
        "version": __version__,
        "checks": [check.as_dict() for check in checks],
    }
    if json_output:
        typer.echo(json.dumps(payload, indent=2))
    else:
        for check in checks:
            mark = "PASS" if check.ok else ("FAIL" if check.required else "WARN")
            typer.echo(f"[{mark}] {check.name}: {check.detail}")
        typer.echo("ok" if payload["ok"] else "doctor found required failures")
    if required_failed:
        raise typer.Exit(1)


@app.command()
def run(
    objective: Annotated[str, typer.Argument(help="Mission objective")],
    dry_run: Annotated[bool, typer.Option("--dry-run", help="Execute the smoke graph")] = False,
    json_output: Annotated[bool, typer.Option("--json", help="Machine-readable output")] = False,
    max_steps: Annotated[int, typer.Option("--max-steps", min=1, max=32)] = 8,
    timeout: Annotated[float, typer.Option("--timeout", min=0.1, max=300.0)] = 30.0,
    max_tokens: Annotated[int, typer.Option("--max-tokens", min=1, max=200000)] = 32768,
    provider_name: Annotated[
        str | None,
        typer.Option("--provider", help="Model provider: scripted or ollama. Required live."),
    ] = None,
    model: Annotated[str | None, typer.Option("--model", help="Provider model identity")] = None,
    inputs: Annotated[
        list[str] | None,
        typer.Option("--input", help="Explicit input file copied into the mission workspace"),
    ] = None,
    output_dir: Annotated[
        str | None,
        typer.Option("--output-dir", help="Export verified artifacts; enables workspace write"),
    ] = None,
    protocol: Annotated[
        str | None,
        typer.Option(
            "--protocol",
            help="Action protocol: json_v1, json_v2, or ollama_tools",
        ),
    ] = None,
    enable_browser: Annotated[
        bool,
        typer.Option(
            "--enable-browser",
            help="Enable isolated fixture browser tools for this mission. Default off.",
        ),
    ] = False,
    enable_research: Annotated[
        bool,
        typer.Option(
            "--enable-research",
            help="Enable controlled Research Gateway tools for this mission. Default off.",
        ),
    ] = False,
    enable_visual: Annotated[
        bool,
        typer.Option(
            "--enable-visual",
            help="Enable isolated virtual-desktop tools for this mission. Default off.",
        ),
    ] = False,
    visual_only: Annotated[
        bool,
        typer.Option(
            "--visual-only",
            help="Visual tools only: no programmatic writes, browser DOM, or research.",
        ),
    ] = False,
    adaptive_routing: Annotated[
        bool,
        typer.Option(
            "--adaptive-routing",
            help="Treat enabled modalities as optional unless explicitly required.",
        ),
    ] = False,
    allowed_modalities: Annotated[
        list[str] | None,
        typer.Option(
            "--allow-modality",
            help="Restrict execution to these modalities; repeat for more than one.",
        ),
    ] = None,
    required_capabilities: Annotated[
        list[str] | None,
        typer.Option(
            "--require-capability",
            help="Require programmatic, browser, visual, or research; repeat as needed.",
        ),
    ] = None,
    lazy_sessions: Annotated[
        bool,
        typer.Option("--lazy-sessions", help="Start optional browser/desktop on first use."),
    ] = False,
    browser_fixture: Annotated[
        str | None,
        typer.Option(
            "--browser-fixture",
            help="Synthetic fixture directory required when --enable-browser is set",
        ),
    ] = None,
    execution_strategy: Annotated[
        str | None,
        typer.Option(
            "--execution-strategy",
            help="react (default) or plan_execute. Never selected automatically.",
        ),
    ] = None,
    profile: Annotated[
        str | None,
        typer.Option(
            "--profile",
            help="Enforce an SDK capability profile (restricted-preview or experimental-visual).",
        ),
    ] = None,
) -> None:
    """Run a mission. --dry-run is the smoke graph; live runs use the agent graph."""

    apply_external_telemetry_restrictions()
    settings = load_settings()
    try:
        payload: dict[str, Any] = {
            "objective": objective,
            "dry_run": dry_run,
            "max_steps": max_steps,
            "timeout_seconds": timeout,
            "max_tokens": max_tokens,
            "input_paths": list(inputs or []),
            "enable_browser": enable_browser,
            "enable_research": enable_research,
            "enable_visual": enable_visual,
            "visual_only": visual_only,
            "adaptive_routing": adaptive_routing,
            "allowed_modalities": allowed_modalities,
            "required_capabilities": list(required_capabilities or []),
        }
        if lazy_sessions:
            os.environ["VI_LAZY_SESSIONS"] = "1"
        if output_dir:
            payload["output_dir"] = output_dir
            payload["workspace_write"] = True
        if browser_fixture:
            payload["fixture_root"] = browser_fixture
        request = parse_mission_request(payload)
    except MissionValidationError as exc:
        _fail(str(exc), json_output=json_output, code=exc.code)
        return
    sink = LocalJsonlSink(settings.traces_dir(), enabled=settings.trace_enabled)
    provider = None
    if not dry_run:
        updates: dict[str, Any] = {}
        if provider_name:
            updates["model_provider"] = provider_name
        if model:
            updates["model_id"] = model
        if protocol:
            updates["action_protocol"] = protocol
        if execution_strategy:
            updates["execution_strategy"] = execution_strategy
            os.environ["VI_EXECUTION_STRATEGY"] = execution_strategy
        if updates:
            settings = settings.model_copy(update=updates)
        if provider_name is None and settings.model_provider is None:
            _fail(
                "live execution requires --provider (never falls back to cloud)",
                json_output=json_output,
                code="provider_required",
            )
            return
        try:
            provider = provider_from_settings(settings, provider_name=provider_name)
        except ConfigurationError as exc:
            _fail(str(exc), json_output=json_output, code=exc.code)
            return
    try:
        from virtual_insanity.execution.policy import load_policy
        from virtual_insanity.sdk.profiles import (
            intersect_policy_with_profile,
            resolve_sdk_profile,
            validate_request_for_profile,
        )

        policy = load_policy(settings.resolved_policy_path())
        if profile is not None:
            sdk_profile = resolve_sdk_profile(profile)
            policy = intersect_policy_with_profile(policy, sdk_profile)
            request = validate_request_for_profile(request, sdk_profile, policy)
        result = run_mission(request, sink, provider=provider, policy=policy)
    except (ConfigurationError, AuthorizationError, MissionValidationError) as exc:
        _fail(str(exc), json_output=json_output, code=exc.code)
        return
    except TraceStorageError as exc:
        _fail(str(exc), json_output=json_output, code=exc.code)
        return
    except UnsupportedExecutionError as exc:
        _fail(str(exc), json_output=json_output, code=exc.code)
        return
    except VirtualInsanityError as exc:
        _fail(str(exc), json_output=json_output, code=exc.code)
        return
    payload = result.model_dump(mode="json")
    if json_output:
        typer.echo(json.dumps(payload, indent=2))
    else:
        typer.echo(f"{result.status.value} run_id={result.run_id} steps={result.steps_executed}")
        message = result.output.get("message") or result.output.get("answer")
        if isinstance(message, str):
            typer.echo(message)
    if result.error is not None or result.status.value in {"failed", "rejected", "blocked"}:
        raise typer.Exit(1)


def _fail(message: str, *, json_output: bool, code: str) -> None:
    if json_output:
        typer.echo(json.dumps({"ok": False, "code": code, "error": message}))
    else:
        typer.echo(message, err=True)
    raise typer.Exit(1)


def main() -> None:
    app()
