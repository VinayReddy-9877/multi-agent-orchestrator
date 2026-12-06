import os
import re

from .models import Graph, Scope, Task

COMPANY_PATTERNS = {
    'MSFT': r'\b(msft|microsoft)\b',
    'GOOGL': r'\b(googl|google|alphabet)\b',
    'META': r'\b(meta|facebook)\b',
}


def parse_goal(goal):
    text = goal.lower()
    companies = [ticker for ticker, pattern in COMPANY_PATTERNS.items()
                 if re.search(pattern, text)]
    years = sorted(set(map(int, re.findall(r'\b20\d{2}\b', text))))
    if len(years) == 2 and re.search(r'20\d{2}\s*(?:-|–|to|through)\s*20\d{2}', text):
        if years[0] < 2022 or years[-1] > 2024:
            raise ValueError('Unsupported year range')
        years = list(range(years[0], years[-1] + 1))
    if not companies or not years:
        raise ValueError('Specify supported companies and fiscal years')
    return Scope(companies=companies, years=years, metric=parse_metric(text))


def parse_metric(text):
    unsupported = r'\b(latest|today|current|forecast|predict|profit|pricing|margin|risk|stock|price|cash flow|earnings)\b'
    if re.search(unsupported, text):
        raise ValueError('Unsupported goal: use historical revenue, R&D, growth, or R&D share')

    rd = bool(re.search(r'\br&d\b|research and development|\brd\b', text))
    revenue = 'revenue' in text
    growth = 'growth' in text or 'yoy' in text
    if rd and ('share' in text or 'intensity' in text or '% of revenue' in text):
        return 'rd_share'
    if rd and revenue:
        raise ValueError('Select one metric per run')
    if rd or revenue:
        return ('rd' if rd else 'revenue') + ('_growth' if growth else '')
    raise ValueError('Choose revenue, R&D, R&D share, or growth')


async def plan_scope(request):
    if request.scope:
        return request.scope, {'tokens': 0, 'model': None}
    if request.planner == 'rules':
        return parse_goal(request.goal), {'tokens': 0, 'model': None}
    return await plan_with_model(request)


async def plan_with_model(request):
    if request.token_budget < 1500:
        raise ValueError('LLM planning requires a budget of at least 1500 tokens')

    from openai import AsyncOpenAI

    model = os.environ['OPENAI_MODEL']
    instructions = (
        'Return a JSON object with companies (MSFT, GOOGL, META), years (2022–2024), '
        'metric (revenue, rd, rd_share, revenue_growth, rd_growth). '
        'Return an error object for unsupported or ambiguous goals. Do not change the user goal.'
    )
    async with AsyncOpenAI(timeout=20, max_retries=0) as client:
        response = await client.chat.completions.create(
            model=model,
            response_format={'type': 'json_object'},
            max_completion_tokens=400,
            messages=[
                {'role': 'system', 'content': instructions},
                {'role': 'user', 'content': request.goal},
            ],
        )

    tokens = response.usage.total_tokens if response.usage else None
    if tokens is None or tokens > request.token_budget:
        raise ValueError('Token budget exceeded or usage unavailable')
    scope = Scope.model_validate_json(response.choices[0].message.content or '{}')
    expected = parse_goal(request.goal)
    if (set(scope.companies) != set(expected.companies)
            or set(scope.years) != set(expected.years)
            or scope.metric != expected.metric):
        raise ValueError('Model plan disagrees with supported goal parser')
    return scope, {'tokens': tokens, 'model': model}


def build_graph(scope):
    tasks = []
    for company in scope.companies:
        research_id = f'research_{company}'
        tasks.append(Task(id=research_id, agent='researcher', company=company))
        tasks.append(Task(id=f'analyze_{company}', agent='analyst',
                          company=company, deps=[research_id]))
    tasks.append(Task(id='write', agent='writer',
                      deps=[f'analyze_{company}' for company in scope.companies]))
    tasks.append(Task(id='verify', agent='critic', deps=['write']))
    return Graph(tasks=tasks)
