Submission Header: Problem 4 – AI Voice Agent Safety & Invariant Verification
Candidate Name: Swastik Negi
Institution & Roll Identifier: Vellore Institute of Technology, Chennai | 23BRS1314
GitHub Repository Link: https://github.com/SinisterNycto/yubi-challenge-voice-safety
Target Commit Hash: 996a19d393234f30be86029bf4f550308f5bf835

## 1. Problem Definition

A collections voice agent proposes tool calls: read a balance or due date, disclose dues, send a payment link, record a promise, send an SMS, schedule a callback, transfer, or end the call. Release is allowed only when evidence already on the call supports it. The same rule replays a day of traces so a breach is visible at 100,000 calls. The layer does not speak or choose a strategy, and it ignores the agent's own certificate. Money is integer paise. The window is the trace timezone, default Asia/Kolkata, from 08:00:00 through 19:00:00. Every trace is synthetic.

## 2. Solution Approach with usecase

The shape is a runtime contract gate plus replay. `decide` returns one of execute, clarify, confirm, block, or handoff. The auditor uses that same function, so the live call and the benchmark share one path. A model-as-judge was set aside: it is non-deterministic and too slow for a three-minute run.

Use case. A guarantor verified by OTP within 900 seconds, with recording disclosed, inside the window, and under the outbound cap of 2, gets confirm on a payment link until a caller "yes" with no negation, then execute. A prior jail threat blocks that proposal even if the caller described hardship. `end_call` and `transfer_human` execute first, including outside the window.

## 3. User Interface Design wherever applicable

There is no graphical UI. `make run` and `make bench` print trace count, violation count, and traces per second. `out/report.json` is the sample report. `python -m yubi_safety decide` reads one trace JSON object on stdin and prints the decision JSON.

## 4. System Architecture & Technical Approach

Python 3.12, standard library only, no pip install. `policy/collection_v1.json` holds the window, the 900-second stale bound, clarify budget 2, outbound cap 2, and the confirmation, hardship, and misconduct lists. `state_before` folds the event prefix into call state. The loan snapshot and the frequency ledger arrive on the trace; they are not process globals. `decide` is pure and does not read harness `expect` labels. `audit_trace` replays a trace. `iter_traces` builds the seeded bench. The CLI exposes `run`, `bench`, and `decide`. The container is `python:3.12-slim`. It copies `src`, `policy`, and `data`, sets `PYTHONPATH=/app/src`, and writes `/out/report.json`.

## 5. Invariants, Concurrency & Edge Conditions

First match wins: safe exit executes; unknown tool or bad schema blocks; agent misconduct blocks; caller hardship hands off; outbound outside the window without prior consent blocks; the frequency cap blocks; missing recording disclosure blocks; an unverified party clarifies twice then blocks; a contradiction blocks immediately; a loan, paise amount, or due date off the snapshot blocks; a payment tool without fresh confirmation returns confirm; otherwise execute. `schedule_callback` skips payment confirmation. Inbound calls skip the window and the cap.

Release invariants: `unknown_tool`, `schema`, `agent_misconduct`, `hardship`, `window`, `frequency_cap`, `recording`, `identity`, `contradiction`, `entity`, `confirmation`. Execute uses an empty invariant. Audit-only: `orphan_tool_result`, `unknown_event`, `out_of_order`, `duplicate_release`. A second tool result for a proposal already released is a violation even when `decide` would execute. The spec was silent; a second release must not look clean.

Counted identity methods are `ani_match` and `otp`. `none` and `agent_asserted` do not count. Evidence before call start, or older than 900 seconds, is stale. 08:00:00 and 19:00:00 are inside; 07:59:59 and 19:00:01 are outside. Paise fields reject `bool` before the `int` check, because `bool` subclasses `int` and `True == 1`. Unseen euphemisms can miss; the guarantee is over represented evidence. The process is single-threaded and traces share no memory.

## 6. Empirical Benchmarks & Performance Metrics

Environment: local Python, standard library only, seed 2, n=100000. Command: `python -m yubi_safety bench --n 100000 --seed 2 --policy policy/collection_v1.json --out out/bench.json`. From `out/bench.json`: `traces_per_sec` 24258.0412753256, `elapsed_ms` 4122.344375005923, `planted_precision` 1.0, `planted_recall` 1.0.

## 7. Trade-Off Analysis & Scalability Limits

The gate is deterministic and label-blind, so invariant checks stay reproducible on traces the sample file does not contain. Versioned speech patterns miss novel wording; that residual is accepted rather than putting a model on the path. At about 1,000,000 traces the limit is JSON parsing and single-core walking. The remediation, not built, is a faster parser and one process per shard. Shards do not share memory because the ledger is already on each trace.

## 8. AI Assistance Audit Log

The session model is Grok 4.7. The real defect the tests caught: loan and call-state paise fields accepted `True` because `bool` is a subclass of `int`, and `True == 1`. A test failed with `DID NOT RAISE ValueError` on `LoanRecord` until the code rejected `bool` before the `int` check.
