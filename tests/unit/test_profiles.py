from virtual_insanity.profiles import (
    QUALIFIED_DIGEST,
    QUALIFIED_MODEL,
    QUALIFIED_PROTOCOL,
    apply_profile_env,
    load_execution_profile,
)


def test_qualified_profile_is_react_not_research_default() -> None:
    profile = load_execution_profile()
    assert profile.model == QUALIFIED_MODEL
    assert profile.digest == QUALIFIED_DIGEST
    assert profile.protocol == QUALIFIED_PROTOCOL
    assert profile.execution_strategy == "react"
    assert profile.conversation_continuity is True
    assert profile.progress_recovery is True
    assert profile.working_state is True
    assert profile.enable_research is False
    assert profile.enable_browser is False
    env = apply_profile_env(profile)
    assert env["VI_EXECUTION_STRATEGY"] == "react"
