# Financial snapshot

The values in `data/financials.csv` were transcribed from the consolidated income statements in these FY2024 10-K filings. These filings include comparative figures for FY2022 and FY2023.

| Company | Filing | Fiscal year end |
| --- | --- | --- |
| Microsoft (MSFT) | https://www.sec.gov/Archives/edgar/data/789019/000095017024087843/msft-20240630.htm | June 30 |
| Alphabet (GOOGL) | https://www.sec.gov/Archives/edgar/data/1652044/000165204425000014/goog-20241231.htm | December 31 |
| Meta Platforms (META) | https://www.sec.gov/Archives/edgar/data/1326801/000132680125000017/meta-20241231.htm | December 31 |

Data dictionary: `company` is the ticker used in this project; `year` is the fiscal-year label; `fiscal_end` is the reporting period end; `revenue` and `rd` are reported amounts in USD millions; `source` points to the FY2024 filing containing the comparative statement. There are nine rows and 18 raw financial values. No external article text or full filing PDFs are bundled. This is a fixed historical snapshot, not an automated EDGAR ingestion pipeline. The source URLs are provided for independent verification.

Derived metrics: R&D share = R&D / revenue × 100; year-over-year growth = (current / previous − 1) × 100. Results are rounded to four decimal places. Growth for FY2022 is unsupported because FY2021 is not included. Fiscal-year dates differ across companies. No forecasts, market prices or personalized investment advice are produced.

For expansion, use the official SEC EDGAR API guidance: https://www.sec.gov/about/webmaster-frequently-asked-questions. Supply a valid identifying User-Agent, obey SEC request limits, retain source accession numbers and reporting periods, and resolve duplicate/restated observations before adding them to the dataset. Do not silently overwrite the evaluation snapshot.
