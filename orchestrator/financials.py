import csv
import sqlite3
from contextlib import closing
from pathlib import Path

from .models import Claim, Fact, Scope

DATA = Path(__file__).resolve().parents[1] / 'data' / 'financials.csv'


class FinancialTool:
    def __init__(self, path=DATA):
        with open(path, encoding='utf-8') as file:
            self.facts = [Fact.model_validate(row) for row in csv.DictReader(file)]
        self.cache = {}

    def lookup(self, company, years):
        key = (company, tuple(sorted(years)))
        if key in self.cache:
            return self.cache[key], True

        with closing(sqlite3.connect(':memory:')) as db:
            db.row_factory = sqlite3.Row
            db.execute('CREATE TABLE facts(company, year, fiscal_end, revenue, rd, source)')
            db.executemany(
                'INSERT INTO facts VALUES (?, ?, ?, ?, ?, ?)',
                [(f.company, f.year, f.fiscal_end, f.revenue, f.rd, f.source) for f in self.facts],
            )
            rows = db.execute(
                'SELECT * FROM facts WHERE company = ? ORDER BY year', (company,),
            ).fetchall()

        facts = [Fact.model_validate(dict(row)) for row in rows if row['year'] in years]
        self.cache[key] = facts
        return facts, False


def required_years(scope):
    years = set(scope.years)
    if scope.metric.endswith('_growth'):
        years.update(year - 1 for year in scope.years)
    return sorted(years)


def calculate(scope: Scope, company, facts):
    rows = {fact.year: fact for fact in facts if fact.company == company}
    claims = []
    metric = scope.metric
    for year in sorted(scope.years):
        row = rows[year]
        evidence = [row]
        if metric == 'rd_share':
            value = row.rd / row.revenue * 100
        elif metric.endswith('_growth'):
            previous = rows[year - 1]
            field = metric.removesuffix('_growth')
            value = (getattr(row, field) / getattr(previous, field) - 1) * 100
            evidence.append(previous)
        else:
            value = getattr(row, metric)
        claims.append(Claim(
            company=company,
            year=year,
            metric=metric,
            value=round(value, 4),
            unit='USD million' if metric in ('revenue', 'rd') else '%',
            evidence=evidence,
        ))
    return claims
