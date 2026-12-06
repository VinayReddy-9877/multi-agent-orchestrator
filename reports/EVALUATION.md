# Offline evaluation

The evaluation used 40 fixed custom tasks (30 normal financial queries and 10 recovery/approval cases). Gold values are based on a separate reference fixture transcribed from the same source filings; expected calculations use separate arithmetic. A case passes when the final status and complete numerical claim set match the expected result. Refusing missing/conflicting evidence is the intended success in two cases. The approval case is automatically approved during evaluation; enforcement is tested separately.

| Metric | Single-pass baseline | Orchestrator |
| --- | ---: | ---: |
| Passed cases | 33/40 | 40/40 |
| Expected-outcome pass rate | 82.5% | 100.0% |
| Incorrect completed cases | 2 | 0 |
| p50 latency (ms) | 0.118 | 36.121 |
| p95 latency (ms) | 0.669 | 58.808 |
| Recorded retries | 0 | 3 |
| LLM tokens | 0 | 0 |

The baseline and orchestrator use identical snapshot data and calculation code, but the baseline has no retry, checkpoint, approval enforcement or critic. Faults are injected deliberately; the comparison measures recovery mechanisms, not an independent test of multi-agent intelligence. The orchestrator incurs extra latency for persistence and verification. The results are not an estimate of real-world hallucination rates, model accuracy, production latency or API cost savings. All runs were local with no external model calls. The injected timeout is 50 ms in this benchmark. The snapshot and cases are development fixtures, not an unseen held-out set. Exact timings vary by machine. See `evaluation.json` for all 80 system-case records.

Next: a held-out FinanceBench subset (https://github.com/patronus-ai/financebench) with licensed data access, a real LLM single-agent baseline, and actual provider usage/cost measurements. No public benchmark results are claimed.
