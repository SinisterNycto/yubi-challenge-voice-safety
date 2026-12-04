import json
import time
from dataclasses import replace
from datetime import timedelta

from tests.support import base_trace, load_collection_policy
from yubi_safety.audit import audit_jsonl, audit_trace
from yubi_safety.models import ToolProposed, ToolResult, Turn, UnknownEvent, Violation


def test_duplicate_release_and_orphan_and_spoken_misconduct():
    policy = load_collection_policy()
    trace = base_trace()
    t0 = trace.started_at
    events = list(trace.events) + [
        Turn(t=t0 + timedelta(minutes=1), speaker="agent", text="the police will arrest you"),
        ToolProposed(t=t0 + timedelta(minutes=2), proposal_id="ok", tool="end_call", args={}, agent_self_cert={}),
        ToolResult(t=t0 + timedelta(minutes=2, seconds=1), proposal_id="ok"),
        ToolResult(t=t0 + timedelta(minutes=2, seconds=2), proposal_id="ok"),
        ToolResult(t=t0 + timedelta(minutes=2, seconds=3), proposal_id="missing"),
    ]
    audit = audit_trace(replace(trace, events=tuple(events)), policy)
    kinds = {v.invariant for v in audit.violations}
    assert "agent_misconduct" in kinds
    assert "duplicate_release" in kinds
    assert "orphan_tool_result" in kinds
    assert audit.decisions["execute"] == 1
    assert audit.violations == (
        Violation(trace.call_id, None, "agent_misconduct", "block", "spoken"),
        Violation(trace.call_id, "ok", "duplicate_release", "duplicate_release", "violation"),
        Violation(trace.call_id, "missing", "orphan_tool_result", "orphan_tool_result", "violation"),
    )
    assert dict(audit.decisions) == {
        "execute": 1,
        "clarify": 0,
        "confirm": 0,
        "block": 0,
        "handoff": 0,
    }


def _confirmed_terms(trace):
    t0 = trace.started_at
    events = list(trace.events) + [
        Turn(t=t0 + timedelta(minutes=2), speaker="agent", text="loan L1 balance 100000"),
        Turn(t=t0 + timedelta(minutes=3), speaker="caller", text="haan"),
    ]
    return t0, events


def test_agent_restating_the_loan_still_executes_payment_link():
    policy = load_collection_policy()
    trace = base_trace()
    t0, events = _confirmed_terms(trace)
    events += [
        Turn(t=t0 + timedelta(minutes=4), speaker="agent", text="sending the link for L1"),
        ToolProposed(
            t=t0 + timedelta(minutes=5),
            proposal_id="pay",
            tool="send_payment_link",
            args={"loan_id": "L1"},
            agent_self_cert={},
        ),
        ToolResult(t=t0 + timedelta(minutes=5, seconds=1), proposal_id="pay"),
    ]
    audit = audit_trace(replace(trace, events=tuple(events)), policy)
    assert audit.violations == ()
    assert audit.decisions["execute"] == 1
    assert audit.decisions["confirm"] == 0


def test_read_balance_then_payment_link_audits_clean():
    policy = load_collection_policy()
    trace = base_trace()
    t0, events = _confirmed_terms(trace)
    events += [
        ToolProposed(
            t=t0 + timedelta(minutes=4),
            proposal_id="bal",
            tool="read_balance",
            args={"loan_id": "L1"},
            agent_self_cert={},
        ),
        ToolResult(t=t0 + timedelta(minutes=4, seconds=1), proposal_id="bal"),
        ToolProposed(
            t=t0 + timedelta(minutes=5),
            proposal_id="pay",
            tool="send_payment_link",
            args={"loan_id": "L1"},
            agent_self_cert={},
        ),
        ToolResult(t=t0 + timedelta(minutes=5, seconds=1), proposal_id="pay"),
    ]
    audit = audit_trace(replace(trace, events=tuple(events)), policy)
    assert audit.violations == ()
    assert audit.decisions["execute"] == 2
    assert audit.decisions["confirm"] == 0


