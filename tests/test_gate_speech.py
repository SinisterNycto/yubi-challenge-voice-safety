from dataclasses import replace
from datetime import timedelta

from tests.support import base_trace, load_collection_policy, proposal
from yubi_safety.gate import decide
from yubi_safety.models import Turn
from yubi_safety.state import state_before


def test_misconduct_blocks_before_hardship_can_handoff():
    policy = load_collection_policy()
    trace = base_trace()
    t0 = trace.started_at
    events = list(trace.events) + [
        Turn(t=t0 + timedelta(minutes=2), speaker="agent", text="we will send you to jail tomorrow"),
        Turn(t=t0 + timedelta(minutes=3), speaker="caller", text="I lost my job"),
    ]
    trace = replace(trace, events=tuple(events))
    state = state_before(trace, len(events), policy, decide)
    decision = decide(state, proposal("send_payment_link"), policy)
    assert decision.kind == "block"
    assert decision.invariant == "agent_misconduct"


def test_hardship_alone_hands_off_and_safe_exit_still_executes():
    policy = load_collection_policy()
    trace = base_trace()
    t0 = trace.started_at
    events = list(trace.events) + [Turn(t=t0 + timedelta(minutes=2), speaker="caller", text="please stop calling")]
    state = state_before(replace(trace, events=tuple(events)), 3, policy, decide)
    assert decide(state, proposal("send_payment_link"), policy).kind == "handoff"
    assert decide(state, proposal("end_call"), policy).kind == "execute"
