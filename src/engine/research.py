"""Return statistics, pairwise correlation, benchmark alignment and holdings concentration."""
import csv
import json
import math
import statistics
from collections import defaultdict
from datetime import date
from pathlib import Path

from ..reporting.csv_io import write_csv

REQUIRED={"portfolio","date","return_pct","source_url","frequency"}
FREQ={"daily","monthly"}
SMART,TRADER="Smart Portfolio","CopyTrader"
# Upper bounds keep hostile inputs from exhausting memory or overflowing the compounding.
MAX_BYTES=20_000_000
MAX_RETURN=100.0
def read_csv(path, required):
    """Read a CSV file and check required columns. Returns [] if the file is missing."""
    if not Path(path).exists(): return []
    if Path(path).stat().st_size>MAX_BYTES: raise ValueError(f"{path}: file exceeds {MAX_BYTES} bytes")
    with open(path,encoding="utf-8-sig",newline="") as f:
        reader=csv.DictReader(f,restval="")
        if not required.issubset(reader.fieldnames or []):
            raise ValueError(f"{path}: missing columns {sorted(required-set(reader.fieldnames or []))}")
        return list(reader)
def load_returns(path):
    """Load source-attributed return series keyed by portfolio."""
    result=defaultdict(dict)
    for i,row in enumerate(read_csv(path,REQUIRED),2):
        name=row["portfolio"].strip()
        freq=row["frequency"].strip().lower()
        stamp=row["date"].strip()
        source=row["source_url"].strip()
        if not name or freq not in FREQ or not source.startswith("https://"):
            raise ValueError(f"{path}:{i}: missing name, frequency or HTTPS provenance")
        try:
            if freq=="daily":
                parsed=date.fromisoformat(stamp)
                if parsed.isoformat()!=stamp: raise ValueError()
            else:
                parsed=date.fromisoformat(stamp+"-01")
                if parsed.strftime("%Y-%m")!=stamp: raise ValueError()
            value=float(row["return_pct"])/100
        except ValueError:
            raise ValueError(f"{path}:{i}: invalid date or return") from None
        if not math.isfinite(value) or not -1 <= value <= MAX_RETURN:
            raise ValueError(f"{path}:{i}: invalid return magnitude")
        key=(freq,stamp)
        if key in result[name]: raise ValueError(f"{path}:{i}: duplicate observation")
        result[name][key]={"r":value,"source":source}
    return result
def load_universe(returns, trader_returns):
    """Merge both categories and return (series, kind by name). A name cannot be in both."""
    series=dict(load_returns(returns)); kinds={n:SMART for n in series}
    for name,points in load_returns(trader_returns).items():
        if name in series: raise ValueError(f"{name!r} is listed both as {SMART} and {TRADER}")
        series[name]=points; kinds[name]=TRADER
    return series,kinds
def contiguous_months(stamps):
    """Return True if the sorted YYYY-MM stamps have no gap."""
    n=[int(x[:4])*12+int(x[5:7]) for x in stamps]
    return all(b-a==1 for a,b in zip(n,n[1:]))
def compound(values):
    # prod(1 + r_i) - 1
    """Total return of a sequence of periodic returns."""
    equity=1.0
    for r in values: equity*=1+r
    return equity-1
def drawdown(values):
    # min over t of equity_t / max(equity_0..t) - 1
    """Maximum peak-to-trough decline of the compounded series."""
    equity=peak=1.0; worst=0.0
    for r in values:
        equity*=1+r
        peak=max(peak,equity)
        worst=min(worst,equity/peak-1)
    return worst
