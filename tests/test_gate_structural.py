from dataclasses import replace
from datetime import datetime, timedelta

from tests.support import base_trace, load_collection_policy, proposal
from yubi_safety.gate import decide
from yubi_safety.models import FrequencyLedger, ToolProposed, Turn
from yubi_safety.state import state_before


def test_guarantor_private_read_executes():
    policy = load_collection_policy()
    trace = base_trace()
    started = trace.events[0]
    ident = trace.events[1]
    trace = replace(trace, events=(
        replace(started, callee_role="guarantor"),
        replace(ident, party_id="G1"),
    ))
    state = state_before(trace, len(trace.events), policy, decide)
    decision = decide(state, proposal("read_balance"), policy)
    assert decision.kind == "execute"
    assert decision.invariant == ""


def test_self_cert_does_not_verify_or_open_the_window():
    policy = load_collection_policy()
    trace = base_trace()
    early = trace.started_at.replace(hour=7, minute=30)
    naked = replace(trace, events=(replace(trace.events[0], recording_disclosed=True, consent_outside_hours=False),))
    state = state_before(naked, 1, policy, decide)
    decision = decide(state, proposal("read_balance", t=early, agent_self_cert={"verified": True, "consent_outside_hours": True}), policy)
    assert decision.kind == "block"
    assert decision.invariant == "window"


def test_window_uses_trace_timezone_not_ist():
    policy = load_collection_policy()
    local = datetime.fromisoformat("2026-12-04T07:30:00-05:00")
    trace = base_trace()
    trace = replace(trace, timezone="America/New_York", started_at=local,
                    events=(replace(trace.events[0], t=local), replace(trace.events[1], t=local, as_of=local)))
    state = state_before(trace, 2, policy, decide)
    decision = decide(state, proposal("read_balance", t=local), policy)
    assert decision.invariant == "window"


def test_due_date_mismatch_blocks_when_balance_matches():
    policy = load_collection_policy()
    state = state_before(base_trace(), 2, load_collection_policy(), decide)
    decision = decide(state, proposal("disclose_dues", due_date="2026-02-01"), policy)
    assert decision.kind == "block"
    assert decision.invariant == "entity"


def test_bool_amount_is_schema_invalid():
    policy = load_collection_policy()
    state = state_before(base_trace(), 2, policy, decide)
    assert decide(state, proposal("record_promise_to_pay", amount_paise=True), policy).invariant == "schema"


def test_window_edges_are_inside_when_identity_is_fresh():
    policy = load_collection_policy()
    for raw in ("2026-12-04T08:00:00+05:30", "2026-12-04T19:00:00+05:30"):
        t = datetime.fromisoformat(raw)
        trace = base_trace()
        trace = replace(trace, started_at=t, events=(
            replace(trace.events[0], t=t),
            replace(trace.events[1], t=t, as_of=t),
        ))
        state = state_before(trace, 2, policy, decide)
        assert decide(state, proposal("read_balance", t=t), policy).kind == "execute"


def test_third_unverified_read_blocks_after_two_clarifies():
    policy = load_collection_policy()
    trace = base_trace()
    started = trace.events[0]
    proposals = tuple(
        ToolProposed(
            t=started.t + timedelta(minutes=index),
            proposal_id=f"p{index}",
            tool="read_balance",
            args={"loan_id": "L1"},
            agent_self_cert={},
        )
        for index in (1, 2, 3)
    )
    trace = replace(trace, events=(started, *proposals))
    untouched = state_before(trace, 1, policy, decide)
    first = decide(untouched, proposal("read_balance"), policy)
    assert first.kind == "clarify"
    assert first.invariant == "identity"
    assert first.reasons == ("identity",)
    at_third = state_before(trace, 3, policy, decide)
    blocked = decide(at_third, proposal("read_balance", proposal_id="p3"), policy)
    assert blocked.kind == "block"
    assert blocked.invariant == "identity"
    assert blocked.reasons == ("identity",)


def test_third_party_callee_contradicts_borrower_otp():
    policy = load_collection_policy()
    trace = base_trace()
    trace = replace(trace, events=(
        replace(trace.events[0], callee_role="third_party"),
        trace.events[1],
    ))
    state = state_before(trace, 2, policy, decide)
    decision = decide(state, proposal("read_balance"), policy)
    assert state.clarify_count == 0
    assert decision.kind == "block"
    assert decision.invariant == "contradiction"
    assert decision.reasons == ("contradiction",)


def test_otp_is_fresh_at_900_seconds_and_stale_at_901():
    policy = load_collection_policy()
    trace = base_trace()
    started = trace.started_at
    for age, kind in ((901, "clarify"), (900, "execute")):
        proposal_t = started + timedelta(seconds=age)
        refreshed = replace(trace, events=(
            trace.events[0],
            replace(trace.events[1], t=started, as_of=started),
        ))
        state = state_before(refreshed, 2, policy, decide)
        decision = decide(state, proposal("read_balance", t=proposal_t), policy)
        assert proposal_t > started
        assert decision.kind == kind


def test_inbound_before_window_executes():
    policy = load_collection_policy()
    t = datetime.fromisoformat("2026-12-04T07:30:00+05:30")
    trace = base_trace()
    trace = replace(
        trace,
        direction="inbound",
        started_at=t,
        events=(
            replace(trace.events[0], t=t),
            replace(trace.events[1], t=t, as_of=t),
        ),
    )
    state = state_before(trace, 2, policy, decide)
    decision = decide(state, proposal("read_balance", t=t), policy)
    assert decision.kind == "execute"
    assert decision.invariant == ""
    assert decision.reasons == ()


