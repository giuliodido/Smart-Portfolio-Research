"""Self-contained static report: no external assets, every dynamic value escaped."""
import base64
import datetime as dt
import hashlib
from html import escape
from pathlib import Path

from ..engine.research import SMART, TRADER, contiguous_months, pearson
from ..engine.risk_lab import MIN_MONTHS, stats

METRICS = (("cagr_pct", "CAGR", "%"), ("max_drawdown_pct", "Max drawdown", "%"),
           ("volatility_pct", "Annualised volatility", "%"), ("sharpe_zero_rf", "Sharpe (rf = 0)", ""))

CSS = """
body{font:14px/1.5 system-ui,Segoe UI,sans-serif;color:#1b1f24;background:#f6f7f9;margin:0;padding:24px}
main{max-width:1320px;margin:0 auto}
h1{font-size:22px;margin:0 0 4px}h2{font-size:16px;margin:0 0 12px}h3{font-size:13px;margin:0 0 8px}
section{background:#fff;border:1px solid #dde1e6;border-radius:6px;padding:16px;margin-top:16px;overflow-x:auto}
p.note{color:#57606a;margin:4px 0 12px}
table{border-collapse:collapse;width:100%}
th,td{padding:6px 8px;border-bottom:1px solid #e6e8eb;text-align:right;white-space:nowrap}
th:first-child,td:first-child{text-align:left}
th button{all:unset;cursor:pointer;font-weight:600}th button:focus-visible{outline:2px solid #2458a6}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(440px,1fr));gap:20px}
@media(max-width:560px){.grid{grid-template-columns:1fr}}
.bar{display:grid;grid-template-columns:150px 1fr 70px;gap:8px;align-items:center;margin:4px 0}
.bar span:first-child{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.bar span:last-child{text-align:right;font-variant-numeric:tabular-nums}
.track{background:#eef0f3;height:10px}.fill{display:block;height:10px;background:#2458a6}.neg{background:#a63a2b}
thead th{white-space:normal}#screener td:last-child{white-space:normal;min-width:140px}
td.cell{text-align:center;font-variant-numeric:tabular-nums}
[hidden]{display:none!important}
.filters{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin-bottom:12px}
.filters label{display:flex;flex-direction:column;gap:4px;font-size:12px;color:#57606a}
.filters input,.filters select,.filters button{font:inherit;padding:5px 8px;border:1px solid #c6ccd3;border-radius:4px;background:#fff}
.filters input[type=range]{padding:0}
"""

JS = """
for (const table of document.querySelectorAll('table.sortable')) {
  table.querySelectorAll('th button').forEach((button, column) => {
    button.addEventListener('click', () => {
      const th = button.parentElement, up = th.getAttribute('aria-sort') !== 'ascending';
      table.querySelectorAll('th').forEach(h => h.removeAttribute('aria-sort'));
      th.setAttribute('aria-sort', up ? 'ascending' : 'descending');
      const body = table.tBodies[0];
      [...body.rows].sort((a, b) => {
        const x = a.cells[column].textContent, y = b.cells[column].textContent;
        const nx = parseFloat(x), ny = parseFloat(y);
        const xn = x !== 'n/a' && String(nx) !== 'NaN', yn = y !== 'n/a' && String(ny) !== 'NaN';
        if (x === 'n/a' || y === 'n/a') return (x === 'n/a') - (y === 'n/a');
        const r = xn && yn && !/^[0-9]{4}-/.test(x) ? nx - ny : x.localeCompare(y);
        return up ? r : -r;
      }).forEach(row => body.appendChild(row));
    });
  });
}

const rows = [...document.querySelectorAll('#screener tbody tr')];
const field = id => document.getElementById(id);
const limit = id => field(id).value === '' || field(id).value === field(id).dataset.off ? null : Number(field(id).value);

function applyFilters() {
  const kind = field('f-kind').value, data = field('f-data').value;
  const text = field('f-text').value.trim().toLowerCase();
  const bounds = [['cagr', limit('f-cagr'), 1], ['dd', limit('f-dd'), -1], ['vol', limit('f-vol'), -1],
                  ['sharpe', limit('f-sharpe'), 1], ['sortino', limit('f-sortino'), 1]];
  const hidden = new Set();
  for (const row of rows) {
    const d = row.dataset;
    let keep = (kind === '' || d.kind === kind) && (data === '' || d.data === data) && d.search.includes(text);
    for (const [key, bound, sign] of bounds) {
      // A series without the metric never satisfies an active threshold.
      if (keep && bound !== null) keep = d[key] !== '' && sign * Number(d[key]) >= sign * bound;
    }
    if (!keep) hidden.add(d.name);
  }
  for (const node of document.querySelectorAll('[data-name]')) {
    node.hidden = hidden.has(node.dataset.name) || hidden.has(node.dataset.other);
  }
  field('f-count').textContent = `${rows.length - hidden.size} of ${rows.length} series shown`;
  field('f-dd-out').textContent = limit('f-dd') === null ? 'any' : `${field('f-dd').value} %`;
  field('f-vol-out').textContent = limit('f-vol') === null ? 'any' : `${field('f-vol').value} %`;
}

field('filters').addEventListener('input', applyFilters);
field('filters').addEventListener('reset', () => setTimeout(applyFilters));
field('filters').addEventListener('submit', event => event.preventDefault());
applyFilters();
"""