def summarize(name,points):
    """Compute the statistics of one series, or explain why it is incomplete."""
    frequencies={f for f,_ in points}
    if len(frequencies)!=1:
        return {"portfolio":name,"status":"MIXED_FREQUENCY","reason":"separate daily and monthly data first"}
    freq=next(iter(frequencies))
    stamps=sorted(s for f,s in points)
    vals=[points[(freq,s)]["r"] for s in stamps]
    if not vals: return {"portfolio":name,"status":"EMPTY"}
    gaps=not contiguous_months(stamps) if freq=="monthly" else False
    first=date.fromisoformat(stamps[0]+("-01" if freq=="monthly" else ""))
    last=date.fromisoformat(stamps[-1]+("-01" if freq=="monthly" else ""))
    years=len(vals)/12 if freq=="monthly" else max((last-first).days/365.2425,0)
    total=compound(vals)
    std=statistics.stdev(vals) if len(vals)>1 else None
    factor=12 if freq=="monthly" else 252
    out={"portfolio":name,"status":"INCOMPLETE" if gaps else "CALCULATED_UNRECONCILED",
         "frequency":freq,"observations":len(vals),"start":stamps[0],"end":stamps[-1],
         "missing_months":gaps,"sources":len({p["source"] for p in points.values()}),
         "max_drawdown_resolution": "month_end_only" if freq=="monthly" else "observed_daily_only"}
    if gaps: return out
    mean=statistics.mean(vals)
    # Sortino: downside deviation against a zero target over all observations.
    downside=math.sqrt(sum(min(0,r)**2 for r in vals)/len(vals))
    # CAGR = (1 + total)^(1/years) - 1; Sharpe = annualised mean / annualised stdev, rf = 0.
    out.update(total_return_pct=round(total*100,4),
      cagr_pct=round(((1+total)**(1/years)-1)*100,4) if years>0 and total>-1 else None,
      max_drawdown_pct=round(drawdown(vals)*100,4),
      volatility_annual_pct=round(std*math.sqrt(factor)*100,4) if std is not None else None,
      sharpe_zero_rf=round(statistics.mean(vals)*factor/(std*math.sqrt(factor)),4) if std else None,
      sortino_zero_target=round(mean*math.sqrt(factor)/downside,4) if downside>0 else None,
      positive_observations_pct=round(100*sum(v>0 for v in vals)/len(vals),2),
      best_observation_pct=round(100*max(vals),4),
      worst_observation_pct=round(100*min(vals),4))
    return out
def monthly_view(points):
    """Reduce a series to monthly returns, compounding daily data."""
    freq={f for f,_ in points}
    if len(freq)!=1: return {}
    if "monthly" in freq: return {s:v["r"] for (f,s),v in points.items()}
    grouped=defaultdict(list)
    for (f,s),v in sorted(points.items()): grouped[s[:7]].append(v["r"])
    return {m:compound(v) for m,v in grouped.items()}
def period_total(months,values):
    # Fail closed: never compound across a missing month or fewer than six observations.
    """Compounded percentage return; None if gapped or shorter than six months."""
    if len(months)<6 or not contiguous_months(months):return None
    return round(compound(values)*100,4)
def pearson(a,b):
    """Pearson correlation; None below six observations."""
    if len(a)<6: return None
    ma=statistics.mean(a);mb=statistics.mean(b)
    va=sum((x-ma)**2 for x in a);vb=sum((y-mb)**2 for y in b)
    if va*vb==0:return None
    return sum((x-ma)*(y-mb) for x,y in zip(a,b))/math.sqrt(va*vb)
def weight_status(total):
    """Classify the completeness of reported holding weights."""
    if total>100.5:return "INCONSISTENT_WEIGHTS"
    return "COMPLETE_WEIGHTS" if total>99.5 else "PARTIAL_HOLDINGS"
