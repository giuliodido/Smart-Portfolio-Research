"""Rolling-window risk statistics and same-period comparison. Not a forecast."""
import csv
import json
import math
import statistics
from collections import defaultdict
from pathlib import Path

from .research import SMART, load_universe, compound, contiguous_months
from ..reporting.csv_io import write_csv

WINDOWS = (12, 24, 36, 60)
MIN_MONTHS = 12


def pct(x):
    """Convert a ratio to a rounded percentage, or None."""
    return round(x * 100, 4) if x is not None and math.isfinite(x) else None


def stats(values):
    """Risk and return statistics of a monthly series."""
    n = len(values)
    if not n:
        return {}
    total = compound(values)
    mean = statistics.mean(values)
    stdev = statistics.stdev(values) if n > 1 else None
    # Downside deviation against a zero target, over all n months.
    downside = math.sqrt(sum(min(0, r) ** 2 for r in values) / n)
    eq = peak = 1.0
    underwater = 0
    longest = 0
    drawdowns = []
    for r in values:
        eq *= 1 + r
        peak = max(peak, eq)
        dd = eq / peak - 1
        drawdowns.append(dd)
        underwater = underwater + 1 if dd < -1e-12 else 0
        longest = max(longest, underwater)
    worst = min(drawdowns)
    annual = (1 + total) ** (12 / n) - 1 if total > -1 else -1
    # Calmar = CAGR / |max drawdown|
    calmar = annual / abs(worst) if worst < -1e-12 else None
    return {
        "months": n, "total_return_pct": pct(total), "cagr_pct": pct(annual),
        "max_drawdown_pct": pct(worst), "volatility_pct": pct(stdev * math.sqrt(12)) if stdev is not None else None,
        "sharpe_zero_rf": round(mean * math.sqrt(12) / stdev, 4) if stdev and stdev > 0 else None,
        "sortino_zero_target": round(mean * math.sqrt(12) / downside, 4) if downside > 0 else None,
        "calmar": round(calmar, 4) if calmar is not None else None,
        "positive_months_pct": pct(sum(r > 0 for r in values) / n),
        "negative_months": sum(r < 0 for r in values),
        "best_month_pct": pct(max(values)), "worst_month_pct": pct(min(values)),
        "longest_underwater_months": longest,
        "average_drawdown_pct": pct(statistics.mean(drawdowns)),
        "worst_3m_pct": pct(min(compound(values[i:i + 3]) for i in range(n - 2))) if n >= 3 else None,
        "worst_12m_pct": pct(min(compound(values[i:i + 12]) for i in range(n - 11))) if n >= 12 else None,
        "max_drawdown_resolution": "month_end_only",
        "risk_free_rate_assumption": "0% (not a market-rate Sharpe)",
    }


def analyze(data="data/returns.csv", output="output", traders="data/copytrader_returns.csv"):
    """Write detailed metrics, rankings, common period and exclusion files."""
    target = Path(output)
    target.mkdir(parents=True, exist_ok=True)
    raw, kinds = load_universe(data, traders)
    series = {}
    exclusions = []
    for name, points in raw.items():
        monthly = {stamp: obj["r"] for (freq, stamp), obj in points.items() if freq == "monthly"}
        if not monthly:
            exclusions.append({"portfolio": name, "reason": "no monthly data"})
            continue
        dates = sorted(monthly)
        if not contiguous_months(dates):
            exclusions.append({"portfolio": name, "reason": "gapped monthly series"})
            continue
        series[name] = {d: monthly[d] for d in dates}
    rows = []
    # Trailing windows: the last N observations of each series.
    for name, history in sorted(series.items()):
        dates = sorted(history)
        values = [history[d] for d in dates]
        row = {"portfolio": name, "kind": kinds.get(name, SMART), "start": dates[0], "end": dates[-1], **stats(values)}
        for window in WINDOWS:
            s = stats(values[-window:]) if len(values) >= window else {}
            for key in ("total_return_pct", "cagr_pct", "max_drawdown_pct", "volatility_pct", "sharpe_zero_rf"):
                row[f"{key}_{window}m"] = s.get(key)
        row["eligible_12m"] = len(values) >= MIN_MONTHS
        rows.append(row)
    all_dates = [set(s) for s in series.values()]
    common = sorted(set.intersection(*all_dates)) if all_dates else []
    common_rows = []
    if len(common) >= MIN_MONTHS and contiguous_months(common):
        for name, history in sorted(series.items()):
            common_rows.append({"portfolio": name, "kind": kinds.get(name, SMART), "start": common[0], "end": common[-1],
                                **stats([history[d] for d in common])})
    # Never compare 12m and 36m returns in one ranking.
    ranking_rows = []
    for kind, months in ((k, m) for k in sorted(set(kinds.values())) for m in (12, 36)):
        cohort = [r for r in rows if r["months"] >= months and r["kind"] == kind]
        if not cohort:
            continue
        keys = {
            "highest_return": (f"cagr_pct_{months}m", True),
            "lowest_drawdown": (f"max_drawdown_pct_{months}m", True),
            "lowest_volatility": (f"volatility_pct_{months}m", False),
            "best_risk_adjusted": (f"sharpe_zero_rf_{months}m", True),
            "highest_risk": (f"volatility_pct_{months}m", True),
        }
        for category, (key, reverse) in keys.items():
            valid = [r for r in cohort if r.get(key) is not None]
            ordered = sorted(valid, key=lambda r: (r[key], r["portfolio"].lower()), reverse=reverse)
            for rank, r in enumerate(ordered, 1):
                ranking_rows.append({"kind": kind, "window_months": months, "category": category,
                                     "rank": rank, "portfolio": r["portfolio"],
                                     "score": r[key], "metric": key})
    def write(filename, records):
        if not records:
            (target / filename).write_text("", encoding="utf-8")
            return
        columns = list(dict.fromkeys(k for r in records for k in r))
        write_csv(target / filename, records, columns)
    write("smart_detailed_metrics.csv", rows)
    write("smart_common_period.csv", common_rows)
    write("smart_rankings.csv", ranking_rows)
    write("smart_exclusions.csv", exclusions)
    audit = {"portfolios_with_valid_monthly_history": len(rows),
             "excluded": exclusions, "ranking_cohorts": [12, 36],
             "common_period_months": len(common) if common_rows else 0,
             "methodology": "All returns compounded. Max DD measured only at monthly closes; excludes intramonth troughs. Rankings compare identical trailing durations, but trailing 12/36 months may end at different dates across portfolios. Zero-risk-free Sharpe is not risk-free-adjusted. No fees, spreads, taxes or forward estimates.",
             "warning": "No portfolio can be called objectively safe from historical monthly returns alone."}
    (target / "smart_analysis_audit.json").write_text(json.dumps(audit, indent=2), encoding="utf-8")
    print(f"SMART RISK LAB: {len(rows)} valid histories, {len(ranking_rows)} ranking rows; common months: {audit['common_period_months']}")
    return {"audit": audit, "rows": rows, "common": common_rows}