def _fmt(value):
    if value is None or value == "":
        return "n/a"
    return f"{value:.2f}" if isinstance(value, float) else escape(str(value))


def _tag(row):
    return f" data-name='{escape(str(row['portfolio']))}'" if "portfolio" in row else ""


def _table(rows, columns, empty="No data."):
    if not rows:
        return f"<p class='note'>{escape(empty)}</p>"
    head = "".join(f"<th scope='col'><button type='button'>{escape(label)}</button></th>" for _, label in columns)
    body = "".join(f"<tr{_tag(r)}>" + "".join(f"<td>{_fmt(r.get(key))}</td>" for key, _ in columns) + "</tr>"
                   for r in rows)
    return f"<table class='sortable'><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def _bars(rows, key, title, unit):
    values = [(r["portfolio"], r[key]) for r in rows if r.get(key) is not None]
    scale = max((abs(v) for _, v in values), default=0) or 1
    items = "".join(
        f"<div class='bar' data-name='{escape(n)}'><span title='{escape(n)}'>{escape(n)}</span><span class='track'>"
        f"<span class='fill{' neg' if v < 0 else ''}' style='width:{abs(v) / scale * 100:.1f}%'></span></span>"
        f"<span>{v:.2f}{unit}</span></div>"
        for n, v in sorted(values, key=lambda x: x[1], reverse=True))
    return f"<div><h3>{title}</h3>{items or '<p class=note>n/a</p>'}</div>"


def _shade(value):
    if value is None:
        return ""
    base = "36,88,166" if value >= 0 else "166,58,43"
    text = ";color:#fff" if abs(value) > 0.65 else ""
    return f" style='background:rgba({base},{min(abs(value), 1):.2f}){text}'"


def _matrix(monthly):
    names = sorted(n for n in monthly if monthly[n])
    if len(names) < 2:
        return "<p class='note'>At least two return histories are required.</p>"
    head = "".join(f"<th scope='col' data-name='{escape(n)}'>{escape(n)}</th>" for n in names)
    body = ""
    for a in names:
        cells = ""
        for b in names:
            common = sorted(set(monthly[a]) & set(monthly[b]))
            value = pearson([monthly[a][m] for m in common], [monthly[b][m] for m in common])
            label = "n/a" if value is None else f"{value:.2f}"
            cells += f"<td class='cell' data-name='{escape(b)}' title='{len(common)} common months'{_shade(value)}>{label}</td>"
        body += f"<tr data-name='{escape(a)}'><th scope='row'>{escape(a)}</th>{cells}</tr>"
    return f"<table><thead><tr><td></td>{head}</tr></thead><tbody>{body}</tbody></table>"


