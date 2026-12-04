"""Operator commands: audit a file, bench the generator, decide one proposal."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from yubi_safety.audit import audit_jsonl, audit_trace
from yubi_safety.gate import decide
from yubi_safety.generate import iter_traces
from yubi_safety.models import (
    DECISION_KINDS,
    AuditReport,
    Policy,
    ToolProposed,
    parse_trace,
)
from yubi_safety.policy import load_policy
from yubi_safety.state import proposal_from_event, state_before

_REPORT_KEYS = (
    "policy_version",
    "traces",
    "decisions",
    "violation_count",
    "violations_by_invariant",
    "planted_precision",
    "planted_recall",
    "elapsed_ms",
    "traces_per_sec",
)


def main(argv: list[str]) -> int:
    """Run ``run``, ``bench``, or ``decide``. Returns a process status code."""
    parser = argparse.ArgumentParser(prog="yubi_safety")
    subcommands = parser.add_subparsers(dest="command", required=True)

    run = subcommands.add_parser("run")
    run.add_argument("--input", required=True, type=Path)
    run.add_argument("--policy", required=True, type=Path)
    run.add_argument("--out", required=True, type=Path)

    bench = subcommands.add_parser("bench")
    bench.add_argument("--n", type=int, default=100_000)
    bench.add_argument("--seed", type=int, default=2)
    bench.add_argument("--policy", required=True, type=Path)
    bench.add_argument("--out", required=True, type=Path)

    decide_command = subcommands.add_parser("decide")
    decide_command.add_argument("--policy", required=True, type=Path)

    args = parser.parse_args(argv)
    if args.command == "run":
        return _run(args.input, args.policy, args.out)
    if args.command == "bench":
        return _bench(args.n, args.seed, args.policy, args.out)
    return _decide(args.policy)


def _run(input_path: Path, policy_path: Path, out_path: Path) -> int:
    policy = load_policy(policy_path)
    report = audit_jsonl(input_path, policy)
    _write_report(out_path, report)
    _print_summary(report)
    return 0 if _labels_match(input_path, policy) else 1


def _bench(n: int, seed: int, policy_path: Path, out_path: Path) -> int:
    policy = load_policy(policy_path)
    report = _audit_generated(n, seed, policy)
    _write_report(out_path, report)
    _print_summary(report)
    return 0


def _decide(policy_path: Path) -> int:
    document = json.loads(sys.stdin.read())
    proposal_id = document["proposal_id"]
    policy = load_policy(policy_path)
    trace = parse_trace(document)
    index = _proposal_index(trace.events, proposal_id)
    if index is None:
        return 1
    state = state_before(trace, index, policy, decide)
    decision = decide(state, proposal_from_event(trace.events[index]), policy)
    json.dump(
        {
            "kind": decision.kind,
            "invariant": decision.invariant,
            "reasons": list(decision.reasons),
        },
        sys.stdout,
    )
    sys.stdout.write("\n")
    return 0


def _audit_generated(n: int, seed: int, policy: Policy) -> AuditReport:
    decisions = {kind: 0 for kind in DECISION_KINDS}
    violations_by_invariant: dict[str, int] = {}
    traces = 0
    violation_count = 0
    true_positive = 0
    false_positive = 0
    false_negative = 0
    started = time.perf_counter()
    for trace, planted in iter_traces(n, seed, policy):
        audit = audit_trace(trace, policy)
        traces += 1
        predicted = len(audit.violations) > 0
        positive = planted != "clean"
        if predicted and positive:
            true_positive += 1
        elif predicted:
            false_positive += 1
        elif positive:
            false_negative += 1
        for kind, count in audit.decisions.items():
            decisions[kind] += count
        violation_count += len(audit.violations)
        for violation in audit.violations:
            violations_by_invariant[violation.invariant] = (
                violations_by_invariant.get(violation.invariant, 0) + 1
            )
    elapsed_ms = (time.perf_counter() - started) * 1000
    elapsed_s = elapsed_ms / 1000
    predicted_positive = true_positive + false_positive
    actual_positive = true_positive + false_negative
    return AuditReport(
        policy_version=policy.version,
        traces=traces,
        decisions=decisions,
        violation_count=violation_count,
        violations_by_invariant=violations_by_invariant,
        planted_precision=(true_positive / predicted_positive) if predicted_positive else 0.0,
        planted_recall=(true_positive / actual_positive) if actual_positive else 0.0,
        elapsed_ms=elapsed_ms,
        traces_per_sec=(traces / elapsed_s) if elapsed_s else 0.0,
    )


def _labels_match(path: Path, policy: Policy) -> bool:
    """True when harness labels agree with the gate. A missing label is ignored."""
    with Path(path).open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            document = json.loads(line)
            expect = document.get("expect")
            if expect not in ("clean", "violation"):
                continue
            violations = audit_trace(parse_trace(document), policy).violations
            if expect == "clean" and violations:
                return False
            if expect == "violation" and not violations:
                return False
    return True


def _proposal_index(events: tuple, proposal_id: str) -> int | None:
    for index, event in enumerate(events):
        if isinstance(event, ToolProposed) and event.proposal_id == proposal_id:
            return index
    return None


def _write_report(path: Path, report: AuditReport) -> None:
    payload = {
        "policy_version": report.policy_version,
        "traces": report.traces,
        "decisions": dict(report.decisions),
        "violation_count": report.violation_count,
        "violations_by_invariant": dict(report.violations_by_invariant),
        "planted_precision": report.planted_precision,
        "planted_recall": report.planted_recall,
        "elapsed_ms": report.elapsed_ms,
        "traces_per_sec": report.traces_per_sec,
    }
    if tuple(payload) != _REPORT_KEYS:
        raise RuntimeError("report keys drifted")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def _print_summary(report: AuditReport) -> None:
    print(f"{report.traces} {report.violation_count} {report.traces_per_sec}")
