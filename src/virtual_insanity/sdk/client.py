"""Thin public Python SDK facade over the Virtual Insanity LangGraph runtime."""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import uuid
from collections.abc import Callable, Iterable, Iterator
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal, cast

from pydantic import BaseModel, ConfigDict, Field

from virtual_insanity import __version__
from virtual_insanity.browser.attachment import BrowserAttachment
from virtual_insanity.config import Settings, load_settings
from virtual_insanity.core.capabilities import (
    CapabilityManifest,
    CapabilityState,
    inspect_browser_runtime,
    inspect_desktop_runtime,
)
from virtual_insanity.core.contracts import (
    RUN_ID_PATTERN,
    ArtifactRef,
    ExecutionMode,
    FinishDisposition,
    MissionError,
    MissionRequest,
    MissionResult,
    TerminalStatus,
    VerificationStatus,
    parse_mission_request,
)
from virtual_insanity.core.errors import (
    AuthorizationError,
    ConfigurationError,
    MissionValidationError,
    TraceStorageError,
    UnsupportedExecutionError,
    VirtualInsanityError,
    WorkspaceError,
)
from virtual_insanity.core.graph import run_mission
from virtual_insanity.core.live_session import LiveEvent, LiveSession, ScreenCheck
from virtual_insanity.desktop.host_driver import HostDesktopDriver
from virtual_insanity.desktop.qualification import ActorQualification
from virtual_insanity.execution.autonomy import AutonomyMode
from virtual_insanity.execution.policy import ExecutionPolicy, load_policy
from virtual_insanity.models.base import ModelProvider
from virtual_insanity.models.factory import provider_from_settings
from virtual_insanity.models.scripted import ScriptedProvider
from virtual_insanity.observability.events import EventType, TraceEvent
from virtual_insanity.observability.local_sink import LocalJsonlSink
from virtual_insanity.privacy import apply_external_telemetry_restrictions
from virtual_insanity.sdk.live import (
    LiveSessionHandle,
    build_live_session,
    live_policy,
    resolve_attachment,
)
from virtual_insanity.sdk.profiles import (
    SDKProfileName,
    SDKProfileSpec,
    intersect_policy_with_profile,
    resolve_sdk_profile,
    validate_request_for_profile,
)
from virtual_insanity.sdk.telemetry import (
    ResourceUsage,
    RunTelemetry,
    read_run_telemetry,
    redacted_trace_ref,
)
from virtual_insanity.workspace import (
    WorkspaceLimits,
    close_workspace,
    contained_path,
    create_workspace,
    read_regular_file,
)


class CompletionAuthority(StrEnum):
    """Authority that finalized a mission outcome."""

    RUNTIME_OWNED = "runtime_owned"
    MODEL_PROPOSED = "model_proposed"
    NONE = "none"


class RecoveryAction(StrEnum):
    """Consumer-facing escalation or recovery guidance."""

    NONE = "none"
    RETRY_WITH_CONSTRAINTS = "retry_with_constraints"
    ESCALATE_TO_OPERATOR = "escalate_to_operator"
    REQUEST_CAPABILITY_OPT_IN = "request_capability_opt_in"
    FIX_INPUT_OR_CONTRACT = "fix_input_or_contract"


class CapabilityReport(BaseModel):
    """Read-only capability envelope for an initialized SDK client."""

    model_config = ConfigDict(extra="forbid")

    profile: SDKProfileName
    description: str
    experimental: bool
    version: str
    supported_modalities: list[ExecutionMode]
    supported_tools: list[str]
    disabled_capabilities: list[str]
    manifest: CapabilityManifest
    requires_explicit_write_opt_in: bool = True


class ArtifactContent(BaseModel):
    """Authorized, workspace-bounded artifact payload with integrity verification."""

    model_config = ConfigDict(extra="forbid")

    ref: ArtifactRef
    content_bytes: bytes
    verified_sha256: bool

    def as_text(self, encoding: str = "utf-8") -> str:
        return self.content_bytes.decode(encoding)


