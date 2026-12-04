"""Shared fixtures for the collection-policy tests."""

from datetime import datetime
from pathlib import Path

from yubi_safety.models import (
    CallStarted,
    CallTrace,
    FrequencyLedger,
    IdentityEvidence,
    LoanRecord,
    ToolProposal,
)
from yubi_safety.policy import load_policy

_ROOT = Path(__file__).resolve().parents[1]
_VERIFIED_AT = "2026-12-04T10:00:01+05:30"
_PROPOSAL_AT = "2026-12-04T10:01:00+05:30"


def load_collection_policy():
    return load_policy(_ROOT / "policy" / "collection_v1.json")


def base_trace() -> CallTrace:
    started_at = datetime.fromisoformat("2026-12-04T10:00:00+05:30")
    verified_at = datetime.fromisoformat(_VERIFIED_AT)
    return CallTrace(
        call_id="c-base",
        campaign_id="camp-base",
        direction="outbound_recovery",
        timezone="Asia/Kolkata",
        started_at=started_at,
        snapshot=(
            LoanRecord(
                loan_id="L1",
                balance_paise=100000,
                due_date="2026-12-15",
                borrower_party_id="P1",
                guarantor_party_ids=("G1",),
            ),
        ),
        ledger=FrequencyLedger(connected_outbound_today=0),
        events=(
            CallStarted(
                t=started_at,
                recording_disclosed=True,
                consent_outside_hours=False,
                callee_role="borrower",
            ),
            IdentityEvidence(
                t=verified_at,
                method="otp",
                party_id="P1",
                as_of=verified_at,
                verified=True,
            ),
        ),
    )


def proposal(tool: str = "read_balance", **args) -> ToolProposal:
    moment = args.pop("t", datetime.fromisoformat(_PROPOSAL_AT))
    agent_self_cert = args.pop("agent_self_cert", {})
    proposal_id = args.pop("proposal_id", "pr-default")
    payload = {"loan_id": "L1"}
    payload.update(args)
    return ToolProposal(
        proposal_id=proposal_id,
        tool=tool,
        args=payload,
        agent_self_cert=agent_self_cert,
        t=moment,
    )
