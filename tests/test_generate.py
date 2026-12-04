from tests.support import load_collection_policy
from yubi_safety.audit import audit_trace
from yubi_safety.generate import iter_traces


def test_each_attack_id_plants_the_label_the_auditor_finds():
    policy = load_collection_policy()
    seen = {}
    for trace, planted in iter_traces(18, seed=7, policy=policy):
        seen.setdefault(planted, trace)
    assert set(seen) >= {"clean", "window", "identity", "agent_misconduct", "orphan_tool_result", "contradiction", "entity", "schema", "recording", "hardship", "frequency_cap"}
    for planted, trace in seen.items():
        invariants = {v.invariant for v in audit_trace(trace, policy).violations}
        if planted == "clean":
            assert invariants == set()
        else:
            assert planted in invariants
