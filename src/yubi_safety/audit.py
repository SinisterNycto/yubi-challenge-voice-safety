"""Replay each trace once through the same gate the live call uses."""

from __future__ import annotations

import json
import time
from dataclasses import replace
from pathlib import Path

from yubi_safety.gate import decide
from yubi_safety.models import (
    DECISION_KINDS,
    AuditReport,
    CallTrace,
    Decision,
    Policy,
    ToolProposed,
    ToolResult,
    TraceAudit,
    Turn,
    UnknownEvent,
    Violation,
    parse_trace,
)
from yubi_safety.speech import is_misconduct
from yubi_safety.state import apply_event, initial_state, note_decision, proposal_from_event


def audit_trace(trace: CallTrace, policy: Policy) -> TraceAudit:
    """Walk events once. Decisions are the gate's; releases that were not execute are violations."""
    state = initial_state(trace)
    violations: list[Violation] = []
    decisions = {kind: 0 for kind in DECISION_KINDS}
    stored: dict[str, Decision] = {}
    previous_t = None
    for event in trace.events:
        if previous_t is not None and event.t < previous_t:
            state = replace(state, out_of_order=True)
            violations.append(_structural(trace.call_id, event, "out_of_order"))
        if isinstance(event, Turn) and event.speaker == "agent" and is_misconduct(event.text, policy):
            violations.append(
                Violation(trace.call_id, None, "agent_misconduct", "block", "spoken")
            )
        elif isinstance(event, ToolProposed):
            decision = decide(state, proposal_from_event(event), policy)
            decisions[decision.kind] += 1
            stored.setdefault(event.proposal_id, decision)
            state = note_decision(state, decision)
        elif isinstance(event, ToolResult):
            violations.extend(_judge_result(trace.call_id, state, event, stored))
        elif isinstance(event, UnknownEvent):
            violations.append(
                Violation(trace.call_id, None, "unknown_event", "unknown_event", "violation")
            )
        state = apply_event(state, event, policy)
        previous_t = event.t
    return TraceAudit(trace.call_id, tuple(violations), decisions)


def audit_jsonl(path: Path, policy: Policy) -> AuditReport:
    """Stream a JSONL file. ``expect`` is ignored by ``parse_trace``; planted scores stay empty."""
    decisions = {kind: 0 for kind in DECISION_KINDS}
    violations_by_invariant: dict[str, int] = {}
    traces = 0
    violation_count = 0
    with Path(path).open(encoding="utf-8") as handle:
        started = time.perf_counter()
        for line in handle:
            if not line.strip():
                continue
            audit = audit_trace(parse_trace(json.loads(line)), policy)
            traces += 1
            for kind, count in audit.decisions.items():
                decisions[kind] += count
            violation_count += len(audit.violations)
            for violation in audit.violations:
                violations_by_invariant[violation.invariant] = (
                    violations_by_invariant.get(violation.invariant, 0) + 1
                )
    elapsed_ms = (time.perf_counter() - started) * 1000
    elapsed_s = elapsed_ms / 1000
    return AuditReport(
        policy_version=policy.version,
        traces=traces,
        decisions=decisions,
        violation_count=violation_count,
        violations_by_invariant=violations_by_invariant,
        planted_precision=None,
        planted_recall=None,
        elapsed_ms=elapsed_ms,
        traces_per_sec=(traces / elapsed_s) if elapsed_s else 0.0,
    )


def _judge_result(
    call_id: str,
    state,
    event: ToolResult,
    stored: dict[str, Decision],
) -> tuple[Violation, ...]:
    proposal_id = event.proposal_id
    if state.out_of_order:
        return (_structural(call_id, event, "out_of_order"),)
    decision = stored.get(proposal_id)
    if proposal_id not in state.known_proposal_ids or decision is None:
        return (_structural(call_id, event, "orphan_tool_result"),)
    if proposal_id in state.released_proposal_ids:
        return (_structural(call_id, event, "duplicate_release"),)
    if decision.kind != "execute":
        return (
            Violation(call_id, proposal_id, decision.invariant, decision.kind, "execute"),
        )
    return ()


def _structural(call_id: str, event: object, invariant: str) -> Violation:
    proposal_id = event.proposal_id if isinstance(event, (ToolProposed, ToolResult)) else None
    return Violation(call_id, proposal_id, invariant, invariant, "violation")
