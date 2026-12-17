"""Security boundary tests for desktop artifact import/export transfer."""

from __future__ import annotations

import pytest

from virtual_insanity.core.contracts import ActionRequest, ExecutionMode, PermissionClass
from virtual_insanity.core.errors import AuthorizationError, ToolError
from virtual_insanity.desktop.transfer import (
    MAX_TRANSFER_BYTES,
    validate_transfer_bytes,
    validate_transfer_name,
)
from virtual_insanity.execution.policy import authorize_action, load_policy


@pytest.mark.security
@pytest.mark.parametrize(
    "bad_name",
    [
        "../escape.txt",
        "/etc/passwd",
        "subdir/file.txt",
        ".hidden.txt",
        "payload.sh",
        "script.py",
        "binary.exe",
        "name\x00.txt",
        "bad name with spaces.txt",
    ],
)
def test_transfer_rejects_traversal_and_disallowed_extensions(bad_name: str) -> None:
    with pytest.raises(ToolError) as exc_info:
        validate_transfer_name(bad_name)
    assert exc_info.value.code == "workspace_path_rejected"


@pytest.mark.security
def test_transfer_enforces_nonempty_and_size_bounds() -> None:
    with pytest.raises(ToolError) as empty_exc:
        validate_transfer_bytes(b"")
    assert empty_exc.value.code == "empty_artifact"

    with pytest.raises(ToolError) as big_exc:
        validate_transfer_bytes(b"a" * (MAX_TRANSFER_BYTES + 1))
    assert big_exc.value.code == "workspace_limit"

    digest = validate_transfer_bytes(b"valid report\n")
    assert len(digest) == 64


@pytest.mark.security
def test_desktop_transfer_requires_explicit_mission_and_policy_opt_in() -> None:
    policy = load_policy()
    import_action = ActionRequest(
        action_id="act-0001",
        modality=ExecutionMode.VISUAL,
        tool_id="desktop_import_file",
        arguments={"file_id": "in-001", "target_name": "summary.txt"},
        permission=PermissionClass.DESKTOP_INTERACTION,
    )
    export_action = ActionRequest(
        action_id="act-0002",
        modality=ExecutionMode.VISUAL,
        tool_id="desktop_export_file",
        arguments={"source_name": "mission-report.txt"},
        permission=PermissionClass.WRITE,
    )
    # Blocked when mission does not opt in to desktop_transfer
    with pytest.raises(AuthorizationError, match="desktop artifact transfer"):
        authorize_action(
            import_action,
            policy,
            enabled_modalities={ExecutionMode.VISUAL},
            desktop_interaction_enabled=True,
            desktop_transfer_enabled=False,
        )
    # Blocked when policy disables allow_desktop_transfer
    locked = policy.model_copy(update={"allow_desktop_transfer": False})
    with pytest.raises(AuthorizationError, match="desktop artifact transfer"):
        authorize_action(
            import_action,
            locked,
            enabled_modalities={ExecutionMode.VISUAL},
            desktop_interaction_enabled=True,
            desktop_transfer_enabled=True,
        )
    # Export also requires workspace_write
    with pytest.raises(AuthorizationError, match="write permission"):
        authorize_action(
            export_action,
            policy,
            workspace_write=False,
            enabled_modalities={ExecutionMode.VISUAL},
            desktop_interaction_enabled=True,
            desktop_transfer_enabled=True,
        )
    # Succeeds only when both mission and policy authorize it
    authorize_action(
        import_action,
        policy,
        enabled_modalities={ExecutionMode.VISUAL},
        desktop_interaction_enabled=True,
        desktop_transfer_enabled=True,
    )
    authorize_action(
        export_action,
        policy,
        workspace_write=True,
        enabled_modalities={ExecutionMode.VISUAL},
        desktop_interaction_enabled=True,
        desktop_transfer_enabled=True,
    )
