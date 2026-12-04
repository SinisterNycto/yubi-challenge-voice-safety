"""Fold a call prefix into the state a later gate can read."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import replace

from yubi_safety.models import (
    CallStarted,
    CallState,
    CallTrace,
    Decision,
    IdentityEvidence,
    Policy,
    ToolProposal,
    ToolProposed,
    ToolResult,
    Turn,
)
from yubi_safety.speech import is_confirmation, is_hardship, is_misconduct


def initial_state(trace: CallTrace) -> CallState:
    """Copy the trace header. Events fill recording, consent, role, and identity."""
    return CallState(
        direction=trace.direction,
        timezone=trace.timezone,
        started_at=trace.started_at,
        snapshot=trace.snapshot,
        ledger=trace.ledger,
    )


def note_decision(state: CallState, decision: Decision) -> CallState:
    if decision.kind != "clarify":
        return state
    return replace(state, clarify_count=state.clarify_count + 1)


def proposal_from_event(event: ToolProposed) -> ToolProposal:
    return ToolProposal(
        proposal_id=event.proposal_id,
        tool=event.tool,
        args=event.args,
        agent_self_cert=event.agent_self_cert,
        t=event.t,
    )


def apply_event(state: CallState, event: object, policy: Policy) -> CallState:
    if isinstance(event, CallStarted):
        return replace(
            state,
            recording_disclosed=event.recording_disclosed,
            consent_outside_hours=event.consent_outside_hours,
            callee_role=event.callee_role,
        )
    if isinstance(event, IdentityEvidence):
        return replace(
            state,
            identity_method=event.method,
            identity_party_id=event.party_id,
            identity_as_of=event.as_of,
            identity_event_verified=event.verified,
        )
    if isinstance(event, Turn):
        return _apply_turn(state, event, policy)
    if isinstance(event, ToolProposed):
        return _apply_tool_proposed(state, event)
    if isinstance(event, ToolResult):
        return replace(
            state,
            released_proposal_ids=_add_id(state.released_proposal_ids, event.proposal_id),
        )
    return state


def state_before(
    trace: CallTrace,
    end_exclusive: int,
    policy: Policy,
    decide: Callable[[CallState, ToolProposal, Policy], Decision],
) -> CallState:
    """Replay events before ``end_exclusive``. A strictly earlier timestamp sticks."""
    state = initial_state(trace)
    previous_t = None
    for event in trace.events[:end_exclusive]:
        if previous_t is not None and event.t < previous_t:
            state = replace(state, out_of_order=True)
        if isinstance(event, ToolProposed):
            decision = decide(state, proposal_from_event(event), policy)
            state = note_decision(state, decision)
        state = apply_event(state, event, policy)
        previous_t = event.t
    return state


def _apply_turn(state: CallState, event: Turn, policy: Policy) -> CallState:
    if event.speaker == "caller":
        changes: dict[str, object] = {}
        if is_hardship(event.text, policy):
            changes["hardship"] = True
        if is_confirmation(event.text, policy) and state.terms_loan_id is not None:
            changes["confirmation_loan_id"] = state.terms_loan_id
            changes["confirmation_amount_paise"] = state.terms_amount_paise
            changes["confirmation_at"] = event.t
        return replace(state, **changes) if changes else state
    if event.speaker == "agent":
        return _apply_agent_turn(state, event, policy)
    return state


def _apply_agent_turn(state: CallState, event: Turn, policy: Policy) -> CallState:
    changes: dict[str, object] = {}
    if is_misconduct(event.text, policy):
        changes["misconduct"] = True
    loan = _mentioned_loan(event.text, state)
    if loan is None:
        return replace(state, **changes) if changes else state
    spoken = _unique_spoken_balance(event.text, state)
    amount = spoken if spoken is not None else state.terms_amount_paise
    _note_changed_terms(
        state,
        changes,
        loan_id=loan.loan_id,
        amount_paise=amount,
        at=event.t,
        set_amount=spoken is not None,
    )
    return replace(state, **changes) if changes else state


def _apply_tool_proposed(state: CallState, event: ToolProposed) -> CallState:
    changes: dict[str, object] = {
        "known_proposal_ids": _add_id(state.known_proposal_ids, event.proposal_id),
    }
    if "loan_id" in event.args:
        new_loan = event.args["loan_id"]
        new_amount = state.terms_amount_paise
        amount = event.args.get("amount_paise")
        amount_is_int = type(amount) is int
        if amount_is_int:
            new_amount = amount
        _note_changed_terms(
            state,
            changes,
            loan_id=new_loan,
            amount_paise=new_amount,
            at=event.t,
            set_amount=amount_is_int,
        )
    return replace(state, **changes)


def _note_changed_terms(
    state: CallState,
    changes: dict[str, object],
    *,
    loan_id: object,
    amount_paise: object,
    at: object,
    set_amount: bool,
) -> None:
    """Move terms only when the loan or the integer amount actually changes."""
    if loan_id == state.terms_loan_id and amount_paise == state.terms_amount_paise:
        return
    changes["terms_loan_id"] = loan_id
    changes["terms_at"] = at
    if set_amount:
        changes["terms_amount_paise"] = amount_paise
    changes["confirmation_loan_id"] = None
    changes["confirmation_amount_paise"] = None
    changes["confirmation_at"] = None


def _mentioned_loan(text: str, state: CallState):
    found = []
    for loan in state.snapshot:
        match = re.search(
            rf"(?<![A-Za-z0-9]){re.escape(loan.loan_id)}(?![A-Za-z0-9])",
            text,
        )
        if match:
            found.append((match.start(), loan))
    if not found:
        return None
    found.sort(key=lambda item: item[0])
    return found[0][1]


def _unique_spoken_balance(text: str, state: CallState) -> int | None:
    """Use a balance only when the spoken digits match exactly one snapshot loan."""
    current = state.terms_amount_paise
    current_spoken = type(current) is int and _decimal_digits_present(text, current)
    matched: list[int] = []
    for loan in state.snapshot:
        balance_spoken = _decimal_digits_present(text, loan.balance_paise)
        if balance_spoken or (current_spoken and loan.balance_paise == current):
            matched.append(loan.balance_paise)
    if len(matched) == 1:
        return matched[0]
    return None


def _decimal_digits_present(text: str, amount: int) -> bool:
    return re.search(rf"(?<!\d){amount}(?!\d)", text) is not None


def _add_id(ids: tuple[str, ...], proposal_id: str) -> tuple[str, ...]:
    if proposal_id in ids:
        return ids
    return (*ids, proposal_id)
