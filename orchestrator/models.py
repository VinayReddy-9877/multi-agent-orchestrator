from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

Company = Literal['MSFT', 'GOOGL', 'META']
Metric = Literal['revenue', 'rd', 'rd_share', 'revenue_growth', 'rd_growth']
Fault = Literal['none', 'timeout', 'missing', 'corrupt', 'injection', 'crash', 'conflict']


class Scope(BaseModel):
    model_config = ConfigDict(extra='forbid')
    companies: list[Company] = Field(min_length=1, max_length=3)
    years: list[int] = Field(min_length=1, max_length=3)
    metric: Metric

    @model_validator(mode='after')
    def check_scope(self):
        if len(set(self.companies)) != len(self.companies) or len(set(self.years)) != len(self.years):
            raise ValueError('Duplicate company or year')
        if not set(self.years) <= {2022, 2023, 2024}:
            raise ValueError('Snapshot covers FY2022–2024 only')
        if self.metric.endswith('_growth') and min(self.years) < 2023:
            raise ValueError('Growth needs a prior year in the snapshot')
        return self


class Request(BaseModel):
    model_config = ConfigDict(extra='forbid')
    goal: str = Field(min_length=5, max_length=1000)
    scope: Scope | None = None
    planner: Literal['rules', 'llm'] = 'rules'
    approval_required: bool = False
    fault: Fault = 'none'
    parallel: bool = True
    token_budget: int = Field(default=2500, ge=1, le=20000)


class Task(BaseModel):
    id: str
    agent: Literal['researcher', 'analyst', 'writer', 'critic']
    deps: list[str] = Field(default_factory=list)
    company: Company | None = None


class Graph(BaseModel):
    tasks: list[Task] = Field(min_length=1, max_length=20)

    @model_validator(mode='after')
    def validate_graph(self):
        by_id = {t.id: t for t in self.tasks}
        if len(by_id) != len(self.tasks):
            raise ValueError('Duplicate task ID')
        done = set()
        while len(done) < len(by_id):
            ready = {t.id for t in self.tasks if t.id not in done and set(t.deps) <= done}
            if not ready:
                raise ValueError('Cycle or unknown dependency')
            done.update(ready)
        return self


class Fact(BaseModel):
    model_config = ConfigDict(extra='forbid')
    company: Company
    year: int
    fiscal_end: str
    revenue: int
    rd: int
    source: str


class Claim(BaseModel):
    company: Company
    year: int
    metric: Metric
    value: float
    unit: Literal['USD million', '%']
    evidence: list[Fact] = Field(min_length=1)


class Report(BaseModel):
    claims: list[Claim]
    limitation: str = 'Historical fiscal years, not calendar-aligned. Values are not live market data.'
