"""Virtual Insanity: local-first hybrid computer-use engine and restricted experimental SDK."""

__version__ = "0.6.0a1"

from virtual_insanity.core.capabilities import CapabilityManifest, CapabilityState
from virtual_insanity.core.contracts import (
    AnswerAcceptance,
    ArtifactRef,
    ExecutionMode,
    FinishDisposition,
    MissionError,
    MissionRequest,
    MissionResult,
    OutputContract,
    TerminalStatus,
    VerificationStatus,
)
from virtual_insanity.core.errors import (
    AuthorizationError,
    BudgetExceededError,
    ConfigurationError,
    MissionValidationError,
    ProviderError,
    TraceStorageError,
    UnsupportedExecutionError,
    VirtualInsanityError,
    WorkspaceError,
)
from virtual_insanity.core.live_session import (
    LiveEvent,
    LiveEventType,
    LiveResult,
    ScreenCheck,
    SessionState,
)
from virtual_insanity.execution.autonomy import ApprovalState, AutonomyMode
from virtual_insanity.sdk.client import (
    ArtifactContent,
    CapabilityReport,
    CompletionAuthority,
    RecoveryAction,
    SDKMissionResult,
    VirtualInsanity,
)
from virtual_insanity.sdk.live import LiveSessionHandle
from virtual_insanity.sdk.profiles import SDKProfileName, SDKProfileSpec
from virtual_insanity.sdk.telemetry import ResourceUsage, RunTelemetry, ToolCallSummary

__all__ = [
    "AnswerAcceptance",
    "ApprovalState",
    "ArtifactContent",
    "ArtifactRef",
    "AuthorizationError",
    "AutonomyMode",
    "BudgetExceededError",
    "CapabilityManifest",
    "CapabilityReport",
    "CapabilityState",
    "CompletionAuthority",
    "ConfigurationError",
    "ExecutionMode",
    "FinishDisposition",
    "LiveEvent",
    "LiveEventType",
    "LiveResult",
    "LiveSessionHandle",
    "MissionError",
    "MissionRequest",
    "MissionResult",
    "MissionValidationError",
    "OutputContract",
    "ProviderError",
    "RecoveryAction",
    "ResourceUsage",
    "RunTelemetry",
    "SDKMissionResult",
    "SDKProfileName",
    "SDKProfileSpec",
    "ScreenCheck",
    "SessionState",
    "TerminalStatus",
    "ToolCallSummary",
    "TraceStorageError",
    "UnsupportedExecutionError",
    "VerificationStatus",
    "VirtualInsanity",
    "VirtualInsanityError",
    "WorkspaceError",
    "__version__",
]
