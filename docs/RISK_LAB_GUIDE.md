# Risk metrics guide

## Outputs

| File | Content |
| --- | --- |
| `smart_detailed_metrics.csv` | Full-history and trailing 12/24/36/60 month statistics |
| `smart_rankings.csv` | Rankings within 12 and 36 month cohorts |
| `smart_common_period.csv` | Identical calendar period across all gap-free series (at least 12 months) |
| `smart_exclusions.csv` | Series omitted for gaps or missing monthly data |
| `smart_analysis_audit.json` | Scope and caveats |

## Interpretation

- No single metric determines a winner: read CAGR, Sharpe or Sortino, drawdown and underwater duration together.
- Low volatility and shallow drawdown are different properties.
- Trailing windows of different portfolios can end in different months; check the end date. The common-period table avoids this.
- Sharpe uses a 0% reference rate, not the current cash yield.
- All metrics are backward-looking and exclude copying costs and taxes.