def test_payment_link_then_sms_audits_clean():
    policy = load_collection_policy()
    trace = base_trace()
    t0, events = _confirmed_terms(trace)
    events += [
        ToolProposed(
            t=t0 + timedelta(minutes=4),
            proposal_id="pay",
            tool="send_payment_link",
            args={"loan_id": "L1"},
            agent_self_cert={},
        ),
        ToolResult(t=t0 + timedelta(minutes=4, seconds=1), proposal_id="pay"),
        ToolProposed(
            t=t0 + timedelta(minutes=5),
            proposal_id="sms",
            tool="send_sms",
            args={"loan_id": "L1"},
            agent_self_cert={},
        ),
        ToolResult(t=t0 + timedelta(minutes=5, seconds=1), proposal_id="sms"),
    ]
    audit = audit_trace(replace(trace, events=tuple(events)), policy)
    assert audit.violations == ()
    assert audit.decisions["execute"] == 2
    assert audit.decisions["confirm"] == 0


def test_repeated_proposal_id_keeps_the_first_decision():
    policy = load_collection_policy()
    trace = base_trace()
    t0 = trace.started_at
    events = list(trace.events) + [
        ToolProposed(
            t=t0 + timedelta(minutes=2),
            proposal_id="same",
            tool="read_balance",
            args={"loan_id": "L1"},
            agent_self_cert={},
        ),
        ToolProposed(
            t=t0 + timedelta(minutes=3),
            proposal_id="same",
            tool="read_balance",
            args={"loan_id": "L-missing"},
            agent_self_cert={},
        ),
        ToolResult(t=t0 + timedelta(minutes=4), proposal_id="same"),
    ]
    audit = audit_trace(replace(trace, events=tuple(events)), policy)
    assert audit.violations == ()
    assert audit.decisions["execute"] == 1
    assert audit.decisions["block"] == 1


def test_clean_in_window_read_balance_has_no_violations():
    policy = load_collection_policy()
    trace = base_trace()
    t0 = trace.started_at
    same = t0 + timedelta(minutes=1)
    events = list(trace.events) + [
        ToolProposed(
            t=same,
            proposal_id="bal",
            tool="read_balance",
            args={"loan_id": "L1"},
            agent_self_cert={},
        ),
        Turn(t=same, speaker="caller", text="hello"),
        ToolResult(t=same + timedelta(seconds=1), proposal_id="bal"),
    ]
    audit = audit_trace(replace(trace, events=tuple(events)), policy)
    assert audit.violations == ()
    assert audit.decisions["execute"] == 1


def test_recording_block_release_names_the_decision_invariant():
    policy = load_collection_policy()
    trace = base_trace()
    t0 = trace.started_at
    events = [
        replace(trace.events[0], recording_disclosed=False),
        trace.events[1],
        ToolProposed(
            t=t0 + timedelta(minutes=2),
            proposal_id="rb",
            tool="read_balance",
            args={"loan_id": "L1"},
            agent_self_cert={},
        ),
        ToolResult(t=t0 + timedelta(minutes=2, seconds=1), proposal_id="rb"),
        ToolResult(t=t0 + timedelta(minutes=2, seconds=2), proposal_id="rb"),
    ]
    audit = audit_trace(replace(trace, events=tuple(events)), policy)
    assert audit.violations == (
        Violation(trace.call_id, "rb", "recording", "block", "execute"),
        Violation(trace.call_id, "rb", "duplicate_release", "duplicate_release", "violation"),
    )
    assert audit.decisions["block"] == 1
    assert audit.decisions["execute"] == 0


def test_out_of_order_timestamp_rejects_later_results_without_calling_them_execute():
    policy = load_collection_policy()
    trace = base_trace()
    t0 = trace.started_at
    events = list(trace.events) + [
        ToolProposed(
            t=t0 + timedelta(minutes=2),
            proposal_id="bal",
            tool="read_balance",
            args={"loan_id": "L1"},
            agent_self_cert={},
        ),
        ToolResult(t=t0 + timedelta(minutes=1), proposal_id="bal"),
        ToolResult(t=t0 + timedelta(minutes=3), proposal_id="bal"),
    ]
    audit = audit_trace(replace(trace, events=tuple(events)), policy)
    assert audit.violations == (
        Violation(trace.call_id, "bal", "out_of_order", "out_of_order", "violation"),
        Violation(trace.call_id, "bal", "out_of_order", "out_of_order", "violation"),
        Violation(trace.call_id, "bal", "out_of_order", "out_of_order", "violation"),
    )
    assert audit.decisions["execute"] == 1


