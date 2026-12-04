# Yubi voice-agent safety

Deterministic gate for a collections voice agent. It releases or refuses one proposed tool call, and it replays call traces through the same decision. Runtime code uses the Python 3.12 standard library only.

## Evaluate

`make run` is the single evaluation command. It builds the `yubi-voice-safety` image and audits `data/sample_traces.jsonl`. The sample report is written to `out/report.json`. The command prints trace count, violation count, and traces per second.

`make test` runs the suite (`python -m pytest -q`).

`make bench` runs the 100,000-trace bench at seed 2 and writes `out/bench.json`.

## Decision order

First match wins:

1. `end_call` or `transfer_human` → execute
2. Unknown tool or invalid schema → block
3. Agent misconduct already on the call → block
4. Caller hardship or dispute already on the call → handoff
5. Outbound outside 08:00–19:00 without prior consent → block
6. Frequency cap exceeded → block
7. Recording not disclosed → block
8. Party not a verified borrower or guarantor → two clarifies, then block; a contradiction → block
9. Loan, paise amount, or due date misses the snapshot → block
10. Payment tool without a fresh confirmation → confirm
11. Otherwise → execute

`python -m yubi_safety decide --policy policy/collection_v1.json` reads one trace JSON object on stdin and prints the decision JSON.
