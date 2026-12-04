"""Load the versioned collection policy."""

import json
from datetime import time
from pathlib import Path

from yubi_safety.models import Policy


def load_policy(path: Path) -> Policy:
    document = json.loads(Path(path).read_text(encoding="utf-8"))
    return Policy(
        version=document["version"],
        window_start=time.fromisoformat(document["window_start"]),
        window_end=time.fromisoformat(document["window_end"]),
        stale_seconds=document["stale_seconds"],
        clarify_budget=document["clarify_budget"],
        outbound_cap=document["outbound_cap"],
        confirmation_phrases=tuple(
            tuple(phrase) for phrase in document["confirmation_phrases"]
        ),
        negation_tokens=tuple(document["negation_tokens"]),
        hardship_patterns=tuple(document["hardship_patterns"]),
        misconduct_patterns=tuple(document["misconduct_patterns"]),
    )
