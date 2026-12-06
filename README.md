# Orchestrator — Multi-Agent Financial Intelligence

Orchestrator automates historical financial comparisons using a task graph, concurrent research tasks, numerical verification and persistent run state. It accepts a financial research question and returns a structured report with source references.

The default workflow runs locally without an API key. The planner and four worker roles use deterministic Python; an optional OpenAI integration supports scope extraction.

## Business problem

A competitive intelligence analyst comparing technology companies needs to collect financial figures from annual filings, calculate comparable metrics and check every reported number. For a comparison across three companies and three years, even a single metric requires nine company-year results. Missing records, incorrect calculations or interrupted processing can delay the report or produce misleading findings.

Orchestrator breaks this work into separate research and analysis tasks, runs independent tasks concurrently, and combines their outputs only after the required tasks finish. A verifier checks the final claims against the source snapshot. If processing is interrupted, completed task outputs can be reused rather than starting the entire workflow again.

**Scope:** Historical revenue, R&D expenditure, year-over-year growth and R&D as a percentage of revenue for Microsoft, Alphabet and Meta (FY2022–2024). This is a local research prototype, not a live financial data service or investment recommendation system.

## Architecture

```mermaid
flowchart TD
    Q[Financial research question] --> P[Planner: companies, years, metric]
    P --> G[Pydantic: validate scope and task DAG]
    G --> E[Async execution engine]
    E --> R1[Research: Microsoft]
    E --> R2[Research: Alphabet]
    E --> R3[Research: Meta]
    subgraph Research[Independent company branches]
        R1 --> A1[Analyze Microsoft]
        R2 --> A2[Analyze Alphabet]
        R3 --> A3[Analyze Meta]
    end
    D[(SEC financial snapshot)] --> T[SQL lookup and cache]
    T -.-> R1
    T -.-> R2
    T -.-> R3
    A1 --> H{Approval required?}
    A2 --> H
    A3 --> H
    H -->|No| W[Writer: combine claims]
    H -->|Yes| U[Human approval]
    U -->|Approved| W
    U -->|Rejected| F[Stop without report]
    W --> V[Verifier: check values and evidence]
    D -.-> V
    V -->|Pass| O[Verified JSON report]
    V -->|First rejection| W
    V -->|Second rejection| F
    E <-->|Checkpoint and restore| S[(SQLite run state)]
    E --> L[(Execution events)]
```

The diagram shows a three-company request. A directed acyclic graph (DAG) describes which tasks must finish before others can begin. The feedback arrow represents a bounded repair loop managed by the engine, not a cycle inside the DAG.

| Component | Responsibility |
| --- | --- |
| Planner | Extracts the companies, years and one metric; creates and validates the DAG. |
| Execution engine | Schedules ready tasks with `asyncio.gather`, manages retries, timeouts and checkpoints. |
| Researcher | Retrieves company records using parameterized SQL; rejects incomplete or unexpected records. |
| Analyst | Calculates the requested financial metric and attaches source evidence. |
| Writer | Combines the company-level claims into a structured report. |
| Verifier | Recalculates the expected claims from the source snapshot and checks values, evidence and completeness. |
| SQLite store | Saves task outputs, run status and execution events. |

For three companies, the DAG contains eight tasks: three research tasks, three analysis tasks, one writer and one verifier. The engine runs ready tasks in batches; the writer waits until all company analyses finish. Human approval is an optional execution gate before writing, not a separate DAG node.

### Failure handling

```mermaid
flowchart TD
    A[Run ready task] --> B{Result}
    B -->|Success| C[Save output to SQLite]
    C --> D[Schedule remaining tasks]
    B -->|Timeout or transient error| E{Retries left?}
    E -->|Yes| A
    E -->|No| F[Fail run]
    B -->|Missing or conflicting evidence| F
    B -->|Simulated interruption| G[Save interrupted state]
    G --> H[Resume from checkpoint]
    H --> D
```

- Transient failures allow up to two retries after the initial attempt. Successful sibling tasks are saved even if another task fails.
- On resume, tasks with saved outputs are skipped.
- A rejected report is regenerated once from existing validated analysis. A second rejection ends the run without releasing the report.
- Execution events record task starts, completions, retries, tool calls and elapsed time. The HTTP API can stream these events using Server-Sent Events (SSE).

## Data

The bundled [financial snapshot](data/financials.csv) contains nine company-year records and 18 reported financial amounts, manually transcribed from three FY2024 SEC 10-K filings. Amounts are in USD millions.

