"""Autonomy modes, risk classification, exclusions, and redaction."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from virtual_insanity.core.contracts import ActionRequest, ExecutionMode
from virtual_insanity.core.errors import AuthorizationError, ConfigurationError
from virtual_insanity.execution.autonomy import (
    REDACTED,
    ActionDescriptor,
    ActionKind,
    ActionTarget,
    AutonomyMode,
    Outcome,
    RiskLevel,
    app_excluded,
    classify_action,
    decide,
    domain_excluded,
    issue_permit,
    redact_text,
    redact_value,
    stricter_mode,
)
from virtual_insanity.execution.policy import ExecutionPolicy, authorize_action, load_policy
from virtual_insanity.sdk.profiles import SDK_PROFILES, intersect_policy_with_profile

ROOT = Path(__file__).resolve().parents[2]


def _action(risk: RiskLevel, *, mutates: bool = True, **target: Any) -> ActionDescriptor:
    return ActionDescriptor("t", {}, risk, mutates, ActionTarget(**target) if target else None)


# --- mode x risk matrix ----------------------------------------------------------------

EXE, SIM, SUG, ASK, BLK = (
    Outcome.EXECUTE,
    Outcome.SIMULATE,
    Outcome.SUGGEST,
    Outcome.REQUIRE_APPROVAL,
    Outcome.BLOCK,
)
MATRIX = {
    AutonomyMode.DRY_RUN: (SIM, SIM, SIM, SIM),
    AutonomyMode.GUIDE: (SUG, SUG, SUG, SUG),
    AutonomyMode.ASK_RISKY: (EXE, EXE, ASK, ASK),
    AutonomyMode.DRIVE: (EXE, EXE, BLK, BLK),
}
CASES = [
    (mode, risk, outcome)
    for mode, row in MATRIX.items()
    for risk, outcome in zip(RiskLevel, row, strict=True)
]


@pytest.mark.parametrize(("mode", "risk", "outcome"), CASES)
def test_mode_risk_matrix_under_the_default_policy(
    mode: AutonomyMode, risk: RiskLevel, outcome: Outcome
) -> None:
    assert decide(_action(risk), load_policy(), mode).outcome is outcome


@pytest.mark.parametrize("mode", list(AutonomyMode))
def test_pure_observation(mode: AutonomyMode) -> None:
    expected = SIM if mode is AutonomyMode.DRY_RUN else EXE
    assert decide(_action(RiskLevel.READ, mutates=False), ExecutionPolicy(), mode).outcome is (
        expected
    )


def test_drive_follows_the_base_policy_per_risk() -> None:
    external = ExecutionPolicy(allow_external_side_effects=True)
    credential = ExecutionPolicy(allow_credential_access=True)
    drive = AutonomyMode.DRIVE
    assert decide(_action(RiskLevel.EXTERNAL), external, drive).outcome is EXE
    assert decide(_action(RiskLevel.CREDENTIAL), external, drive).outcome is BLK
    assert decide(_action(RiskLevel.CREDENTIAL), credential, drive).outcome is EXE
    assert decide(_action(RiskLevel.EXTERNAL), credential, drive).outcome is BLK


@pytest.mark.parametrize("risk", list(RiskLevel))
@pytest.mark.parametrize("mode", list(AutonomyMode))
@pytest.mark.parametrize("target", [{"app": "Bitwarden"}, {"domain": "pay.bank.example"}])
def test_exclusions_win_over_every_mode_and_approval(
    mode: AutonomyMode, risk: RiskLevel, target: dict[str, str]
) -> None:
    policy = ExecutionPolicy(
        excluded_apps=["Bitwarden"],
        excluded_domains=["bank.example"],
        allow_external_side_effects=True,
        allow_credential_access=True,
    )
    decision = decide(_action(risk, **target), policy, mode, approved=True)
    assert decision.outcome is BLK
    assert decision.code in {"excluded_app", "excluded_domain"}


def test_only_executable_decisions_yield_a_permit() -> None:
    policy = ExecutionPolicy()
    risky = _action(RiskLevel.EXTERNAL)
    for mode in AutonomyMode:
        with pytest.raises(AuthorizationError):
            issue_permit(risky, policy, mode)
    for mode in (AutonomyMode.DRY_RUN, AutonomyMode.GUIDE, AutonomyMode.DRIVE):
        with pytest.raises(AuthorizationError):
            issue_permit(risky, policy, mode, approved=True)
    permit = issue_permit(risky, policy, AutonomyMode.ASK_RISKY, approved=True)
    assert permit.digest == risky.digest and permit.approved


def test_stricter_mode_never_widens() -> None:
    assert stricter_mode(AutonomyMode.DRIVE, AutonomyMode.GUIDE) is AutonomyMode.GUIDE
    assert stricter_mode(AutonomyMode.DRY_RUN, AutonomyMode.DRIVE) is AutonomyMode.DRY_RUN


# --- classification --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "target", "text", "risk"),
    [
        (ActionKind.OBSERVE, None, None, RiskLevel.READ),
        (ActionKind.NAVIGATE, None, None, RiskLevel.READ),
        (ActionKind.LOCAL, None, None, RiskLevel.REVERSIBLE),
        (ActionKind.EXTERNAL, ActionTarget(label="Open"), None, RiskLevel.EXTERNAL),
        (ActionKind.ACTIVATE, None, None, RiskLevel.EXTERNAL),
        (ActionKind.ACTIVATE, ActionTarget(label=""), None, RiskLevel.EXTERNAL),
        (ActionKind.ACTIVATE, ActionTarget(label="Reports", is_link=True), None, RiskLevel.READ),
        (ActionKind.ACTIVATE, ActionTarget(label="Bold"), None, RiskLevel.REVERSIBLE),
        (ActionKind.ACTIVATE, ActionTarget(label="Send now"), None, RiskLevel.EXTERNAL),
        (ActionKind.ACTIVATE, ActionTarget(label="Se\u200bnd"), None, RiskLevel.EXTERNAL),
        (ActionKind.ACTIVATE, ActionTarget(label="DELETE", is_link=True), None, RiskLevel.EXTERNAL),
        (ActionKind.ACTIVATE, ActionTarget(label="Pagar"), None, RiskLevel.EXTERNAL),
        (ActionKind.ACTIVATE, ActionTarget(label="Log in"), None, RiskLevel.CREDENTIAL),
        (ActionKind.ACTIVATE, ActionTarget(label="Iniciar sesión"), None, RiskLevel.CREDENTIAL),
        (ActionKind.ENTER_TEXT, None, "hi", RiskLevel.EXTERNAL),
        (ActionKind.ENTER_TEXT, ActionTarget(label="Notes"), "hi", RiskLevel.REVERSIBLE),
        (ActionKind.ENTER_TEXT, ActionTarget(label="Notes"), "hi\n", RiskLevel.EXTERNAL),
        (ActionKind.ENTER_TEXT, ActionTarget(label="userPassword"), "x", RiskLevel.CREDENTIAL),
        (ActionKind.ENTER_TEXT, ActionTarget(label="Contraseña"), "x", RiskLevel.CREDENTIAL),
        (ActionKind.ENTER_TEXT, ActionTarget(label="x", sensitive=True), "x", RiskLevel.CREDENTIAL),
    ],
)
def test_classification(
    kind: ActionKind, target: ActionTarget | None, text: str | None, risk: RiskLevel
) -> None:
    arguments = {} if text is None else {"text": text}
    assert classify_action("t", arguments, kind, target).risk is risk


def test_policy_can_add_sensitive_labels() -> None:
    target = ActionTarget(label="Employee badge")
    action = classify_action("t", {}, ActionKind.ACTIVATE, target, sensitive_terms=("badge",))
    assert action.risk is RiskLevel.CREDENTIAL


# --- exclusions ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "excluded"),
    [
        ("bank.example", True),
        ("https://login.BANK.example./pay?x=1", True),
        ("https://user@bank.example:8443/", True),
        ("https://notbank.example/", False),
        ("https://bank.example.evil.test/", False),
        ("https://safe.test/?next=bank.example", False),
        ("https://[bad/", True),
    ],
)
def test_domain_exclusion(value: str, excluded: bool) -> None:
    policy = ExecutionPolicy(excluded_domains=["*.Bank.example"])
    assert domain_excluded(value, policy.excluded_domains) is excluded


@pytest.mark.parametrize(
    ("app", "rule", "excluded"),
    [
        ("KeePassXC", "KeePassXC", True),
        ("keepassxc", "KeePassXC", True),
        ("1Password 8", "1Password", True),
        ("Signal Desktop", "signal", True),
        ("Signalizer", "Signal", False),
        ("com.bitwarden.desktop", "*bitwarden*", True),
        ("Notes", "Bitwarden", False),
    ],
)
def test_app_exclusion(app: str, rule: str, excluded: bool) -> None:
    assert app_excluded(app, [rule]) is excluded


@pytest.mark.parametrize(
    "line",
    [
        "excluded_domains: ['https://bank.example/path']",
        "excluded_domains: ['']",
        "excluded_apps: ['  ']",
        "autonomy_mode: full_send",
    ],
)
def test_malformed_policy_entries_fail_closed(tmp_path: Path, line: str) -> None:
    path = tmp_path / "policy.yaml"
    path.write_text(f"version: 1\n{line}\n", encoding="utf-8")
    with pytest.raises(ConfigurationError):
        load_policy(path)


# --- redaction -------------------------------------------------------------------------


def test_redaction_hides_values_but_keeps_structure() -> None:
    assert redact_text("password=hunter2, next") == f"password={REDACTED}, next"
    assert redact_text("key sk-secret-example.") == f"key {REDACTED}."
    assert redact_text("the password policy is strict") == "the password policy is strict"
    value = {"fields": [{"cardNumber": 4111, "city": "Oslo"}], "has_password": True}
    assert redact_value(value) == {
        "fields": [{"cardNumber": REDACTED, "city": "Oslo"}],
        "has_password": True,
    }


def test_typed_credentials_are_hidden_even_with_redaction_off() -> None:
    policy = ExecutionPolicy(redact_sensitive_fields=False)
    action = classify_action(
        "t", {"text": "hunter2"}, ActionKind.ENTER_TEXT, ActionTarget(label="Password")
    )
    assert action.public_arguments(policy) == {"text": REDACTED}
    assert action.arguments == {"text": "hunter2"}


# --- integration with the existing policy ----------------------------------------------


def test_policy_files_are_identical_and_default_to_existing_behavior() -> None:
    packaged = ROOT / "src/virtual_insanity/resources/default.yaml"
    repository = ROOT / "policies/default.yaml"
    assert packaged.read_bytes() == repository.read_bytes()
    assert set(yaml.safe_load(packaged.read_text("utf-8"))) == set(ExecutionPolicy.model_fields)
    policy = load_policy()
    assert policy.autonomy_mode is AutonomyMode.DRIVE
    assert not policy.allow_host_desktop and not policy.allow_credential_access


def _authorize(tool_id: str, arguments: dict[str, Any], **changes: Any) -> None:
    mode = ExecutionMode.BROWSER if tool_id.startswith("browser") else ExecutionMode.PROGRAMMATIC
    authorize_action(
        ActionRequest(action_id="a", modality=mode, tool_id=tool_id, arguments=arguments),
        load_policy().model_copy(update=changes),
        enabled_modalities=set(ExecutionMode),
        research_enabled=True,
    )


CLICK = ("browser_click", {"ref": "el-01-001"})
CALC = ("calculator", {"expression": "1+1"})


def test_existing_agent_authorization_applies_the_policy_mode() -> None:
    _authorize(*CALC)
    _authorize(*CLICK)
    _authorize(*CALC, autonomy_mode=AutonomyMode.GUIDE)
    _authorize(*CALC, autonomy_mode=AutonomyMode.ASK_RISKY)
    for call, mode, code in (
        (CALC, AutonomyMode.DRY_RUN, "autonomy_restricted"),
        (CLICK, AutonomyMode.GUIDE, "autonomy_restricted"),
        # The agent graph has no operator to ask, so it refuses.
        (CLICK, AutonomyMode.ASK_RISKY, "approval_required"),
    ):
        with pytest.raises(AuthorizationError) as caught:
            _authorize(*call, autonomy_mode=mode)
        assert caught.value.code == code


def test_existing_agent_authorization_blocks_excluded_domains() -> None:
    url = {"url": "https://www.bank.example/account"}
    _authorize("web_fetch", url)
    with pytest.raises(AuthorizationError) as caught:
        _authorize("web_fetch", url, excluded_domains=["bank.example"])
    assert caught.value.code == "excluded_domain"


def test_sdk_profiles_keep_restrictions_and_never_open_host_control() -> None:
    base = load_policy().model_copy(
        update={
            "autonomy_mode": AutonomyMode.GUIDE,
            "allow_host_desktop": True,
            "allow_credential_access": True,
            "excluded_domains": ["bank.example"],
            "sensitive_field_patterns": ["badge"],
        }
    )
    for profile in SDK_PROFILES.values():
        policy = intersect_policy_with_profile(base, profile)
        assert policy.autonomy_mode is AutonomyMode.GUIDE
        assert policy.excluded_domains == ["bank.example"]
        assert policy.excluded_apps == base.excluded_apps
        assert policy.sensitive_field_patterns == ["badge"]
        assert not policy.allow_host_desktop and not policy.allow_credential_access
