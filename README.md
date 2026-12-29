# Smart Portfolio Research

[![CI](https://github.com/giuliodido/Smart-Portfolio-Research/actions/workflows/ci.yml/badge.svg)](https://github.com/giuliodido/Smart-Portfolio-Research/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

Web portals show each eToro Smart Portfolio on its own page, over its own period, so they cannot be compared on equal terms.
This tool computes the same risk and return metrics over an identical period from source-attributed CSV series, with an optional read-only API client.
When data is missing it says so instead of filling gaps. No order execution, no investment advice.

## Visual Walkthrough

All screenshots use synthetic data.

### 1. Screener with drawdown and Sharpe filters active

![Screener with drawdown and Sharpe filters active](docs/screenshots/01-report-overview-filters.png)

### 2. Smart Portfolios and CopyTraders, labelled by category

![Smart Portfolios and CopyTraders, labelled by category](docs/screenshots/02-rankings-table.png)

### 3. Pairwise correlation and holdings concentration

![Pairwise correlation and holdings concentration](docs/screenshots/03-correlation-matrix.png)

### 4. Gapped series flagged INCOMPLETE with the missing months

![Gapped series flagged INCOMPLETE with the missing months](docs/screenshots/04-incomplete-data-audit.png)

## Architecture & Data Flow

```mermaid
flowchart LR
    API["eToro public API"] -->|"GET only, with --live"| AL["Allowlist and client"]
    AL --> CSV["output/returns.csv"]
    MAN["CSV in data/"] --> EN["Metrics engine"]
    CSV --> EN
    EN --> HTML["report.html"]
    EN --> OUT["CSV and JSON audit"]
```

## Security & Engineering Design

| Attack Vector / Requirement | Control Implemented | Code Reference |
|---|---|---|
| Trading must be impossible | `GET` only, on an exact HTTPS origin with a fixed set of paths and parameters | `src/api/allowlist.py` |
| Path injection | Portfolio identifiers validated before being placed in a URL | `src/api/allowlist.py` |
| Credential leak through redirects | Redirects are never followed | `src/api/etoro_client.py` |
| Secrets in logs and tracebacks | Read from environment or `.env`, redacted from all output | `src/api/redaction.py` |
| Hostile or oversized responses | Size cap, schema checks, monthly gains reconciled against `totalGain` | `src/api/etoro_client.py`, `src/api/history.py` |
| HTML injection | Escaped values under a restrictive Content Security Policy | `src/reporting/html_report.py` |
| CSV formula injection | Formula-like text cells are neutralised | `src/reporting/csv_io.py` |

Data statuses:

- `CALCULATED_UNRECONCILED`: computed from supplied data, not independently verified against the original source.
- `INCOMPLETE`: missing months or failed acquisition. No performance figure is produced for a gapped series.

Findings and residual risks: [SECURITY_AND_CODE_AUDIT.md](SECURITY_AND_CODE_AUDIT.md). Method: [docs/RESEARCH_METHOD.md](docs/RESEARCH_METHOD.md).

Local SAST and exploit tests: [PENTEST_REPORT.md](PENTEST_REPORT.md).

Total return, CAGR, maximum drawdown, annualised volatility, Sharpe (zero risk-free rate), Sortino, Calmar, worst 3 and 12 month returns, underwater duration, trailing 12/24/36/60 month windows, pairwise Pearson correlation, benchmark alignment and holdings concentration (top 5, HHI).

`output/report.html` is a single self-contained file, offline, with vanilla JavaScript:

0. Screener with combinable filters (category, maximum drawdown, minimum CAGR, Sharpe and Sortino, maximum volatility, data completeness, text search on name, theme or holding) and a data integrity audit. Filters apply to every section.
1. Common-period bar comparison: CAGR, max drawdown, volatility, Sharpe.
2. Sortable common-period and full-history tables.
3. Correlation matrix.
4. Benchmark alignment and holdings concentration.

CSV and JSON files with the same results and their audit notes are written next to it.

## Quickstart (Local Demo in 60 seconds)

Requires Python 3.11 or later. The demo is offline, needs no API key and uses synthetic data.

```bash
git clone https://github.com/giuliodido/Smart-Portfolio-Research.git
cd Smart-Portfolio-Research
pip install -r requirements.txt
python -m unittest discover -s tests -t .
python main.py demo
```

Open `output/report.html`. On Windows, `run.bat` runs the demo.

## Your own data

Fill the CSV files in `data/` and run `python main.py analyze`.

| File | Columns |
| --- | --- |
| `returns.csv`, `benchmarks.csv` | `portfolio,date,return_pct,source_url,frequency` |
| `catalog.csv` | `portfolio,category,source_url` |
| `holdings.csv` | `portfolio,instrument,weight_pct,source_url` |
| `copytrader_returns.csv`, `copytrader_catalog.csv`, `copytrader_holdings.csv` | same columns, for CopyTraders and Popular Investors |

Smart Portfolios and CopyTraders are loaded from separate files, labelled in every output and ranked separately. A name present in both is rejected.

### Optional read-only API

Copy `.env.example` to `.env` and add keys created with read permissions only. Network commands do nothing without `--live`.

```bash
python main.py verify --live
python main.py history --live --portfolio BigTech
python main.py history --live --kind copytrader --portfolio SomeInvestor
python main.py analyze
```

`python main.py discover --live` searches for portfolios through an endpoint that is not confirmed by the official API reference; read [docs/ACQUISITION.md](docs/ACQUISITION.md) first.

## Known Limitations & Roadmap

1. Month-end drawdown understates intramonth losses. Daily series would be needed to fix this.
2. No fees, spreads, taxes, currency conversion or copy slippage, and no survivorship bias correction.
3. API coverage of Smart Portfolios is not confirmed by the official reference, so acquisition can return incomplete results.

Not affiliated with or endorsed by eToro.
