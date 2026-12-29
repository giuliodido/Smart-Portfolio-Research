# Research method

## Evidence hierarchy

1. Official portfolio-level historical series with source URL, date, currency, return definition and retrieval time.
2. Official portfolio pages and documents, including holdings snapshots.
3. Official total-return benchmark series on matched dates and currency.
4. Academic and third-party material: methodology and context only.

Person-level investor statistics are not mapped to Smart Portfolios on the basis of similar names.

## Safeguards

- Month-end drawdown is not the intramonth maximum drawdown.
- A screenshot of a multi-year return is not a series.
- Component backtests are hypothetical, not realised portfolio returns.
- Short samples are not reliable bases for CAGR.
- Consider look-ahead, survivorship, inception and selection bias.
- Correlation is withheld below six common months.
- 50/50 pair figures assume monthly rebalancing without costs.
- Holdings concentration reflects a snapshot only.
- Copy returns differ because of entry time, market hours, spreads, fees and currency.

## Data contract

See the CSV schemas in the [README](../README.md#your-own-data). Daily dates are `YYYY-MM-DD`, monthly dates `YYYY-MM`. Use total-return benchmarks and record their currency in the source.
