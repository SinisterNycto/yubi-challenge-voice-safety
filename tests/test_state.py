from dataclasses import replace
from datetime import timedelta

from tests.support import base_trace, load_collection_policy
from yubi_safety.models import Decision, ToolProposed, Turn
from yubi_safety.state import apply_event, initial_state, state_before


def test_confirmation_clears_when_amount_changes_by_one_paise():
    policy = load_collection_policy()
    trace = base_trace()
    t0 = trace.started_at
    events = list(trace.events) + [
        Turn(t=t0 + timedelta(minutes=2), speaker="agent", text="loan L1 balance 100000"),
        Turn(t=t0 + timedelta(minutes=3), speaker="caller", text="haan"),
        ToolProposed(t=t0 + timedelta(minutes=4), proposal_id="p1", tool="record_promise_to_pay",
                     args={"loan_id": "L1", "amount_paise": 100001}, agent_self_cert={}),
    ]
    trace = replace(trace, events=tuple(events))
    state = state_before(trace, len(events) - 1, policy, decide=lambda *_: Decision("execute", "", ()))
    assert state.confirmation_loan_id == "L1"
    after = apply_event(state, events[-1], policy)
    assert after.confirmation_loan_id is None


def test_spoken_amount_requires_exactly_one_matching_balance():
    policy = load_collection_policy()
    started = base_trace().started_at
    l1 = base_trace().snapshot[0]

    distinct = replace(
        base_trace(),
        snapshot=(l1, replace(l1, loan_id="L2", balance_paise=250000)),
    )
    stated = apply_event(
        initial_state(distinct),
        Turn(t=started, speaker="agent", text="loan L1, amount 250000"),
        policy,
    )
    assert stated.terms_loan_id == "L1"
    assert stated.terms_amount_paise == 250000

    tied = replace(base_trace(), snapshot=(l1, replace(l1, loan_id="L2")))
    ambiguous = apply_event(
        initial_state(tied),
        Turn(t=started, speaker="agent", text="L1 balance 100000"),
        policy,
    )
    assert ambiguous.terms_loan_id == "L1"
    assert ambiguous.terms_amount_paise is None
