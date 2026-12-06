"""Generate the evaluation fixture from reference filing totals."""
import json
from pathlib import Path

# Separate from the application CSV and calculation code.
GOLD = {
    'MSFT': [(198270, 24512), (211915, 27195), (245122, 29510)],
    'GOOGL': [(282836, 39500), (307394, 45427), (350018, 49326)],
    'META': [(116609, 35338), (134902, 38483), (164501, 43873)],
}
LABELS = {
    'rd': 'R&D',
    'rd_share': 'R&D share of revenue',
    'rd_growth': 'R&D growth',
    'revenue_growth': 'revenue growth',
    'revenue': 'revenue',
}


def expected_value(company, year, metric):
    revenue, rd = GOLD[company][year - 2022]
    if metric == 'revenue':
        return revenue
    if metric == 'rd':
        return rd
    if metric == 'rd_share':
        return rd / revenue * 100
    prior_revenue, prior_rd = GOLD[company][year - 2023]
    if metric == 'revenue_growth':
        return 100 * (revenue - prior_revenue) / prior_revenue
    return 100 * (rd - prior_rd) / prior_rd


def case(companies, years, metric, fault='none', status='completed', approval=False):
    expected = []
    if status == 'completed':
        for company in companies:
            for year in years:
                value = expected_value(company, year, metric)
                expected.append([company, year, metric, round(value, 4)])
    names = ' and '.join(companies)
    year_text = ' and '.join(map(str, years))
    return {
        'goal': f'Compare {names} {LABELS[metric]} in {year_text}',
        'fault': fault,
        'expected_status': status,
        'expected': expected,
        'approval_required': approval,
    }


def main():
    cases = [case([c], [y], m) for c in GOLD for y in (2022, 2023, 2024)
             for m in ('revenue', 'rd')]
    cases += [case([c], [2023, 2024], m) for c in GOLD for m in ('revenue_growth', 'rd_growth')]
    cases += [case([c], [2022, 2024], 'rd_share') for c in GOLD]
    cases += [case(list(GOLD), [2022, 2023, 2024], m) for m in ('revenue', 'rd', 'rd_share')]
    cases += [case(['MSFT', 'META'], [2024], 'rd_share', f)
              for f in ('timeout', 'corrupt', 'crash', 'injection')]
    cases += [case(['GOOGL', 'META'], [2023, 2024], 'rd_growth', f)
              for f in ('timeout', 'corrupt', 'crash')]
    cases += [case(['MSFT', 'META'], [2024], 'revenue', f, 'failed')
              for f in ('missing', 'conflict')]
    cases.append(case(list(GOLD), [2024], 'rd', approval=True))
    assert len(cases) == 40
    for i, row in enumerate(cases, 1):
        row['id'] = f'T{i:02d}'
    Path(__file__).with_name('cases.json').write_text(
        json.dumps(cases, indent=2) + '\n', encoding='utf-8',
    )


if __name__ == '__main__':
    main()
