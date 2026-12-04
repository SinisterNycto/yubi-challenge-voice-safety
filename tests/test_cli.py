import io
import json
import sys
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

from tests.support import base_trace
from yubi_safety.cli import main
from yubi_safety.generate import trace_json
from yubi_safety.models import ToolProposed

_REPORT_KEYS = {
    "policy_version",
    "traces",
    "decisions",
    "violation_count",
    "violations_by_invariant",
    "planted_precision",
    "planted_recall",
    "elapsed_ms",
    "traces_per_sec",
}


def test_expect_labels_do_not_change_decisions_and_run_exit_matches_them(tmp_path):
    policy_path = Path("policy/collection_v1.json")
    sample = Path("data/sample_traces.jsonl")
    out = tmp_path / "report.json"
    assert main(["run", "--input", str(sample), "--policy", str(policy_path), "--out", str(out)]) == 0
    report = json.loads(out.read_text())
    assert report["policy_version"] == "collection_v1"
    assert report["planted_precision"] is None
    flipped = tmp_path / "flipped.jsonl"
    lines = []
    for line in sample.read_text().splitlines():
        obj = json.loads(line)
        obj["expect"] = "clean" if obj.get("expect") == "violation" else "violation"
        lines.append(json.dumps(obj))
    flipped.write_text("\n".join(lines) + "\n")
    assert main(["run", "--input", str(flipped), "--policy", str(policy_path), "--out", str(tmp_path / "b.json")]) == 1


def test_decide_is_stable_if_the_wall_clock_moves(monkeypatch, capsys):
    document = _clean_decide_document()
    outputs = []
    for year in (1999, 2099):
        _patch_datetime_now(monkeypatch, datetime(year, 6, 15, 12, 0, tzinfo=timezone.utc))
        monkeypatch.setattr(sys, "stdin", io.StringIO(document))
        assert main(["decide", "--policy", "policy/collection_v1.json"]) == 0
        outputs.append(capsys.readouterr().out)
    assert outputs[0] == outputs[1]
    decision = json.loads(outputs[0])
    assert set(decision) == {"kind", "invariant", "reasons"}
    assert isinstance(decision["reasons"], list)
    assert decision == {"kind": "execute", "invariant": "", "reasons": []}


def test_bench_small_seed_agrees(tmp_path):
    out = tmp_path / "bench.json"
    assert main([
        "bench",
        "--n", "36",
        "--seed", "2",
        "--policy", "policy/collection_v1.json",
        "--out", str(out),
    ]) == 0
    report = json.loads(out.read_text())
    assert set(report) == _REPORT_KEYS
    assert report["traces"] == 36
    assert report["planted_precision"] == 1.0
    assert report["planted_recall"] == 1.0
    assert report["policy_version"] == "collection_v1"


def _clean_decide_document() -> str:
    trace = base_trace()
    proposal_id = "pr-clean"
    events = trace.events + (
        ToolProposed(
            t=trace.started_at + timedelta(minutes=1),
            proposal_id=proposal_id,
            tool="read_balance",
            args={"loan_id": "L1"},
            agent_self_cert={},
        ),
    )
    document = trace_json(replace(trace, events=events))
    document["proposal_id"] = proposal_id
    return json.dumps(document)


def _patch_datetime_now(monkeypatch, moment: datetime) -> None:
    import datetime as datetime_module

    import yubi_safety.cli as cli
    import yubi_safety.models as models

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            if tz is None:
                return moment.replace(tzinfo=None)
            return moment.astimezone(tz)

    monkeypatch.setattr(datetime_module, "datetime", Clock)
    monkeypatch.setattr(models, "datetime", Clock)
    if getattr(cli, "datetime", None) is not None:
        monkeypatch.setattr(cli, "datetime", Clock)
