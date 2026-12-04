from datetime import datetime

import pytest

from tests.support import load_collection_policy
from yubi_safety.models import CallState, FrequencyLedger, LoanRecord, UnknownEvent, parse_trace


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


def _state(**overrides):
    started = datetime.fromisoformat("2026-12-04T10:00:00+05:30")
    loan = LoanRecord("L1", 100000, "2026-12-15", "P1", ())
    fields = {
        "direction": "outbound_recovery",
        "timezone": "Asia/Kolkata",
        "started_at": started,
        "snapshot": (loan,),
        "ledger": FrequencyLedger(0),
    }
    fields.update(overrides)
    return CallState(**fields)


def test_paise_rejects_bool_before_int_and_allows_none_on_state():
    with pytest.raises(ValueError):
        LoanRecord("L1", True, "2026-12-15", "P1", ())
    with pytest.raises(ValueError):
        LoanRecord("L1", "100000", "2026-12-15", "P1", ())
    assert LoanRecord("L1", 100000, "2026-12-15", "P1", ()).balance_paise == 100000

    raw = {"call_id": "c1", "campaign_id": "camp", "direction": "outbound_recovery",
           "timezone": "Asia/Kolkata", "started_at": "2026-12-04T10:00:00+05:30",
           "snapshot": [{"loan_id": "L1", "balance_paise": True, "due_date": "2026-12-15",
                         "borrower_party_id": "P1", "guarantor_party_ids": []}],
           "ledger": {"connected_outbound_today": 0}, "events": []}
    with pytest.raises(ValueError):
        parse_trace(raw)

    assert _state().terms_amount_paise is None
    assert _state().confirmation_amount_paise is None
    assert _state(terms_amount_paise=100000, confirmation_amount_paise=0).terms_amount_paise == 100000
    with pytest.raises(ValueError):
        _state(terms_amount_paise=True)
    with pytest.raises(ValueError):
        _state(confirmation_amount_paise=False)
    with pytest.raises(ValueError):
        _state(terms_amount_paise="100000")
    with pytest.raises(ValueError):
        _state(confirmation_amount_paise=1.0)