class SDKMissionResult(BaseModel):
    """Structured consumer-facing mission result."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    profile: SDKProfileName
    status: TerminalStatus
    verification_status: VerificationStatus
    verified: bool
    completion_authority: CompletionAuthority
    finish_disposition: FinishDisposition | None = None
    output: dict[str, Any] = Field(default_factory=dict)
    error: MissionError | None = None
    executed_modalities: list[str] = Field(default_factory=list)
    artifacts: list[ArtifactRef] = Field(default_factory=list)
    artifact_integrity: bool | None = None
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    resource_usage: ResourceUsage = Field(default_factory=ResourceUsage)
    supported_capabilities: list[str] = Field(default_factory=list)
    recovery_action: RecoveryAction = RecoveryAction.NONE
    recovery_reason: str | None = None
    trace_ref: str
    workspace_id: str | None = None
    dry_run: bool
    raw_result: MissionResult


@contextlib.contextmanager
def _sdk_runtime_env_guard(
    *,
    protocol: str | None = None,
    enable_visual_probe: bool = False,
) -> Iterator[None]:
    """Keep autonomous evaluator recovery off and apply optional protocol without leaking env."""

    keys = (
        "VI_RUNTIME_EVALUATOR",
        "VI_ACTION_PROTOCOL",
        "VI_DESKTOP_PROBE",
        "VI_DESKTOP_SCENE",
        "VI_DESKTOP_GROUNDED_CLICKS",
    )
    previous = {key: os.environ.get(key) for key in keys}
    os.environ["VI_RUNTIME_EVALUATOR"] = "0"
    if protocol is not None:
        os.environ["VI_ACTION_PROTOCOL"] = protocol
    if enable_visual_probe:
        os.environ["VI_DESKTOP_PROBE"] = "1"
        os.environ["VI_DESKTOP_SCENE"] = "1"
        os.environ["VI_DESKTOP_GROUNDED_CLICKS"] = "1"
    try:
        yield
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _extract_run_id(target: SDKMissionResult | MissionResult | str) -> str:
    if isinstance(target, (SDKMissionResult, MissionResult)):
        run_id = target.run_id
    else:
        run_id = target.strip()
    if not RUN_ID_PATTERN.fullmatch(run_id):
        raise WorkspaceError("invalid run_id", code="workspace_path_rejected")
    return run_id


def _completion_authority_from(result: MissionResult) -> CompletionAuthority:
    raw = result.output.get("completion_authority")
    if raw == CompletionAuthority.RUNTIME_OWNED.value:
        return CompletionAuthority.RUNTIME_OWNED
    if raw == CompletionAuthority.MODEL_PROPOSED.value:
        return CompletionAuthority.MODEL_PROPOSED
    return CompletionAuthority.NONE


def _recovery_guidance(
    result: MissionResult,
    *,
    profile: SDKProfileSpec,
) -> tuple[RecoveryAction, str | None]:
    if result.status is TerminalStatus.DRY_RUN_COMPLETED:
        return RecoveryAction.NONE, None
    if (
        result.status is TerminalStatus.SUCCEEDED
        and result.verification_status is VerificationStatus.VERIFIED
    ):
        return RecoveryAction.NONE, None
    if result.status is TerminalStatus.COMPLETED:
        if result.verification_status is VerificationStatus.UNVERIFIABLE:
            return (
                RecoveryAction.NONE,
                "mission completed without a caller acceptance contract; "
                "provide AnswerAcceptance for runtime-owned verification",
            )
        return (
            RecoveryAction.ESCALATE_TO_OPERATOR,
            f"mission completed with verification_status={result.verification_status.value}",
        )
    code = result.error.code if result.error is not None else ""
    if code in {"profile_restriction", "desktop_transfer_disabled", "visual_not_authorized"}:
        return (
            RecoveryAction.REQUEST_CAPABILITY_OPT_IN,
            f"blocked by profile '{profile.name.value}' ({code})",
        )
    if code in {
        "mission_validation_error",
        "workspace_path_rejected",
        "provider_required",
        "configuration_error",
    }:
        return RecoveryAction.FIX_INPUT_OR_CONTRACT, result.error.message if result.error else code
    if code in {"budget_exceeded", "tool_timeout", "provider_timeout", "stalled_actions"}:
        return (
            RecoveryAction.RETRY_WITH_CONSTRAINTS,
            result.error.message if result.error else code,
        )
    return (
        RecoveryAction.ESCALATE_TO_OPERATOR,
        result.error.message if result.error else f"terminal status={result.status.value}",
    )


class VirtualInsanity:
    """Thin, locally installable Python SDK facade for Virtual Insanity.

    Importing or instantiating this class never launches browsers, Docker containers,
    or model services.
    """

    def __init__(
        self,
        *,
        profile: str | SDKProfileName = SDKProfileName.RESTRICTED_PREVIEW,
        provider: ModelProvider | None = None,
        provider_name: str | None = None,
        model: str | None = None,
        protocol: Literal["json_v1", "json_v2", "ollama_tools"] | None = None,
        data_dir: Path | str | None = None,
        policy_path: Path | str | None = None,
        policy: ExecutionPolicy | None = None,
        trace_enabled: bool = True,
    ) -> None:
        apply_external_telemetry_restrictions()
        self._profile: SDKProfileSpec = resolve_sdk_profile(profile)
        self._settings: Settings = load_settings()
        updates: dict[str, Any] = {"trace_enabled": trace_enabled}
        if data_dir is not None:
            updates["data_dir"] = Path(data_dir)
        if policy_path is not None:
            updates["policy_path"] = Path(policy_path)
        if provider_name is not None:
            updates["model_provider"] = provider_name
        if model is not None:
            updates["model_id"] = model
        if protocol is not None:
            updates["action_protocol"] = protocol
        self._settings = self._settings.model_copy(update=updates)
        self._provider_override = provider
        self._provider_name = provider_name
        self._protocol_override = protocol
        base_policy = (
            policy if policy is not None else load_policy(self._settings.resolved_policy_path())
        )
        self._base_policy: ExecutionPolicy = base_policy
        self._effective_policy: ExecutionPolicy = intersect_policy_with_profile(
            base_policy,
            self._profile,
        )

    @property
    def profile(self) -> SDKProfileSpec:
        return self._profile

    @property
    def effective_policy(self) -> ExecutionPolicy:
        return self._effective_policy

    @property
    def data_dir(self) -> Path:
        return self._settings.resolved_data_dir()

    @property
    def traces_dir(self) -> Path:
        return self._settings.traces_dir()

    def capabilities(self) -> CapabilityReport:
        """Inspect supported and disabled capabilities without starting workers."""

        policy = self._effective_policy
        prog_allowed = ExecutionMode.PROGRAMMATIC in policy.supported_modalities
        browser_allowed = (
            policy.allow_browser and ExecutionMode.BROWSER in policy.supported_modalities
        )
        visual_allowed = policy.allow_visual and ExecutionMode.VISUAL in policy.supported_modalities

        browser_probe = inspect_browser_runtime(launch_probe=False) if browser_allowed else {}
        desktop_probe = (
            inspect_desktop_runtime(live_probe=False, skip_live_probe=True)
            if visual_allowed
            else {}
        )
        manifest = CapabilityManifest(
            programmatic=CapabilityState(
                available=prog_allowed,
                enabled=prog_allowed,
                authorized=prog_allowed,
            ),
            browser=CapabilityState(
                available=bool(browser_probe.get("installed") and browser_probe.get("chromium")),
                enabled=False,
                authorized=browser_allowed,
            ),
            visual=CapabilityState(
                available=bool(
                    desktop_probe.get("docker")
                    and desktop_probe.get("image")
                    and desktop_probe.get("isolation")
                ),
                enabled=False,
                authorized=visual_allowed,
            ),
            research=CapabilityState(available=False, enabled=False, authorized=False),
            isolation_configured=bool(
                browser_probe.get("isolation") or desktop_probe.get("isolation")
            ),
            isolation_blocked_reason=(
                str(browser_probe.get("reason") or desktop_probe.get("reason"))
                if (browser_probe.get("reason") or desktop_probe.get("reason"))
                else None
            ),
            visual_only=self._profile.name is SDKProfileName.EXPERIMENTAL_VISUAL,
            image_understanding=bool(desktop_probe.get("image_understanding")),
            desktop_dependencies=bool(desktop_probe.get("docker") and desktop_probe.get("image")),
            graphical_session=bool(desktop_probe.get("isolation")),
            visual_observation=bool(visual_allowed and desktop_probe.get("isolation")),
            visual_interaction=bool(
                visual_allowed
                and policy.allow_desktop_interaction
                and desktop_probe.get("isolation")
            ),
        )
        return CapabilityReport(
            profile=self._profile.name,
            description=self._profile.description,
            experimental=self._profile.experimental,
            version=__version__,
            supported_modalities=list(policy.supported_modalities),
            supported_tools=list(policy.supported_tools),
            disabled_capabilities=list(self._profile.disabled_capabilities),
            manifest=manifest,
            requires_explicit_write_opt_in=True,
        )

    def validate(self, request: MissionRequest | dict[str, Any]) -> MissionRequest:
        """Validate a mission request against contract and active SDK profile bounds."""

        parsed = request if isinstance(request, MissionRequest) else parse_mission_request(request)
        return validate_request_for_profile(parsed, self._profile, self._effective_policy)

    def _resolve_provider(self) -> ModelProvider:
        if self._provider_override is not None:
            return self._provider_override
        if self._provider_name is None and self._settings.model_provider is None:
            raise ConfigurationError(
                "live execution requires an explicit provider or provider_name "
                "(never falls back to cloud)",
                code="provider_required",
            )
        return provider_from_settings(self._settings, provider_name=self._provider_name)

    def run(
        self,
        request: MissionRequest | dict[str, Any],
        *,
        dry_run: bool | None = None,
    ) -> SDKMissionResult:
        """Execute a mission under the active SDK profile and return a structured result."""

        apply_external_telemetry_restrictions()
        parsed = request if isinstance(request, MissionRequest) else parse_mission_request(request)
        if dry_run is not None and parsed.dry_run != dry_run:
            parsed = parsed.model_copy(update={"dry_run": dry_run})

        sink = LocalJsonlSink(self.traces_dir, enabled=self._settings.trace_enabled)
        run_id = parsed.require_run_id()

        try:
            validated = validate_request_for_profile(
                parsed,
                self._profile,
                self._effective_policy,
            )
        except (UnsupportedExecutionError, AuthorizationError, MissionValidationError) as exc:
            now = datetime.now(UTC)
            sink.emit(
                TraceEvent(
                    run_id=run_id,
                    event_type=EventType.MISSION_FAILED,
                    status=TerminalStatus.REJECTED.value,
                    error_class=exc.code,
                    failure_class=exc.code,
                )
            )
            raw = MissionResult(
                run_id=run_id,
                status=TerminalStatus.REJECTED,
                output={},
                error=MissionError(code=exc.code, message=str(exc)),
                steps_executed=0,
                started_at=now,
                completed_at=now,
                duration_ms=0.0,
                dry_run=parsed.dry_run,
                verification_status=VerificationStatus.UNSUPPORTED,
                finish_disposition=FinishDisposition.CAPABILITY_UNAVAILABLE,
            )
            return self._build_sdk_result(raw, telemetry=None)

        provider: ModelProvider | None = None
        if not validated.dry_run:
            try:
                provider = self._resolve_provider()
            except ConfigurationError as exc:
                now = datetime.now(UTC)
                sink.emit(
                    TraceEvent(
                        run_id=run_id,
                        event_type=EventType.MISSION_FAILED,
                        status=TerminalStatus.BLOCKED.value,
                        error_class=exc.code,
                        failure_class=exc.code,
                    )
                )
                raw = MissionResult(
                    run_id=run_id,
                    status=TerminalStatus.BLOCKED,
                    output={},
                    error=MissionError(code=exc.code, message=str(exc)),
                    steps_executed=0,
                    started_at=now,
                    completed_at=now,
                    duration_ms=0.0,
                    dry_run=False,
                    verification_status=VerificationStatus.UNVERIFIED,
                    finish_disposition=FinishDisposition.EXECUTION_BLOCKED,
                )
                return self._build_sdk_result(raw, telemetry=None)

        with _sdk_runtime_env_guard(
            protocol=self._protocol_override,
            enable_visual_probe=(
                self._profile.name is SDKProfileName.EXPERIMENTAL_VISUAL and not validated.dry_run
            ),
        ):
            raw = run_mission(
                validated,
                sink,
                provider=provider,
                policy=self._effective_policy,
                data_dir=self.data_dir,
            )

        telemetry: RunTelemetry | None = None
        with contextlib.suppress(TraceStorageError):
            telemetry = read_run_telemetry(run_id, self.traces_dir, include_events=False)
        return self._build_sdk_result(raw, telemetry=telemetry)

    def create_live_session(
        self,
        *,
        autonomy_mode: AutonomyMode | str = AutonomyMode.DRY_RUN,
        fixture_root: Path | str | None = None,
        browser_attachment: BrowserAttachment | str = "isolated",
        profile_dir: Path | str | None = None,
        cdp_url: str | None = None,
        headless: bool = True,
        host_driver: HostDesktopDriver | None = None,
        excluded_apps: Iterable[str] = (),
        excluded_domains: Iterable[str] = (),
        input_paths: Iterable[Path | str] = (),
        workspace_write: bool = False,
        provider: ModelProvider | None = None,
        on_event: Callable[[LiveEvent], None] | None = None,
        max_steps: int = 16,
        timeout_seconds: float = 300.0,
        max_tokens: int = 100_000,
        approval_ttl_seconds: float = 300.0,
        expect_screen: Iterable[ScreenCheck] = (),
        qualification: ActorQualification | None = None,
    ) -> LiveSessionHandle:
        """Prepare an interactive session. Nothing launches until ``start``.

        Options can only narrow the policy: the stricter mode wins and exclusions are added.
        The browser is available only with ``fixture_root``.

        ``expect_screen`` describes the end state on the host desktop. The runtime then checks
        it on a fresh view, and only then reports the result as verified. Never fill it from
        model output: the caller is what makes it trustworthy.

        ``qualification`` is needed only for a model on a driver that is otherwise for scripts.
        """

        checks = tuple(expect_screen)
        if checks and host_driver is None:
            raise MissionValidationError("expect_screen needs a host_driver")
        apply_external_telemetry_restrictions()
        if self._profile.name is not SDKProfileName.RESTRICTED_PREVIEW:
            raise UnsupportedExecutionError(
                f"live sessions are not available in profile '{self._profile.name.value}'",
                code="profile_restriction",
            )
        try:
            mode = AutonomyMode(autonomy_mode)
        except ValueError as exc:
            valid = ", ".join(AutonomyMode)
            raise MissionValidationError(f"autonomy_mode must be one of: {valid}") from exc
        attachment = resolve_attachment(
            browser_attachment, profile_dir=profile_dir, cdp_url=cdp_url, headless=headless
        )
        if fixture_root is None and attachment != BrowserAttachment(headless=attachment.headless):
            raise MissionValidationError("browser options need a fixture_root")
        policy = live_policy(
            self._effective_policy,
            self._base_policy,
            host_driver=host_driver,
            excluded_apps=excluded_apps,
            excluded_domains=excluded_domains,
        )
        if workspace_write and not policy.allow_workspace_write:
            raise AuthorizationError("workspace writes are blocked by the effective policy")
        model = provider or self._resolve_provider()
        scripted = isinstance(model, ScriptedProvider)
        if getattr(host_driver, "scripted_only", False) and not scripted:
            problem = (
                "no qualification was given"
                if qualification is None
                else qualification.mismatch(
                    model=model.describe(),
                    driver=cast(HostDesktopDriver, host_driver),
                    mode=mode,
                    has_screen_check=bool(checks),
                )
            )
            if problem:
                raise UnsupportedExecutionError(
                    f"this desktop driver is experimental and accepts scripts only: {problem}",
                    code="profile_restriction",
                )
        workspace = create_workspace(
            str(uuid.uuid4()),
            self.data_dir,
            [str(path) for path in input_paths],
            limits=WorkspaceLimits(**self._settings.workspace_limits()),
        )
        sink = LocalJsonlSink(self.traces_dir) if self._settings.trace_enabled else None

        def build(notify: Callable[[LiveEvent], None]) -> LiveSession:
            return build_live_session(
                provider=model,
                policy=policy,
                mode=mode,
                workspace=workspace,
                workspace_write=workspace_write,
                attachment=attachment,
                fixture_root=None if fixture_root is None else str(fixture_root),
                host_driver=host_driver,
                on_event=notify,
                trace_sink=sink,
                max_steps=max_steps,
                timeout_seconds=timeout_seconds,
                max_tokens=max_tokens,
                approval_ttl_seconds=approval_ttl_seconds,
                expect_screen=checks,
            )

        try:
            return LiveSessionHandle(build, on_event=on_event, read_telemetry=self.telemetry)
        except BaseException:
            close_workspace(workspace)
            raise

    def _build_sdk_result(
        self,
        raw: MissionResult,
        *,
        telemetry: RunTelemetry | None,
    ) -> SDKMissionResult:
        authority = _completion_authority_from(raw)
        recovery_action, recovery_reason = _recovery_guidance(raw, profile=self._profile)
        usage = (
            telemetry.resource_usage.model_copy(
                update={
                    "steps_executed": raw.steps_executed,
                    "duration_ms": round(raw.duration_ms, 2),
                }
            )
            if telemetry is not None
            else ResourceUsage(
                steps_executed=raw.steps_executed,
                duration_ms=round(raw.duration_ms, 2),
            )
        )
        evidence_raw = raw.output.get("evidence_refs")
        evidence: list[dict[str, Any]] = (
            [dict(item) for item in evidence_raw if isinstance(item, dict)]
            if isinstance(evidence_raw, list)
            else []
        )
        executed_modalities = list(telemetry.executed_modalities) if telemetry is not None else []
        verified = (
            raw.status is TerminalStatus.SUCCEEDED
            and raw.verification_status is VerificationStatus.VERIFIED
        )
        return SDKMissionResult(
            run_id=raw.run_id,
            profile=self._profile.name,
            status=raw.status,
            verification_status=raw.verification_status,
            verified=verified,
            completion_authority=authority,
            finish_disposition=raw.finish_disposition,
            output=dict(raw.output),
            error=raw.error,
            executed_modalities=executed_modalities,
            artifacts=list(raw.artifacts),
            artifact_integrity=raw.artifact_integrity,
            evidence=evidence,
            resource_usage=usage,
            supported_capabilities=[m.value for m in self._effective_policy.supported_modalities],
            recovery_action=recovery_action,
            recovery_reason=recovery_reason,
            trace_ref=redacted_trace_ref(raw.run_id),
            workspace_id=raw.workspace_id,
            dry_run=raw.dry_run,
            raw_result=raw,
        )

    def _workspace_root(self, run_id: str) -> Path:
        workspaces_dir = self.data_dir.resolve() / "workspaces"
        if not workspaces_dir.exists() or workspaces_dir.is_symlink():
            raise WorkspaceError(
                f"workspace not found for run_id '{run_id}'",
                code="workspace_path_rejected",
            )
        root = contained_path(workspaces_dir, run_id)
        if not root.is_dir():
            raise WorkspaceError(
                f"workspace not found for run_id '{run_id}'",
                code="workspace_path_rejected",
            )
        return root

    def artifacts(self, target: SDKMissionResult | MissionResult | str) -> list[ArtifactRef]:
        """List authorized artifacts recorded in a mission's isolated workspace manifest."""

        run_id = _extract_run_id(target)
        root = self._workspace_root(run_id)
        manifest_path = contained_path(root, "meta/manifest.json")
        raw_bytes = read_regular_file(
            manifest_path,
            max_bytes=WorkspaceLimits().max_output_bytes,
        )
        try:
            payload = json.loads(raw_bytes.decode("utf-8"))
        except Exception as exc:
            raise WorkspaceError(
                f"invalid workspace manifest for '{run_id}': {exc}",
                code="workspace_error",
            ) from exc
        refs: list[ArtifactRef] = []
        for item in payload.get("files") or []:
            if not isinstance(item, dict) or item.get("kind") != "artifact":
                continue
            refs.append(
                ArtifactRef(
                    artifact_id=str(item["file_id"]),
                    relative_path=str(item["relative_path"]),
                    content_type=str(item["content_type"]),
                    size_bytes=int(item["size_bytes"]),
                    sha256=str(item["sha256"]),
                )
            )
        return refs

    def read_artifact(
        self,
        target: SDKMissionResult | MissionResult | str,
        artifact_id_or_path: str,
    ) -> ArtifactContent:
        """Read an authorized workspace artifact by artifact_id or relative_path with SHA-256."""

        run_id = _extract_run_id(target)
        refs = self.artifacts(run_id)
        needle = artifact_id_or_path.strip()
        matched: ArtifactRef | None = None
        for ref in refs:
            if needle in {ref.artifact_id, ref.relative_path, Path(ref.relative_path).name}:
                matched = ref
                break
        if matched is None:
            raise WorkspaceError(
                f"artifact '{artifact_id_or_path}' not found for run_id '{run_id}'",
                code="workspace_path_rejected",
            )
        root = self._workspace_root(run_id)
        rel = Path(matched.relative_path)
        if not rel.parts or rel.parts[0] != "artifacts":
            raise WorkspaceError(
                "artifact path is outside workspace artifacts directory",
                code="workspace_path_rejected",
            )
        artifact_path = contained_path(root, matched.relative_path)
        data = read_regular_file(
            artifact_path,
            max_bytes=self._settings.max_output_bytes,
        )
        digest = hashlib.sha256(data).hexdigest()
        verified = digest == matched.sha256 and len(data) == matched.size_bytes
        return ArtifactContent(ref=matched, content_bytes=data, verified_sha256=verified)

    def telemetry(
        self,
        target: SDKMissionResult | MissionResult | str,
        *,
        include_events: bool = True,
    ) -> RunTelemetry:
        """Read privacy-safe execution telemetry for a mission run."""

        run_id = _extract_run_id(target)
        return read_run_telemetry(run_id, self.traces_dir, include_events=include_events)

    def list_runs(self, *, limit: int = 50) -> list[str]:
        """List recent local run identifiers from the redacted traces directory."""

        if limit < 1:
            return []
        if not self.traces_dir.exists() or self.traces_dir.is_symlink():
            return []
        entries: list[tuple[float, str]] = []
        for path in self.traces_dir.iterdir():
            if path.is_symlink() or not path.is_file() or path.suffix != ".jsonl":
                continue
            run_id = path.stem
            if not RUN_ID_PATTERN.fullmatch(run_id):
                continue
            with contextlib.suppress(OSError):
                entries.append((path.stat().st_mtime, run_id))
        entries.sort(key=lambda item: item[0], reverse=True)
        return [run_id for _, run_id in entries[:limit]]


__all__ = [
    "ArtifactContent",
    "CapabilityReport",
    "CompletionAuthority",
    "RecoveryAction",
    "SDKMissionResult",
    "VirtualInsanity",
    "VirtualInsanityError",
]
