import asyncio
from pathlib import Path
import pytest
from pydantic import ValidationError
from orchestrator.models import Graph, Task, Request, Scope
from orchestrator.planner import parse_goal, build_graph
from orchestrator.financials import FinancialTool, calculate
from orchestrator.store import Store
from orchestrator.engine import Engine

GOAL='Compare Microsoft and Alphabet R&D share of revenue in 2022–2024'

@pytest.fixture
def engine(tmp_path):
    return Engine(Store(tmp_path/'runs.db'),timeout=.05)


def execute(engine, **kwargs):
    run=engine.store.create(Request(goal=GOAL,**kwargs))
    return asyncio.run(engine.execute(run['id']))


def test_plan():
    scope=parse_goal(GOAL)
    assert scope.metric=='rd_share' and scope.years==[2022,2023,2024]
    assert len(build_graph(scope).tasks)==6

@pytest.mark.parametrize('goal',['Microsoft revenue latest','Microsoft revenue 2025','Microsoft revenue growth 2022','Microsoft and Alphabet R&D and revenue 2024','Microsoft stock price 2024','unknown company revenue 2024'])
def test_unsupported(goal):
    with pytest.raises(ValueError): parse_goal(goal)


def test_cycles():
    with pytest.raises(ValidationError): Graph(tasks=[Task(id='x',agent='writer',deps=['x'])])


def test_unknown_dependency():
    with pytest.raises(ValidationError): Graph(tasks=[Task(id='x',agent='writer',deps=['z'])])


def test_duplicate_ids():
    with pytest.raises(ValidationError): Graph(tasks=[Task(id='x',agent='writer'),Task(id='x',agent='critic')])


def test_exact_financials():
    scope=Scope(companies=['MSFT'],years=[2024],metric='rd')
    facts,_=FinancialTool().lookup('MSFT',[2024])
    assert calculate(scope,'MSFT',facts)[0].value==29510


def test_growth():
    scope=Scope(companies=['META'],years=[2024],metric='revenue_growth')
    facts,_=FinancialTool().lookup('META',[2023,2024])
    assert calculate(scope,'META',facts)[0].value==pytest.approx(21.940,abs=.002)


def test_cache():
    tool=FinancialTool()
    assert not tool.lookup('META',[2024])[1]
    assert tool.lookup('META',[2024])[1]


def test_success(engine):
    r=execute(engine)
    assert r['status']=='completed' and len(r['report']['claims'])==6
    assert r['outputs']['verify']['passed']
    assert all(c['evidence'][0]['source'].startswith('https://www.sec.gov/') for c in r['report']['claims'])

@pytest.mark.parametrize('fault,event',[('timeout','retry'),('injection','guardrail'),('corrupt','replanned')])
def test_recovery(engine,fault,event):
    r=execute(engine,fault=fault)
    assert r['status']=='completed' and r['outputs']['verify']['passed']
    assert any(e['kind']==event for e in engine.store.events(r['id']))
    if fault=='corrupt': assert r['replans']==1

@pytest.mark.parametrize('fault',['missing','conflict'])
def test_fail_closed(engine,fault):
    r=execute(engine,fault=fault)
    assert r['status']=='failed' and r['report'] is None


def test_checkpoint_resume(engine):
    r=execute(engine,fault='crash')
    assert r['status']=='interrupted' and 'research_GOOGL' in r['outputs']
    recovered=asyncio.run(Engine(engine.store).execute(r['id']))
    assert recovered['status']=='completed'
    assert recovered['attempts']['research_GOOGL']==1


def test_approval(engine):
    r=execute(engine,approval_required=True)
    assert r['status']=='awaiting_approval' and 'write' not in r['outputs']
    r['approved']=True
    engine.store.save(r)
    assert asyncio.run(engine.execute(r['id']))['status']=='completed'


def test_parallel_order(engine):
    r=execute(engine)
    events=engine.store.events(r['id'])
    start=[e['task'] for e in events if e['kind']=='task_started']
    assert set(start[:2])=={'research_MSFT','research_GOOGL'}
    assert start[-2:]==['write','verify']
    first_completion=next(i for i,e in enumerate(events) if e['kind']=='task_completed')
    assert len([e for e in events[:first_completion] if e['kind']=='task_started'])==2


def test_serial_order(engine):
    r=execute(engine,parallel=False)
    assert r['status']=='completed'
    events=engine.store.events(r['id'])
    first_completion=next(i for i,e in enumerate(events) if e['kind']=='task_completed')
    assert len([e for e in events[:first_completion] if e['kind']=='task_started'])==1


def test_retry_bound(engine):
    def fail(*args): raise OSError('down')
    engine.tool.lookup=fail
    r=execute(engine)
    assert r['status']=='failed'
    assert len([e for e in engine.store.events(r['id']) if e['kind']=='retry'])==4


def test_token_budget(engine):
    r=execute(engine,planner='llm',token_budget=1)
    assert r['status']=='failed'


def test_wrong_company_response(engine):
    original_lookup = engine.tool.lookup

    def wrong_company(company, years):
        return original_lookup('META', years)

    engine.tool.lookup = wrong_company
    run = execute(engine)
    assert run['status'] == 'failed'
    assert run['report'] is None


def test_resume_rejected_checkpoint(engine):
    run = execute(engine)
    expected = [dict(claim) for claim in run['report']['claims']]
    run['status'] = 'interrupted'
    run['report'] = None
    run['outputs']['write']['claims'][0]['value'] += 100
    run['outputs']['verify'] = {'passed': False, 'errors': ['Value mismatch']}
    engine.store.save(run)

    recovered = asyncio.run(Engine(engine.store).execute(run['id']))
    assert recovered['status'] == 'completed'
    assert recovered['outputs']['verify']['passed']
    assert recovered['replans'] == 1
    assert recovered['report']['claims'] == expected
