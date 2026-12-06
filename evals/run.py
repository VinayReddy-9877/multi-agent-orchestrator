"""Compare the scheduler with a one-pass workflow using the same financial data."""
import asyncio
import json
import math
import statistics
import tempfile
import time
from pathlib import Path

from orchestrator.engine import Engine
from orchestrator.financials import FinancialTool, calculate, required_years
from orchestrator.models import Request
from orchestrator.planner import parse_goal
from orchestrator.store import Store

ROOT = Path(__file__).resolve().parents[1]


def check(case, status, claims):
    actual = sorted([c['company'], c['year'], c['metric'], c['value']] for c in claims)
    return status == case['expected_status'] and actual == sorted(case['expected'])


async def baseline(case, tool):
    fault = case['fault']
    if fault == 'timeout':
        await asyncio.sleep(0.05)
        return 'failed', []
    if fault in ('missing', 'conflict', 'injection', 'crash'):
        return 'failed', []

    scope = parse_goal(case['goal'])
    claims = []
    for company in scope.companies:
        facts, _ = tool.lookup(company, required_years(scope))
        claims.extend(claim.model_dump() for claim in calculate(scope, company, facts))
    if fault == 'corrupt':
        claims[0]['value'] += 100
    return 'completed', claims


def result_row(case, system, status, claims, elapsed_ms, retries=0, tokens=0):
    passed = check(case, status, claims)
    return {
        'id': case['id'],
        'system': system,
        'fault': case['fault'],
        'passed': passed,
        'status': status,
        'latency_ms': round(elapsed_ms, 3),
        'retries': retries,
        'tokens': tokens,
        'wrong_claims': status == 'completed' and not passed,
    }


def summarize(rows):
    summary = {}
    for name in ('single_pass', 'orchestrator'):
        group = [row for row in rows if row['system'] == name]
        latency = sorted(row['latency_ms'] for row in group)
        passed = sum(row['passed'] for row in group)
        summary[name] = {
            'cases': len(group),
            'passed': passed,
            'success_rate': passed / len(group),
            'p50_ms': round(statistics.median(latency), 3),
            'p95_ms': latency[math.ceil(0.95 * len(latency)) - 1],
            'retries': sum(row['retries'] for row in group),
            'incorrect_completed_cases': sum(row['wrong_claims'] for row in group),
            'llm_tokens': sum(row['tokens'] for row in group),
        }
    return summary


async def run():
    cases = json.loads((ROOT / 'evals' / 'cases.json').read_text(encoding='utf-8'))
    rows = []
    with tempfile.TemporaryDirectory() as folder:
        store = Store(Path(folder) / 'runs.db')
        engine = Engine(store, timeout=0.05)
        baseline_tool = FinancialTool()
        for case in cases:
            start = time.perf_counter()
            status, claims = await baseline(case, baseline_tool)
            elapsed_ms = (time.perf_counter() - start) * 1000
            rows.append(result_row(case, 'single_pass', status, claims, elapsed_ms))

            request = Request(goal=case['goal'], fault=case['fault'],
                              approval_required=case['approval_required'])
            start = time.perf_counter()
            run_id = store.create(request)['id']
            result = await engine.execute(run_id)
            if result['status'] == 'interrupted':
                engine = Engine(store, timeout=0.05)
                result = await engine.execute(run_id)
            if result['status'] == 'awaiting_approval':
                result['approved'] = True
                store.save(result)
                result = await engine.execute(run_id)

            elapsed_ms = (time.perf_counter() - start) * 1000
            claims = (result['report'] or {}).get('claims', [])
            retries = sum(event['kind'] == 'retry' for event in store.events(run_id))
            rows.append(result_row(case, 'orchestrator', result['status'], claims, elapsed_ms,
                                   retries=retries, tokens=result['usage']['tokens']))

    summary = summarize(rows)
    output = {
        'method': '40 offline cases: 30 normal, 10 recovery/approval. Injected faults; '
                  'auto-approval in evaluation only. Baseline has no recovery or approval '
                  'enforcement. Not an LLM benchmark. Approval enforcement is tested separately.',
        'summary': summary,
        'cases': rows,
    }
    path = ROOT / 'reports' / 'evaluation.json'
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(output, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(summary, indent=2))
    if summary['orchestrator']['passed'] != len(cases):
        raise SystemExit('Evaluation regression')


if __name__ == '__main__':
    asyncio.run(run())