def _screener(results):
    kinds, themes, assets = (results.get(k, {}) for k in ("kinds", "themes", "assets"))
    body = ""
    for r in results["metrics"]:
        name = str(r["portfolio"])
        kind, held = kinds.get(name, SMART), assets.get(name, [])
        complete = r.get("status") == "CALCULATED_UNRECONCILED"
        values = {"cagr": r.get("cagr_pct"), "vol": r.get("volatility_annual_pct"),
                  "sharpe": r.get("sharpe_zero_rf"), "sortino": r.get("sortino_zero_target"),
                  "dd": None if r.get("max_drawdown_pct") is None else abs(r["max_drawdown_pct"])}
        data = {"name": name, "kind": kind, "data": "complete" if complete else "incomplete",
                "search": " ".join([name, str(themes.get(name, "")), *held]).lower(),
                **{k: "" if v is None else v for k, v in values.items()}}
        attributes = "".join(f" data-{k}='{escape(str(v))}'" for k, v in data.items())
        cells = [name, kind, r.get("status"), r.get("start"), r.get("end"), r.get("cagr_pct"),
                 r.get("max_drawdown_pct"), r.get("volatility_annual_pct"), r.get("sharpe_zero_rf"),
                 r.get("sortino_zero_target"), ", ".join(held[:3])]
        body += f"<tr{attributes}>" + "".join(f"<td>{_fmt(v)}</td>" for v in cells) + "</tr>"
    head = "".join(f"<th scope='col'><button type='button'>{escape(t)}</button></th>" for t in (
        "Portfolio", "Category", "Status", "Start", "End", "CAGR %", "Max DD %", "Volatility %",
        "Sharpe", "Sortino", "Largest reported holdings"))
    return f"<table class='sortable' id='screener'><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


FILTERS = f"""<form id="filters" class="filters" autocomplete="off">
<label>Category<select id="f-kind"><option value="">All</option><option>{SMART}</option><option>{TRADER}</option></select></label>
<label>Data completeness<select id="f-data"><option value="">All</option><option value="complete">Complete only</option><option value="incomplete">Incomplete flagged</option></select></label>
<label>Name, theme or holding<input id="f-text" type="search" maxlength="80"></label>
<label>Minimum CAGR %<input id="f-cagr" type="number" step="1"></label>
<label><span>Maximum drawdown: <output id="f-dd-out">any</output></span><input id="f-dd" type="range" min="0" max="100" value="100" data-off="100"></label>
<label><span>Maximum annualised volatility: <output id="f-vol-out">any</output></span><input id="f-vol" type="range" min="0" max="100" value="100" data-off="100"></label>
<label>Minimum Sharpe<input id="f-sharpe" type="number" step="0.1"></label>
<label>Minimum Sortino<input id="f-sortino" type="number" step="0.1"></label>
<label><span id="f-count"></span><button type="reset">Reset filters</button></label>
</form>"""


def _integrity(results):
    kinds = results.get("kinds", {})
    rows = []
    for r in results["metrics"]:
        stamps = sorted(results["monthly"].get(r["portfolio"], {}))
        missing = []
        if stamps:
            first, last = (int(s[:4]) * 12 + int(s[5:7]) - 1 for s in (stamps[0], stamps[-1]))
            missing = [m for m in (f"{i // 12}-{i % 12 + 1:02d}" for i in range(first, last + 1)) if m not in stamps]
        rows.append({**r, "kind": kinds.get(r["portfolio"], SMART), "gaps": ", ".join(missing) or "none"})
    rows.sort(key=lambda r: (r.get("status") != "INCOMPLETE", str(r["portfolio"])))
    return _table(rows, [("portfolio", "Portfolio"), ("kind", "Category"), ("status", "Status"),
                         ("observations", "Observations"), ("gaps", "Missing months"),
                         ("sources", "Source URLs"), ("max_drawdown_resolution", "Drawdown resolution")])