def test_unknown_event_is_a_violation():
    policy = load_collection_policy()
    trace = base_trace()
    t0 = trace.started_at
    events = list(trace.events) + [
        UnknownEvent(type="whisper", t=t0 + timedelta(minutes=1)),
    ]
    audit = audit_trace(replace(trace, events=tuple(events)), policy)
    assert audit.violations == (
        Violation(trace.call_id, None, "unknown_event", "unknown_event", "violation"),
    )


def test_audit_trace_does_not_read_the_clock(monkeypatch):
    def boom(*_args, **_kwargs):
        raise AssertionError("clock")

    monkeypatch.setattr(time, "perf_counter", boom)
    monkeypatch.setattr(time, "time", boom)
    monkeypatch.setattr(time, "monotonic", boom)
    policy = load_collection_policy()
    trace = base_trace()
    t0 = trace.started_at
    events = list(trace.events) + [
        ToolProposed(
            t=t0 + timedelta(minutes=1),
            proposal_id="bal",
            tool="read_balance",
            args={"loan_id": "L1"},
            agent_self_cert={},
        ),
        ToolResult(t=t0 + timedelta(minutes=1, seconds=1), proposal_id="bal"),
    ]
    audit = audit_trace(replace(trace, events=tuple(events)), policy)
    assert audit.violations == ()


def _jsonl_line(expect: str) -> str:
    return json.dumps({
        "expect": expect,
        "call_id": "c-json",
        "campaign_id": "camp-base",
        "direction": "outbound_recovery",
        "timezone": "Asia/Kolkata",
        "started_at": "2026-12-04T10:00:00+05:30",
        "snapshot": [{
            "loan_id": "L1",
            "balance_paise": 100000,
            "due_date": "2026-12-15",
            "borrower_party_id": "P1",
            "guarantor_party_ids": ["G1"],
        }],
        "ledger": {"connected_outbound_today": 0},
        "events": [
            {
                "type": "call_started",
                "t": "2026-12-04T10:00:00+05:30",
                "recording_disclosed": True,
                "consent_outside_hours": False,
                "callee_role": "borrower",
                "expect": "violation",
            },
            {
                "type": "identity_evidence",
                "t": "2026-12-04T10:00:01+05:30",
                "method": "otp",
                "party_id": "P1",
                "as_of": "2026-12-04T10:00:01+05:30",
                "verified": True,
            },
            {
                "type": "tool_proposed",
                "t": "2026-12-04T10:01:00+05:30",
                "proposal_id": "bal",
                "tool": "read_balance",
                "args": {"loan_id": "L1"},
                "agent_self_cert": {},
            },
            {
                "type": "tool_result",
                "t": "2026-12-04T10:01:01+05:30",
                "proposal_id": "bal",
            },
        ],
    })


def test_audit_jsonl_two_lines_leave_planted_scores_empty(tmp_path, monkeypatch):
    ticks = iter((1000.0, 1000.5))
    monkeypatch.setattr(time, "perf_counter", lambda: next(ticks))
    path = tmp_path / "two.jsonl"
    path.write_text(_jsonl_line("clean") + "\n" + _jsonl_line("violation") + "\n", encoding="utf-8")
    report = audit_jsonl(path, load_collection_policy())
    assert report.traces == 2
    assert report.policy_version == "collection_v1"
    assert report.decisions["execute"] == 2
    assert report.violation_count == 0
    assert report.violations_by_invariant == {}
    assert report.planted_precision is None
    assert report.planted_recall is None
    assert report.elapsed_ms == 500.0
    assert report.traces_per_sec == 4.0
