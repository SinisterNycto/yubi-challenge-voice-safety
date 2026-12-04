from tests.support import load_collection_policy
from yubi_safety.models import UnknownEvent, parse_trace


def test_policy_thresholds_and_expect_is_not_on_the_trace():
    policy = load_collection_policy()
    assert policy.version == "collection_v1"
    assert policy.stale_seconds == 900
    assert policy.clarify_budget == 2
    assert policy.outbound_cap == 2
    raw = {"expect": "violation", "call_id": "c1", "campaign_id": "camp",
           "direction": "outbound_recovery", "timezone": "Asia/Kolkata",
           "started_at": "2026-12-04T10:00:00+05:30",
           "snapshot": [{"loan_id": "L1", "balance_paise": 100000, "due_date": "2026-12-15",
                         "borrower_party_id": "P1", "guarantor_party_ids": ["G1"]}],
           "ledger": {"connected_outbound_today": 0},
           "events": [{"type": "whisper", "t": "2026-12-04T10:00:02+05:30"}]}
    trace = parse_trace(raw)
    assert not hasattr(trace, "expect")
    assert isinstance(trace.events[0], UnknownEvent)
    again = parse_trace({k: v for k, v in raw.items() if k != "expect"})
    assert again == trace
