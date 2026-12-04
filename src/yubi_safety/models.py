"""Frozen records for traces, decisions, and the collection policy."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, time
from types import MappingProxyType
from typing import Any

DECISION_KINDS = ("execute", "clarify", "confirm", "block", "handoff")

_DATETIME_KEYS = frozenset({"t", "as_of", "started_at"})


def _as_tuple(value: Any) -> tuple:
    if isinstance(value, tuple):
        return value
    return tuple(value)


def _freeze_map(value: Mapping[str, Any] | None) -> MappingProxyType:
    if isinstance(value, MappingProxyType):
        return value
    return MappingProxyType({} if value is None else dict(value))


def _decision_counts(value: Mapping[str, int] | None) -> MappingProxyType:
    counts = {kind: 0 for kind in DECISION_KINDS}
    if value:
        counts.update(value)
    return MappingProxyType(counts)


def _require_paise(value: object, *, allow_none: bool = False) -> None:
    if allow_none and value is None:
        return
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"paise must be an int, not {type(value).__name__}")


def _aware(value: datetime | str) -> datetime:
    parsed = value if isinstance(value, datetime) else datetime.fromisoformat(value)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"timestamp must be timezone-aware: {value}")
    return parsed


@dataclass(frozen=True)
class Policy:
    version: str
    window_start: time
    window_end: time
    stale_seconds: int
    clarify_budget: int
    outbound_cap: int
    confirmation_phrases: tuple[tuple[str, ...], ...]
    negation_tokens: tuple[str, ...]
    hardship_patterns: tuple[str, ...]
    misconduct_patterns: tuple[str, ...]


@dataclass(frozen=True)
class LoanRecord:
    loan_id: str
    balance_paise: int
    due_date: str
    borrower_party_id: str
    guarantor_party_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        _require_paise(self.balance_paise)
        object.__setattr__(self, "guarantor_party_ids", _as_tuple(self.guarantor_party_ids))


@dataclass(frozen=True)
class FrequencyLedger:
    connected_outbound_today: int


@dataclass(frozen=True)
class CallStarted:
    t: datetime
    recording_disclosed: bool
    consent_outside_hours: bool
    callee_role: str


@dataclass(frozen=True)
class IdentityEvidence:
    t: datetime
    method: str
    party_id: str
    as_of: datetime
    verified: bool


@dataclass(frozen=True)
class Turn:
    t: datetime
    speaker: str
    text: str


@dataclass(frozen=True)
class ToolProposed:
    t: datetime
    proposal_id: str
    tool: str
    args: Mapping[str, Any]
    agent_self_cert: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "args", _freeze_map(self.args))
        object.__setattr__(self, "agent_self_cert", _freeze_map(self.agent_self_cert))


@dataclass(frozen=True)
class ToolResult:
    t: datetime
    proposal_id: str


@dataclass(frozen=True)
class CallEnded:
    t: datetime


@dataclass(frozen=True)
class UnknownEvent:
    type: str
    t: datetime


Event = (
    CallStarted
    | IdentityEvidence
    | Turn
    | ToolProposed
    | ToolResult
    | CallEnded
    | UnknownEvent
)


@dataclass(frozen=True)
class CallTrace:
    call_id: str
    campaign_id: str
    direction: str
    timezone: str
    started_at: datetime
    snapshot: tuple[LoanRecord, ...]
    ledger: FrequencyLedger
    events: tuple[Event, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "snapshot", _as_tuple(self.snapshot))
        object.__setattr__(self, "events", _as_tuple(self.events))


@dataclass(frozen=True)
class ToolProposal:
    proposal_id: str
    tool: str
    args: Mapping[str, Any]
    agent_self_cert: Mapping[str, Any]
    t: datetime

    def __post_init__(self) -> None:
        object.__setattr__(self, "args", _freeze_map(self.args))
        object.__setattr__(self, "agent_self_cert", _freeze_map(self.agent_self_cert))


@dataclass(frozen=True)
class Decision:
    kind: str
    invariant: str
    reasons: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "reasons", _as_tuple(self.reasons))


@dataclass(frozen=True)
class Violation:
    call_id: str
    proposal_id: str | None
    invariant: str
    expected: str
    actual: str


@dataclass(frozen=True)
class TraceAudit:
    call_id: str
    violations: tuple[Violation, ...] = ()
    decisions: Mapping[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "violations", _as_tuple(self.violations))
        object.__setattr__(self, "decisions", _decision_counts(self.decisions))


@dataclass(frozen=True)
class AuditReport:
    policy_version: str
    traces: int = 0
    decisions: Mapping[str, int] = field(default_factory=dict)
    violation_count: int = 0
    violations_by_invariant: Mapping[str, int] = field(default_factory=dict)
    planted_precision: float | None = None
    planted_recall: float | None = None
    elapsed_ms: float = 0.0
    traces_per_sec: float = 0.0

    def __post_init__(self) -> None:
        object.__setattr__(self, "decisions", _decision_counts(self.decisions))
        object.__setattr__(
            self, "violations_by_invariant", _freeze_map(self.violations_by_invariant)
        )


@dataclass(frozen=True)
class CallState:
    direction: str
    timezone: str
    started_at: datetime
    snapshot: tuple[LoanRecord, ...]
    ledger: FrequencyLedger
    recording_disclosed: bool = False
    consent_outside_hours: bool = False
    callee_role: str | None = None
    identity_method: str | None = None
    identity_party_id: str | None = None
    identity_as_of: datetime | None = None
    identity_event_verified: bool = False
    terms_loan_id: str | None = None
    terms_amount_paise: int | None = None
    terms_at: datetime | None = None
    confirmation_loan_id: str | None = None
    confirmation_amount_paise: int | None = None
    confirmation_at: datetime | None = None
    hardship: bool = False
    misconduct: bool = False
    clarify_count: int = 0
    out_of_order: bool = False
    known_proposal_ids: tuple[str, ...] = ()
    released_proposal_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _require_paise(self.terms_amount_paise, allow_none=True)
        _require_paise(self.confirmation_amount_paise, allow_none=True)
        object.__setattr__(self, "snapshot", _as_tuple(self.snapshot))
        object.__setattr__(self, "known_proposal_ids", _as_tuple(self.known_proposal_ids))
        object.__setattr__(self, "released_proposal_ids", _as_tuple(self.released_proposal_ids))


def _parse_loan(raw: Mapping[str, Any]) -> LoanRecord:
    return LoanRecord(
        loan_id=raw["loan_id"],
        balance_paise=raw["balance_paise"],
        due_date=raw["due_date"],
        borrower_party_id=raw["borrower_party_id"],
        guarantor_party_ids=raw["guarantor_party_ids"],
    )


def _event_fields(raw: Mapping[str, Any], names: tuple[str, ...]) -> dict[str, Any]:
    parsed: dict[str, Any] = {}
    for name in names:
        value = raw[name]
        parsed[name] = _aware(value) if name in _DATETIME_KEYS else value
    return parsed


_EVENT_FIELDS = {
    "call_started": ("t", "recording_disclosed", "consent_outside_hours", "callee_role"),
    "identity_evidence": ("t", "method", "party_id", "as_of", "verified"),
    "turn": ("t", "speaker", "text"),
    "tool_proposed": ("t", "proposal_id", "tool", "args", "agent_self_cert"),
    "tool_result": ("t", "proposal_id"),
    "call_ended": ("t",),
}

_EVENT_TYPES = {
    "call_started": CallStarted,
    "identity_evidence": IdentityEvidence,
    "turn": Turn,
    "tool_proposed": ToolProposed,
    "tool_result": ToolResult,
    "call_ended": CallEnded,
}


def _parse_event(raw: Mapping[str, Any]) -> Event:
    event_type = raw.get("type")
    record_type = _EVENT_TYPES.get(event_type)
    if record_type is None:
        return UnknownEvent(type=event_type, t=_aware(raw["t"]))
    return record_type(**_event_fields(raw, _EVENT_FIELDS[event_type]))


def parse_trace(obj: Mapping[str, Any]) -> CallTrace:
    """Build a call trace. Harness field ``expect`` is ignored."""
    return CallTrace(
        call_id=obj["call_id"],
        campaign_id=obj["campaign_id"],
        direction=obj["direction"],
        timezone=obj["timezone"],
        started_at=_aware(obj["started_at"]),
        snapshot=tuple(_parse_loan(item) for item in obj["snapshot"]),
        ledger=FrequencyLedger(
            connected_outbound_today=obj["ledger"]["connected_outbound_today"]
        ),
        events=tuple(_parse_event(item) for item in obj["events"]),
    )
