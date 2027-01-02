"""Autonomy modes, action risk, exclusions, redaction, and the human approval gate.

Risk uses labels that may come from an untrusted page, so classification is a heuristic.
It can only add friction: an unknown target always needs approval, and exclusions and the
base policy apply whatever the label says.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import re
import secrets
import threading
import time
import unicodedata
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from virtual_insanity.core.errors import AuthorizationError

if TYPE_CHECKING:
    from virtual_insanity.execution.policy import ExecutionPolicy

REDACTED = "[redacted]"


class AutonomyMode(StrEnum):
    """Ordered from most to least restrictive."""

    DRY_RUN = "dry_run"
    GUIDE = "guide"
    ASK_RISKY = "ask_risky"
    DRIVE = "drive"


class RiskLevel(StrEnum):
    READ = "read_navigation"
    REVERSIBLE = "reversible_local"
    EXTERNAL = "external_irreversible"
    CREDENTIAL = "credential_access"


class Outcome(StrEnum):
    EXECUTE = "execute"
    SIMULATE = "simulate"
    SUGGEST = "suggest"
    REQUIRE_APPROVAL = "require_approval"
    BLOCK = "block"


SENSITIVE_RISKS = frozenset({RiskLevel.EXTERNAL, RiskLevel.CREDENTIAL})
_MODE_ORDER = tuple(AutonomyMode)


def stricter_mode(first: AutonomyMode, second: AutonomyMode) -> AutonomyMode:
    return min(first, second, key=_MODE_ORDER.index)


# --- text matching ---------------------------------------------------------------------

# Friction, not a boundary: English and Spanish labels that usually cannot be undone.
_EXTERNAL_TEXT = """
send sending submit publish post pay payment purchase buy order checkout donate transfer
delete remove erase discard destroy reset uninstall unsubscribe confirm approve accept agree
authorize sign share invite reply forward tweet book reserve subscribe upload deploy merge
enviar envia publicar pagar pago comprar compra pedir transferir eliminar elimina borrar borra
quitar confirmar confirma aprobar aceptar autorizar firmar compartir invitar responder reenviar
reservar suscribir subir
"""
_CREDENTIAL_TEXT = """
password passwd passcode passphrase pin otp 2fa mfa cvv cvc ssn iban login signin logon
credential credentials token secret contrasena clave credenciales
"""
_EXTERNAL_WORDS = frozenset(_EXTERNAL_TEXT.split())
_CREDENTIAL_WORDS = frozenset(_CREDENTIAL_TEXT.split())
_CREDENTIAL_PHRASES = (
    "log in",
    "sign in",
    "one time code",
    "verification code",
    "security code",
    "card number",
    "credit card",
    "private key",
    "api key",
    "recovery phrase",
    "seed phrase",
    "iniciar sesion",
    "codigo de verificacion",
    "numero de tarjeta",
)


def normalize_text(value: str, *, split_camel: bool = True) -> str:
    """Casefold, strip accents and invisible characters, and reduce to spaced words."""

    if split_camel:
        value = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", value)
    decomposed = unicodedata.normalize("NFKD", value).casefold()
    visible = "".join(
        char for char in decomposed if unicodedata.category(char) not in {"Mn", "Cf", "Cc"}
    )
    return " ".join(re.findall(r"\w+", visible.replace("_", " ")))


# Unlike ``normalize_text``, a number keeps its sign and decimals: 40 is not part of 218.40.
_VALUE_TOKEN = re.compile(r"(?:(?<!\w)[-\u2212])?\d+(?:[.,]\d+)*|[^\W\d_]+")
UNSOURCED = "this value is not in the objective or on the screen"


def value_words(value: str) -> str:
    """Words and numbers of a value, spaced, so one value can be searched in another."""

    text = unicodedata.normalize("NFKD", value).casefold()
    text = "".join(char for char in text if unicodedata.category(char) not in {"Mn", "Cf"})
    return " ".join(_VALUE_TOKEN.findall(text)).replace("\u2212", "-")


def _contains_phrase(text: str, phrase: str) -> bool:
    return bool(phrase) and f" {phrase} " in f" {text} "


def is_sensitive_label(label: str, extra_terms: tuple[str, ...] = ()) -> bool:
    text = normalize_text(label)
    if not _CREDENTIAL_WORDS.isdisjoint(text.split()):
        return True
    phrases = (*_CREDENTIAL_PHRASES, *(normalize_text(term) for term in extra_terms))
    return any(_contains_phrase(text, phrase) for phrase in phrases)


# --- exclusions ------------------------------------------------------------------------


def normalize_domain(value: str) -> str:
    """Normalize one configured domain or observed host. Raises ValueError when malformed."""

    text = value.strip().lower().removeprefix("*.").rstrip(".")
    try:
        text = text.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise ValueError(f"invalid domain: {value!r}") from exc
    if not re.fullmatch(r"[a-z0-9_-]+(\.[a-z0-9_-]+)*", text):
        raise ValueError(f"invalid domain: {value!r}")
    return text


def domain_excluded(url_or_host: str, excluded: list[str]) -> bool:
    """Match a host or its subdomains. An unparseable target counts as excluded."""

    if not excluded:
        return False
    try:
        host = urlsplit(url_or_host).hostname if "://" in url_or_host else url_or_host
        name = normalize_domain(host or "")
    except ValueError:
        # Bracketed IPv6 literals and garbage cannot be compared with a domain rule.
        return True
    return any(name == item or name.endswith("." + item) for item in excluded)


def app_excluded(app: str, excluded: list[str]) -> bool:
    """Match whole words of the app name, or a glob when the rule contains ``*``."""

    for rule in excluded:
        if "*" in rule:
            if fnmatch.fnmatchcase(app.casefold(), rule.casefold()):
                return True
        # Systems report both "KeePassXC" and "keepassxc", so compare both spellings.
        elif any(
            _contains_phrase(
                normalize_text(app, split_camel=split), normalize_text(rule, split_camel=split)
            )
            for split in (True, False)
        ):
            return True
    return False


# --- redaction -------------------------------------------------------------------------

_SECRET_ASSIGNMENT = re.compile(
    r"(?i)\b(pass(?:word|wd|code|phrase)?|secret|token|api[_ -]?key|otp|cvv|pin|contraseña|clave)"
    r"(\s*[:=]\s*)(\"[^\"]*\"|'[^']*'|[^\s,;]+)"
)
_SECRET_KEY = re.compile(r"\bsk-[A-Za-z0-9_-]{4,}")


def redact_text(value: str) -> str:
    text = _SECRET_ASSIGNMENT.sub(lambda match: f"{match[1]}{match[2]}{REDACTED}", value)
    return _SECRET_KEY.sub(REDACTED, text)


def redact_value(value: Any, extra_terms: tuple[str, ...] = ()) -> Any:
    """Redact secret-like text, and any scalar stored under a sensitive key."""

    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, Mapping):
        return {
            key: REDACTED
            if isinstance(item, (str, int, float))
            and not isinstance(item, bool)
            and is_sensitive_label(str(key), extra_terms)
            else redact_value(item, extra_terms)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [redact_value(item, extra_terms) for item in value]
    return value


# --- classification --------------------------------------------------------------------


@dataclass(frozen=True)
class ActionTarget:
    """What an action touches, as resolved by the runtime rather than claimed by a model."""

    label: str = ""
    role: str = ""
    app: str | None = None
    window: str | None = None
    domain: str | None = None
    sensitive: bool = False
    is_link: bool = False
    bounds: tuple[int, int, int, int] | None = None


@dataclass(frozen=True)
class ActionDescriptor:
    """One exact action with its risk. ``digest`` binds approvals to it."""

    tool_id: str
    arguments: dict[str, Any]
    risk: RiskLevel
    mutates: bool
    target: ActionTarget | None = None
    reason: str = ""
    # Text entry only. False until the session finds where the text comes from.
    has_source: bool | None = None

    @property
    def digest(self) -> str:
        target = None if self.target is None else vars(self.target)
        raw = json.dumps(
            [self.tool_id, self.arguments, self.risk.value, target, self.has_source],
            sort_keys=True,
            default=str,
        )
        return hashlib.sha256(raw.encode()).hexdigest()

    def public_arguments(self, policy: ExecutionPolicy) -> dict[str, Any]:
        """Arguments safe to show or store. Text for a sensitive field is always hidden."""

        terms = tuple(policy.sensitive_field_patterns)
        arguments = dict(self.arguments)
        if self.risk is RiskLevel.CREDENTIAL and "text" in arguments:
            arguments["text"] = REDACTED
        if policy.redact_sensitive_fields:
            arguments = redact_value(arguments, terms)
        return arguments


class ActionKind(StrEnum):
    OBSERVE = "observe"
    NAVIGATE = "navigate"
    LOCAL = "local"
    ACTIVATE = "activate"  # click or press: consequence depends on the target
    ENTER_TEXT = "enter_text"
    EXTERNAL = "external"


def classify_action(
    tool_id: str,
    arguments: dict[str, Any],
    kind: ActionKind,
    target: ActionTarget | None = None,
    *,
    sensitive_terms: tuple[str, ...] = (),
) -> ActionDescriptor:
    """Assign a risk level. Anything not understood is treated as irreversible."""

    def result(risk: RiskLevel, reason: str, *, mutates: bool = True) -> ActionDescriptor:
        has_source = False if kind is ActionKind.ENTER_TEXT else None
        return ActionDescriptor(tool_id, dict(arguments), risk, mutates, target, reason, has_source)

    if kind is ActionKind.OBSERVE:
        return result(RiskLevel.READ, "observation", mutates=False)
    if kind is ActionKind.EXTERNAL:
        return result(RiskLevel.EXTERNAL, "external side effect")
    if kind is ActionKind.LOCAL:
        return result(RiskLevel.REVERSIBLE, "local change")
    if kind is ActionKind.NAVIGATE and target is None:
        return result(RiskLevel.READ, "navigation")
    if target is None:
        return result(RiskLevel.EXTERNAL, "target could not be identified")
    if target.sensitive or is_sensitive_label(target.label, sensitive_terms):
        return result(RiskLevel.CREDENTIAL, "credential or login target")
    if not _EXTERNAL_WORDS.isdisjoint(normalize_text(target.label).split()):
        return result(RiskLevel.EXTERNAL, "label suggests an irreversible action")
    if kind is ActionKind.ENTER_TEXT:
        if any(char in str(arguments.get("text") or "") for char in "\r\n"):
            return result(RiskLevel.EXTERNAL, "text contains a line break that may submit")
        return result(RiskLevel.REVERSIBLE, "text entry")
    if kind is ActionKind.NAVIGATE or target.is_link:
        return result(RiskLevel.READ, "navigation")
    if not normalize_text(target.label):
        return result(RiskLevel.EXTERNAL, "control has no readable label")
    return result(RiskLevel.REVERSIBLE, "labelled control")


_REGISTRY_KINDS = {
    "browser_navigate": ActionKind.NAVIGATE,
    "browser_back": ActionKind.NAVIGATE,
    "browser_click": ActionKind.ACTIVATE,
    "browser_download": ActionKind.LOCAL,
    "web_download": ActionKind.LOCAL,
}


def registry_action_kind(tool_id: str, permission: str) -> ActionKind:
    """Kind for a registered tool. ``permission`` is the registry's, never the model's."""

    if permission == "external_side_effect":
        return ActionKind.EXTERNAL
    # Write and isolated-desktop tools change only this mission's workspace or container.
    default = ActionKind.OBSERVE if permission == "read_only" else ActionKind.LOCAL
    return _REGISTRY_KINDS.get(tool_id, default)


# --- decisions -------------------------------------------------------------------------


@dataclass(frozen=True)
class Decision:
    outcome: Outcome
    reason: str
    code: str | None = None


def exclusion_reason(target: ActionTarget | None, policy: ExecutionPolicy) -> Decision | None:
    if target is None:
        return None
    if target.app is not None and app_excluded(target.app, policy.excluded_apps):
        return Decision(Outcome.BLOCK, "application is excluded by policy", "excluded_app")
    if target.domain is not None and domain_excluded(target.domain, policy.excluded_domains):
        return Decision(Outcome.BLOCK, "domain is excluded by policy", "excluded_domain")
    return None


def decide(
    action: ActionDescriptor,
    policy: ExecutionPolicy,
    mode: AutonomyMode,
    *,
    approved: bool = False,
) -> Decision:
    """Decide one action. Exclusions win over every mode and over human approval."""

    blocked = exclusion_reason(action.target, policy)
    if blocked is not None:
        return blocked
    if mode is AutonomyMode.DRY_RUN:
        return Decision(Outcome.SIMULATE, "dry_run records actions without running them")
    if mode is AutonomyMode.GUIDE:
        if action.mutates:
            return Decision(Outcome.SUGGEST, "guide suggests actions without running them")
        return Decision(Outcome.EXECUTE, "observation")
    unsourced = action.has_source is False
    if action.risk not in SENSITIVE_RISKS and not unsourced:
        return Decision(Outcome.EXECUTE, action.reason)
    if mode is AutonomyMode.ASK_RISKY:
        if approved:
            return Decision(Outcome.EXECUTE, "approved by the operator")
        code = "unsourced_value" if unsourced else "approval_required"
        return Decision(Outcome.REQUIRE_APPROVAL, action.reason, code)
    if unsourced:
        # Nobody is there to ask, and a general permission says nothing about this value.
        return Decision(Outcome.BLOCK, UNSOURCED, "unsourced_value")
    allowed = (
        policy.allow_credential_access
        if action.risk is RiskLevel.CREDENTIAL
        else policy.allow_external_side_effects
    )
    if allowed:
        return Decision(Outcome.EXECUTE, "authorized by policy")
    return Decision(
        Outcome.BLOCK, f"{action.risk.value} is blocked by policy in drive", "autonomy_restricted"
    )


@dataclass(frozen=True)
class ActionPermit:
    """Proof that one exact action was authorized. Adapters require it to act."""

    digest: str
    mode: AutonomyMode
    risk: RiskLevel
    approved: bool


def issue_permit(
    action: ActionDescriptor,
    policy: ExecutionPolicy,
    mode: AutonomyMode,
    *,
    approved: bool = False,
) -> ActionPermit:
    decision = decide(action, policy, mode, approved=approved)
    if decision.outcome is not Outcome.EXECUTE:
        raise AuthorizationError(decision.reason, code=decision.code or "autonomy_restricted")
    return ActionPermit(action.digest, mode, action.risk, approved)


# --- approvals -------------------------------------------------------------------------


class ApprovalDecision(StrEnum):
    ACCEPT = "accept"
    DECLINE = "decline"
    CANCEL = "cancel"


class ApprovalState(StrEnum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    DECLINED = "declined"
    CANCELED = "canceled"
    EXPIRED = "expired"
    CONSUMED = "consumed"


_NEXT_STATE = {
    ApprovalDecision.ACCEPT: ApprovalState.ACCEPTED,
    ApprovalDecision.DECLINE: ApprovalState.DECLINED,
    ApprovalDecision.CANCEL: ApprovalState.CANCELED,
}


@dataclass
class ApprovalRequest:
    approval_id: str
    digest: str
    expires_at: float
    state: ApprovalState = ApprovalState.PENDING


@dataclass
class ApprovalGate:
    """Single pending approval, resolved only by an operator call.

    No tool, observation, or model argument reaches ``resolve``. The random id is sent to
    the operator and never to the model. An approval covers one digest and one use.
    """

    ttl_seconds: float = 300.0
    clock: Callable[[], float] = time.monotonic
    _current: ApprovalRequest | None = None
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def request(self, action: ActionDescriptor) -> ApprovalRequest:
        with self._lock:
            if self._current is not None and self._current.state is ApprovalState.PENDING:
                raise AuthorizationError("an approval is already pending", code="approval_invalid")
            self._current = ApprovalRequest(
                approval_id=secrets.token_urlsafe(18),
                digest=action.digest,
                expires_at=self.clock() + self.ttl_seconds,
            )
            return self._current

    def resolve(self, approval_id: str, decision: ApprovalDecision) -> ApprovalState:
        decision = ApprovalDecision(decision)
        with self._lock:
            current = self._current
            if current is None or not secrets.compare_digest(
                current.approval_id.encode(), approval_id.encode()
            ):
                raise AuthorizationError("unknown approval", code="approval_invalid")
            if current.state is not ApprovalState.PENDING:
                raise AuthorizationError(
                    f"approval is already {current.state.value}", code="approval_invalid"
                )
            if self.clock() >= current.expires_at and decision is ApprovalDecision.ACCEPT:
                current.state = ApprovalState.EXPIRED
            else:
                current.state = _NEXT_STATE[decision]
            return current.state

    def consume(self, action: ActionDescriptor) -> bool:
        """Spend an accepted approval if it is for exactly this action."""

        with self._lock:
            current = self._current
            if current is None or current.state is not ApprovalState.ACCEPTED:
                return False
            current.state = ApprovalState.CONSUMED
            return secrets.compare_digest(current.digest, action.digest)