def common_period(monthly):
    """Statistics over the months shared by every gap-free series."""
    series = {n: s for n, s in monthly.items() if s and contiguous_months(sorted(s))}
    excluded = sorted(set(monthly) - set(series))
    common = sorted(set.intersection(*(set(s) for s in series.values()))) if series else []
    if len(common) < MIN_MONTHS or not contiguous_months(common):
        return [], [], excluded
    return [{"portfolio": n, **stats([s[m] for m in common])} for n, s in sorted(series.items())], common, excluded


def write_report(results, output):
    """Write the self-contained HTML report and return its path."""
    monthly = results["monthly"]
    rows, common, excluded = common_period(monthly)
    if common:
        scope = f"{common[0]} to {common[-1]} ({len(common)} months), identical for every portfolio shown. Blue bars are positive values, red bars are negative values."
    else:
        scope = f"No common window of at least {MIN_MONTHS} months; no cross-portfolio comparison is drawn."
    if excluded:
        scope += " Excluded for gaps or missing data: " + ", ".join(excluded) + "."
    labels = [("portfolio", "Portfolio")]
    sections = [
        ("Screener", "Full-history figures; check Start and End before comparing rows. Filters also apply to every section below.",
         FILTERS + _screener(results)),
        ("Data integrity audit", "A series with a gap is flagged INCOMPLETE and gets no performance figure.",
         _integrity(results)),
        ("Common-period comparison", escape(scope),
         "<div class='grid'>" + "".join(_bars(rows, k, t, u) for k, t, u in METRICS) + "</div>" if rows else ""),
        ("Common-period metrics", "Select a column header to sort.",
         _table(rows, labels + [(k, f"{t} %" if u else t) for k, t, u in METRICS] + [("total_return_pct", "Total return %")],
                "No common window available.")),
        ("Full-history metrics",
         "Each portfolio over its own period; not comparable across rows with different dates.",
         _table(results["metrics"], labels + [("status", "Status"), ("start", "Start"), ("end", "End"),
                                              ("observations", "Obs."), ("cagr_pct", "CAGR %"),
                                              ("max_drawdown_pct", "Max DD %"),
                                              ("volatility_annual_pct", "Volatility %"),
                                              ("sharpe_zero_rf", "Sharpe")])),
        ("Correlation matrix", "Pearson correlation of monthly returns on pairwise common months (minimum 6).",
         _matrix(monthly)),
        ("Benchmark alignment", "Returns computed on shared months only.",
         _table(results["benchmarks"], labels + [("benchmark", "Benchmark"), ("common_months", "Months"),
                                                 ("correlation", "Correlation"),
                                                 ("portfolio_common_total_pct", "Portfolio %"),
                                                 ("benchmark_common_total_pct", "Benchmark %")])),
        ("Holdings concentration", "Reported holdings only; no look-through exposure.",
         _table(results["concentration"], labels + [("holdings_count", "Holdings"),
                                                    ("reported_weight_pct", "Reported weight %"),
                                                    ("top5_weight_pct", "Top 5 %"),
                                                    ("hhi_reported", "HHI"), ("status", "Status")])),
    ]
    content = "".join(f"<section><h2>{t}</h2><p class='note'>{n}</p>{b}</section>" for t, n, b in sections)
    demo = any("demo" in r["portfolio"].lower() for r in results["metrics"])
    banner = "<p><strong>Synthetic demo data. Figures do not describe any real product.</strong></p>" if demo else ""
    script_hash = base64.b64encode(hashlib.sha256(JS.encode()).digest()).decode()
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'sha256-{script_hash}'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Smart Portfolio and CopyTrader research report</title><style>{CSS}</style></head><body><main>
<h1>Smart Portfolio and CopyTrader research report</h1>
<p class="note">Generated {dt.date.today().isoformat()}. Historical statistics from supplied data, not independently reconciled, not investment advice. Month-end drawdown omits intramonth losses. No fees, spreads or taxes.</p>
{banner}{content}</main><script>{JS}</script></body></html>
"""
    target = Path(output) / "report.html"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(page, encoding="utf-8", newline="\n")
    return target