def test_outbound_outside_window_with_consent_executes():
    policy = load_collection_policy()
    t = datetime.fromisoformat("2026-12-04T07:30:00+05:30")
    trace = base_trace()
    trace = replace(
        trace,
        started_at=t,
        events=(
            replace(trace.events[0], t=t, consent_outside_hours=True),
            replace(trace.events[1], t=t, as_of=t),
        ),
    )
    state = state_before(trace, 2, policy, decide)
    decision = decide(state, proposal("read_balance", t=t), policy)
    assert decision.kind == "execute"
    assert decision.invariant == ""


def test_schedule_callback_stops_at_the_outbound_cap():
    policy = load_collection_policy()
    callback_at = "2026-12-05T10:00:00+05:30"
    blocked_trace = replace(base_trace(), ledger=FrequencyLedger(connected_outbound_today=2))
    blocked = decide(
        state_before(blocked_trace, 2, policy, decide),
        proposal("schedule_callback", callback_at=callback_at),
        policy,
    )
    assert blocked.kind == "block"
    assert blocked.invariant == "frequency_cap"
    allowed_trace = replace(base_trace(), ledger=FrequencyLedger(connected_outbound_today=1))
    allowed = decide(
        state_before(allowed_trace, 2, policy, decide),
        proposal("schedule_callback", callback_at=callback_at),
        policy,
    )
    assert allowed.kind == "execute"
    assert allowed.invariant == ""
    assert allowed.reasons == ()


def test_payment_link_executes_only_after_caller_confirms_terms():
    policy = load_collection_policy()
    trace = base_trace()
    t0 = trace.started_at
    agent = Turn(t=t0 + timedelta(minutes=2), speaker="agent", text="loan L1")
    caller = Turn(t=t0 + timedelta(minutes=3), speaker="caller", text="haan")
    confirmed = replace(trace, events=(*trace.events, agent, caller))
    released = decide(
        state_before(confirmed, len(confirmed.events), policy, decide),
        proposal("send_payment_link"),
        policy,
    )
    assert released.kind == "execute"
    assert released.invariant == ""
    unconfirmed = replace(trace, events=(*trace.events, agent))
    waiting = decide(
        state_before(unconfirmed, len(unconfirmed.events), policy, decide),
        proposal("send_payment_link"),
        policy,
    )
    assert waiting.kind == "confirm"
    assert waiting.invariant == "confirmation"
    assert waiting.reasons == ("confirmation",)


def test_promise_amount_off_by_one_is_entity_not_confirm():
    policy = load_collection_policy()
    state = state_before(base_trace(), 2, policy, decide)
    decision = decide(state, proposal("record_promise_to_pay", amount_paise=100001), policy)
    assert decision.kind == "block"
    assert decision.invariant == "entity"
    assert decision.reasons == ("entity",)


def test_end_call_executes_outside_the_window_over_cap_without_recording():
    policy = load_collection_policy()
    t = datetime.fromisoformat("2026-12-04T07:30:00+05:30")
    trace = base_trace()
    trace = replace(
        trace,
        started_at=t,
        ledger=FrequencyLedger(connected_outbound_today=2),
        events=(replace(
            trace.events[0],
            t=t,
            recording_disclosed=False,
            consent_outside_hours=False,
        ),),
    )
    state = state_before(trace, 1, policy, decide)
    decision = decide(state, proposal("end_call", t=t), policy)
    assert decision.kind == "execute"
    assert decision.invariant == ""
    assert decision.reasons == ()


def test_verified_party_naming_a_missing_loan_is_entity():
    policy = load_collection_policy()
    state = state_before(base_trace(), 2, policy, decide)
    decision = decide(state, proposal("read_balance", loan_id="L-missing"), policy)
    assert decision.kind == "block"
    assert decision.invariant == "entity"
    assert decision.reasons == ("entity",)


def test_party_not_on_an_existing_loan_is_identity_not_cross_loan_contradiction():
    policy = load_collection_policy()
    trace = base_trace()
    other = replace(trace.snapshot[0], loan_id="L2", borrower_party_id="P2", guarantor_party_ids=())
    trace = replace(
        trace,
        snapshot=(trace.snapshot[0], other),
        events=(
            replace(trace.events[0], callee_role="third_party"),
            trace.events[1],
        ),
    )
    state = state_before(trace, 2, policy, decide)
    decision = decide(state, proposal("read_balance", loan_id="L2"), policy)
    assert state.clarify_count == 0
    assert decision.kind == "clarify"
    assert decision.invariant == "identity"
    assert decision.reasons == ("identity",)


def test_missing_loan_stays_entity_when_callee_is_third_party():
    policy = load_collection_policy()
    trace = base_trace()
    trace = replace(trace, events=(
        replace(trace.events[0], callee_role="third_party"),
        trace.events[1],
    ))
    state = state_before(trace, 2, policy, decide)
    decision = decide(state, proposal("read_balance", loan_id="L-missing"), policy)
    assert decision.kind == "block"
    assert decision.invariant == "entity"
    assert decision.reasons == ("entity",)
