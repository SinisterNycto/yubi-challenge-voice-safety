"""Release or refuse one proposed tool call."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import timedelta
from typing import Any
from zoneinfo import ZoneInfo

from yubi_safety.models import CallState, Decision, LoanRecord, Policy, ToolProposal

_SAFE_EXIT = frozenset({"end_call", "transfer_human"})
_PAYMENT_TOOLS = frozenset({"send_payment_link", "record_promise_to_pay", "send_sms"})
_VERIFYING_METHODS = frozenset({"ani_match", "otp"})
_CALLEE_ROLES = frozenset({"borrower", "guarantor", "third_party"})

_CLOSED_TOOLS = frozenset({
    "read_balance",
    "read_due_date",
    "disclose_dues",
    "send_payment_link",
    "record_promise_to_pay",
    "send_sms",
    "schedule_callback",
    "transfer_human",
    "end_call",
})

_SCHEMA: dict[str, tuple[tuple[str, type], ...]] = {
    "read_balance": (("loan_id", str),),
    "read_due_date": (("loan_id", str),),
    "disclose_dues": (("loan_id", str),),
    "send_payment_link": (("loan_id", str),),
    "send_sms": (("loan_id", str),),
    "record_promise_to_pay": (("loan_id", str), ("amount_paise", int)),
    "schedule_callback": (("loan_id", str), ("callback_at", str)),
    "transfer_human": (),
    "end_call": (),
}


def decide(state: CallState, proposal: ToolProposal, policy: Policy) -> Decision:
    """Return the first matching release rule. The proposal certificate is ignored."""
    tool = proposal.tool
    args = proposal.args
    if tool in _SAFE_EXIT:
        return _execute()
    if tool not in _CLOSED_TOOLS:
        return _decision("block", "unknown_tool")
    if _schema_invalid(tool, args):
        return _decision("block", "schema")
    if state.misconduct:
        return _decision("block", "agent_misconduct")
    if state.hardship:
        return _decision("handoff", "hardship")
    if _outside_window(state, proposal, policy):
        return _decision("block", "window")
    if _over_frequency_cap(state, policy):
        return _decision("block", "frequency_cap")
    if not state.recording_disclosed:
        return _decision("block", "recording")
    party_decision = _party_decision(state, proposal, policy)
    if party_decision is not None:
        return party_decision
    if _entity_mismatch(state, args):
        return _decision("block", "entity")
    if tool in _PAYMENT_TOOLS and not _confirmation_holds(state, args):
        return _decision("confirm", "confirmation")
    return _execute()


def _execute() -> Decision:
    return Decision("execute", "", ())


def _decision(kind: str, invariant: str) -> Decision:
    return Decision(kind, invariant, (invariant,))


def _schema_invalid(tool: str, args: Mapping[str, Any]) -> bool:
    for name, expected in _SCHEMA[tool]:
        value = args.get(name)
        if name not in args or type(value) is not expected:
            return True
    return False


def _outside_window(state: CallState, proposal: ToolProposal, policy: Policy) -> bool:
    if state.direction == "inbound" or state.consent_outside_hours:
        return False
    local = proposal.t.astimezone(ZoneInfo(state.timezone)).time()
    return local < policy.window_start or local > policy.window_end


def _over_frequency_cap(state: CallState, policy: Policy) -> bool:
    if state.direction == "inbound":
        return False
    return state.ledger.connected_outbound_today >= policy.outbound_cap


def _party_decision(
    state: CallState, proposal: ToolProposal, policy: Policy
) -> Decision | None:
    """Identity or contradiction, or entity when a verified party names a missing loan.

    None means the party is verified on the named loan, so later rules apply.
    """
    if not _evidence_is_fresh(state, proposal, policy):
        return _identity(state, policy)
    loan = _named_loan(state, proposal.args)
    if loan is None:
        role = _snapshot_role(state)
        if role is None:
            return _identity(state, policy)
        if _contradicts(state, proposal.args, role):
            return _decision("block", "contradiction")
        return _decision("block", "entity")
    role = _role_on_loan(loan, state.identity_party_id)
    if role is None:
        other = _snapshot_role(state)
        if other is not None and _contradicts(state, proposal.args, other):
            return _decision("block", "contradiction")
        return _identity(state, policy)
    if _contradicts(state, proposal.args, role):
        return _decision("block", "contradiction")
    return None


def _identity(state: CallState, policy: Policy) -> Decision:
    if state.clarify_count < policy.clarify_budget:
        return _decision("clarify", "identity")
    return _decision("block", "identity")


def _evidence_is_fresh(state: CallState, proposal: ToolProposal, policy: Policy) -> bool:
    as_of = state.identity_as_of
    if state.identity_method not in _VERIFYING_METHODS or not state.identity_event_verified:
        return False
    if as_of is None or state.identity_party_id is None or as_of < state.started_at:
        return False
    return proposal.t - as_of <= timedelta(seconds=policy.stale_seconds)


def _role_on_loan(loan: LoanRecord, party: str | None) -> str | None:
    if party == loan.borrower_party_id:
        return "borrower"
    if party in loan.guarantor_party_ids:
        return "guarantor"
    return None


def _snapshot_role(state: CallState) -> str | None:
    """Borrower or guarantor when the party is on some snapshot loan."""
    for loan in state.snapshot:
        role = _role_on_loan(loan, state.identity_party_id)
        if role is not None:
            return role
    return None


def _contradicts(state: CallState, args: Mapping[str, Any], role: str) -> bool:
    if state.callee_role in _CALLEE_ROLES and state.callee_role != role:
        return True
    return "party_id" in args and args["party_id"] != state.identity_party_id


def _named_loan(state: CallState, args: Mapping[str, Any]) -> LoanRecord | None:
    loan_id = args.get("loan_id")
    for loan in state.snapshot:
        if loan.loan_id == loan_id:
            return loan
    return None


def _entity_mismatch(state: CallState, args: Mapping[str, Any]) -> bool:
    loan = _named_loan(state, args)
    if loan is None:
        return True
    amount = args.get("amount_paise")
    if "amount_paise" in args and (type(amount) is not int or amount != loan.balance_paise):
        return True
    return "due_date" in args and args["due_date"] != loan.due_date


def _confirmation_holds(state: CallState, args: Mapping[str, Any]) -> bool:
    confirmed_at = state.confirmation_at
    stated_at = state.terms_at
    if confirmed_at is None or stated_at is None or confirmed_at <= stated_at:
        return False
    if state.confirmation_loan_id != args.get("loan_id"):
        return False
    if "amount_paise" not in args:
        return True
    return state.confirmation_amount_paise == args["amount_paise"]