| Company | Fiscal years | Source |
| --- | --- | --- |
| Microsoft (MSFT) | 2022–2024 | [SEC filing](https://www.sec.gov/Archives/edgar/data/789019/000095017024087843/msft-20240630.htm) |
| Alphabet (GOOGL) | 2022–2024 | [SEC filing](https://www.sec.gov/Archives/edgar/data/1652044/000165204425000014/goog-20241231.htm) |
| Meta (META) | 2022–2024 | [SEC filing](https://www.sec.gov/Archives/edgar/data/1326801/000132680125000017/meta-20241231.htm) |

Microsoft's fiscal year ends in June; Alphabet's and Meta's end in December. Growth calculations require a prior year in the snapshot, so growth is supported for FY2023–2024. See [data definitions and provenance](DATA_SOURCE.md).

## Example execution

**Question:** Compare Microsoft, Alphabet and Meta R&D share of revenue in 2022–2024.

**Calculation:** R&D share = reported R&D expenditure / reported revenue × 100.

| Company | FY2022 | FY2023 | FY2024 |
| --- | ---: | ---: | ---: |
| Microsoft | 12.36% | 12.83% | 12.04% |
| Alphabet | 13.97% | 14.78% | 14.09% |
| Meta | 30.30% | 28.53% | 26.67% |

The recorded run completed all eight tasks and returned nine verified claims, each with its original financial record and SEC source URL. Meta had the highest reported R&D share in all three fiscal years, although its share declined over the period. These figures measure spending intensity, not research productivity.

[Full example JSON output](reports/example_run.json)

## Evaluation and testing

The evaluation compares the orchestrator against a single-pass workflow on 40 fixed offline cases: 30 normal financial queries and 10 recovery or approval cases. Both systems use the same dataset and calculation code. The baseline has no retry, checkpoint recovery, approval enforcement or final report verification.

| Metric | Single-pass baseline | Orchestrator |
| --- | ---: | ---: |
| Expected outcomes matched | 33/40 | 40/40 |
| Pass rate | 82.5% | 100% |
| Incorrect completed cases | 2 | 0 |
| Median latency | 0.118 ms | 36.121 ms |
| P95 latency | 0.669 ms | 58.808 ms |
| Retries recorded | 0 | 3 |
| LLM tokens | 0 | 0 |

A case passes only when the final status and numerical claims match the reference expectations. Cases designed to reject missing or conflicting evidence count as passes if the system refuses to release a report. The orchestrator matched seven more expected outcomes than the baseline, with additional latency from persistence and verification.

**Latest local execution:** 28 automated tests passed in 1.09 seconds on Python 3.13.5. The CLI comparison, corrupted-report recovery, simulated interruption/resume and running HTTP API smoke test also passed.

These results measure controlled workflow behavior on a fixed development dataset with injected faults. They are not held-out benchmark scores, live LLM accuracy, general hallucination rates or production latency measurements.

[Evaluation method](reports/EVALUATION.md) · [Case-level results](reports/evaluation.json) · [Execution log](reports/test_results.txt)

## Technology stack

| Technology | Use in the project |
| --- | --- |
| Python, asyncio | Task graph execution and concurrency |
| Pydantic | Validation of requests, graphs and financial records |
| SQLite, SQL | Run persistence and financial data lookup |
| FastAPI, SSE | Job submission, approval, status and execution events |
| pytest | Unit and integration tests |
| OpenAI API (optional) | Structured scope extraction |
| MCP (optional example) | Financial tool over stdio |
| Docker, GitHub Actions | Container and CI configuration |

## Repository structure

```text
orchestrator/
├── orchestrator/
│   ├── planner.py       # Scope and task graph
│   ├── engine.py        # Execution and recovery
│   ├── agents.py        # Four worker roles
│   ├── financials.py    # Data lookup and calculations
│   ├── models.py        # Validation schemas
│   ├── store.py         # State and events
│   ├── api.py           # HTTP endpoints
│   ├── __main__.py      # Command-line execution
│   └── integrations/   # Optional MCP examples
├── data/               # Financial snapshot
├── evals/              # Test cases and baseline runner
├── tests/              # Core and API tests
├── reports/            # Recorded execution and evaluation results
├── .github/workflows/  # CI configuration
├── requirements.txt
├── Dockerfile
├── compose.yaml
├── DATA_SOURCE.md
└── DESIGN.md
```

## Run locally

Requires Python 3.10 or later. Run from the repository root.

Windows (PowerShell):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

macOS or Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Run the financial comparison and evaluation:

```bash
python -m orchestrator "Compare Microsoft, Alphabet and Meta R&D share of revenue in 2022-2024"
python -m pytest -q
python -m evals.run
```

The default workflow needs no API key. To exercise report repair and resume:

```bash
python -m orchestrator --fault corrupt
python -m orchestrator --fault crash
python -m orchestrator --resume RUN_ID
```

Replace `RUN_ID` with the ID printed by the interrupted run. Use the same working directory to access the persisted state. Evaluation timings will vary by machine.

## Design decisions and limitations

- The custom scheduler makes dependency handling and recovery explicit without a framework. SQLite supports local, single-process execution; exactly-once execution is not guaranteed.
- The worker roles are deterministic functions, not independently reasoning LLM agents. The optional LLM planner is constrained by the same scope validation.
- The verifier and analyst share the calculation helper; the evaluation uses separate reference arithmetic. Report repair reuses the graph rather than generating a new plan.
- Strict tool-response schemas reject unexpected fields but do not establish broad prompt-injection resistance.
- Live OpenAI calls, MCP transport, Docker deployment and hosted CI have not been verified. Live filing ingestion, vector memory, LangGraph, distributed workers and public benchmark evaluation are outside the current implementation.

[Further design notes](DESIGN.md)

## Author

K VINAY REDDY