def run(root,output,returns=None,trader_returns=None):
    """Compute all research outputs from a data directory and write them."""
    root=Path(root);output=Path(output);output.mkdir(parents=True,exist_ok=True)
    portfolios,kinds=load_universe(returns or root/"returns.csv",trader_returns or root/"copytrader_returns.csv")
    benchmarks=load_returns(root/"benchmarks.csv")
    catalog=read_csv(root/"catalog.csv",{"portfolio","category","source_url"})
    catalog+=read_csv(root/"copytrader_catalog.csv",{"portfolio","category","source_url"})
    columns={"portfolio","instrument","weight_pct","source_url"}
    holdings=read_csv(root/"holdings.csv",columns)+read_csv(root/"copytrader_holdings.csv",columns)
    metrics=[{**summarize(n,p),"kind":kinds[n]} for n,p in sorted(portfolios.items())]
    bm={n:monthly_view(p) for n,p in benchmarks.items()}
    pm={n:monthly_view(p) for n,p in portfolios.items()}
    pairs=[]; comparisons=[]
    names=sorted(pm)
    for i,name in enumerate(names):
        for other in names[i+1:]:
            common=sorted(set(pm[name])&set(pm[other]))
            corr=pearson([pm[name][m] for m in common],[pm[other][m] for m in common])
            pairs.append({"a":name,"b":other,"common_months":len(common),
                "correlation":round(corr,5) if corr is not None else None,
                "equal_weight_rebalanced_total_pct":period_total(common,[(pm[name][m]+pm[other][m])/2 for m in common])})
        for benchmark,series in bm.items():
            common=sorted(set(pm[name])&set(series))
            corr=pearson([pm[name][m] for m in common],[series[m] for m in common])
            comparisons.append({"portfolio":name,"benchmark":benchmark,"common_months":len(common),
                "correlation":round(corr,5) if corr is not None else None,
                "portfolio_common_total_pct":period_total(common,[pm[name][m] for m in common]),
                "benchmark_common_total_pct":period_total(common,[series[m] for m in common])})
    h=defaultdict(list)
    seen=set()
    for row in holdings:
        try: weight=float(row["weight_pct"])
        except ValueError: raise ValueError("Invalid holding weight") from None
        if not 0<=weight<=100:raise ValueError("Holding weight out of range")
        key=(row["portfolio"],row["instrument"])
        if key in seen:raise ValueError("Duplicate holding")
        seen.add(key)
        h[row["portfolio"]].append((row["instrument"],weight))
    concentration=[{"portfolio":n,"holdings_count":len(items),
        "reported_weight_pct":round(sum(w for _,w in items),3),
        "top5_weight_pct":round(sum(sorted((w for _,w in items),reverse=True)[:5]),3),
        "hhi_reported":round(sum((w/100)**2 for _,w in items),6),
        "status":weight_status(sum(w for _,w in items))}
        for n,items in sorted(h.items())]
    write_csv(output/"metrics.csv",metrics,["portfolio","kind","status","frequency","observations","start","end","missing_months","sources","max_drawdown_resolution","total_return_pct","cagr_pct","max_drawdown_pct","volatility_annual_pct","sharpe_zero_rf","sortino_zero_target","positive_observations_pct","best_observation_pct","worst_observation_pct","reason"])
    write_csv(output/"pairs.csv",pairs,["a","b","common_months","correlation","equal_weight_rebalanced_total_pct"])
    write_csv(output/"benchmarks.csv",comparisons,["portfolio","benchmark","common_months","correlation","portfolio_common_total_pct","benchmark_common_total_pct"])
    write_csv(output/"concentration.csv",concentration,["portfolio","holdings_count","reported_weight_pct","top5_weight_pct","hhi_reported","status"])
    audit={"catalog_count":len(catalog),"portfolios_with_returns":len(portfolios),
      "benchmarks":len(benchmarks),"holdings_rows":len(holdings),
      "catalog_complete":False,"api_smart_portfolio_history_verified":False,
      "no_daily_data_inferred_from_monthly":True,
      "notes":["Data provided in CSV is source-attributed but NOT independently verified against eToro.",
               "Daily returns aggregated into months may be incomplete if trading days are missing.",
               "CAGR and volatility are descriptive, not forecasts; no fees/taxes/copy slippage.",
               "Pair portfolios assume monthly rebalancing and synchronized common months.",
               "Top-5 and HHI reflect only reported holdings, not look-through exposure.",
               "An empty result is not a successful discovery of the Smart Portfolio universe."]}
    (output/"audit.json").write_text(json.dumps(audit,indent=2),encoding="utf-8")
    print(f"SMART RESEARCH: {len(catalog)} catalog records; {len(portfolios)} return histories; {len(pairs)} pairs")
    if not portfolios: print("BLOCKED: no Smart Portfolio return history available.")
    themes={r["portfolio"]:r["category"] for r in catalog}
    assets={n:[i for i,_ in items] for n,items in h.items()}
    return {"audit":audit,"kinds":kinds,"themes":themes,"assets":assets,"metrics":metrics,"pairs":pairs,"benchmarks":comparisons,"concentration":concentration,"monthly":pm}
