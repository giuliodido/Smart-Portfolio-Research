"""Monthly history acquisition with schema validation and totalGain reconciliation."""
import csv
import datetime as dt
import json
import math
import time
from pathlib import Path

from .allowlist import EndpointNotAllowed, build_url
from .etoro_client import EtoroError, get_json, load_env, send
from ..reporting.csv_io import write_csv

FIELDS = ["portfolio", "date", "return_pct", "source_url", "frequency"]


def validate_monthly(payload, username, today=None):
    """Validate a monthly gain response against its total. Raises ValueError."""
    today = today or dt.datetime.now(dt.timezone.utc).date()
    if not isinstance(payload, dict) or not isinstance(payload.get("gains"), list):
        raise ValueError("Invalid monthly gains schema")
    if "username" in payload and str(payload["username"]).lower() != username.lower():
        raise ValueError("Unexpected portfolio username")
    if "granularity" in payload and str(payload["granularity"]).lower() != "monthly":
        raise ValueError("Unexpected granularity")
    seen, items, all_gains = set(), [], []
    for entry in payload["gains"]:
        if not isinstance(entry, dict) or "date" not in entry or "gain" not in entry:
            raise ValueError("Invalid gain entry")
        stamp = dt.date.fromisoformat(str(entry["date"]))
        month = stamp.strftime("%Y-%m")
        if month in seen:
            raise ValueError("Duplicate monthly observation")
        seen.add(month)
        gain = float(entry["gain"])
        if not math.isfinite(gain) or gain < -1:
            raise ValueError("Invalid gain magnitude")
        all_gains.append(gain)
        # The current month is partial and would distort annualised figures.
        if (stamp.year, stamp.month) < (today.year, today.month):
            items.append((month, gain))
    items.sort()
    if not items:
        raise ValueError("No completed monthly observations")
    total = payload.get("totalGain")
    if total is None or not math.isfinite(float(total)):
        raise ValueError("Missing or invalid totalGain")
    # totalGain = prod(1 + r_i) - 1 over the full response, partial month included.
    reconstructed = math.prod(1 + g for g in all_gains) - 1
    if not math.isclose(reconstructed, float(total), rel_tol=1e-5, abs_tol=1e-5):
        raise ValueError("Monthly compounded returns disagree with API totalGain")
    return items


def catalog_names(paths):
    """Collect portfolio names from catalogue CSV files."""
    names = set()
    for path in map(Path, paths):
        if path.exists():
            with path.open(encoding="utf-8-sig", newline="") as handle:
                names.update(r["portfolio"].strip() for r in csv.DictReader(handle)
                             if (r.get("portfolio") or "").strip())
    return sorted(names, key=str.lower)


def run(portfolios=None, output="output/returns.csv", audit="output/history_audit.json",
        catalogs=("output/discovered_catalog.csv", "data/catalog.csv"),
        delay=0.3, limit=None, transport=send):
    """Download monthly histories, merge them into output and write an audit."""
    load_env()
    portfolios = list(portfolios or catalog_names(catalogs))[:limit]
    if not portfolios:
        print("ERROR: no portfolio names; use --portfolio or fill data/catalog.csv")
        return 2
    output, audit = Path(output), Path(audit)
    output.parent.mkdir(parents=True, exist_ok=True)
    audit.parent.mkdir(parents=True, exist_ok=True)
    results, checks = [], []
    for index, username in enumerate(portfolios, 1):
        try:
            url = build_url("monthly_gain", username=username)
            payload = get_json("monthly_gain", username=username, transport=transport)
            observations = validate_monthly(payload, username)
        except (EtoroError, EndpointNotAllowed, ValueError, TypeError, OverflowError) as exc:
            checks.append({"portfolio": username, "status": "INCOMPLETE",
                           "error_type": type(exc).__name__,
                           "http_status": getattr(exc, "status", None)})
            print(f"[history] {index}/{len(portfolios)} {username}: INCOMPLETE ({type(exc).__name__})")
        else:
            results.extend({"portfolio": username, "date": month, "return_pct": format(gain * 100, ".10g"),
                            "source_url": url, "frequency": "monthly"} for month, gain in observations)
            checks.append({"portfolio": username, "status": "ok", "completed_months": len(observations)})
            print(f"[history] {index}/{len(portfolios)} {username}: {len(observations)} months")
        if delay and index < len(portfolios):
            time.sleep(delay)
    # A fully failed run must not overwrite a previously good dataset.
    if results:
        merged = {}
        if output.exists():
            with output.open(encoding="utf-8-sig", newline="") as handle:
                for row in csv.DictReader(handle):
                    if row.get("portfolio") and row.get("date"):
                        merged[(row["portfolio"].lower(), row["date"], row.get("frequency", ""))] = row
        for row in results:
            merged[(row["portfolio"].lower(), row["date"], row["frequency"])] = row
        tmp = output.with_suffix(output.suffix + ".tmp")
        write_csv(tmp, [merged[k] for k in sorted(merged)], FIELDS, numeric=("return_pct",))
        tmp.replace(output)
    succeeded = sum(c["status"] == "ok" for c in checks)
    audit.write_text(json.dumps({
        "captured_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "portfolios_attempted": len(portfolios), "portfolios_succeeded": succeeded,
        "monthly_observations": len(results), "excluded_incomplete_current_month": True,
        "coverage_complete": False,
        "note": "Monthly gains reconciled with API totalGain; historical figures, not investor net returns.",
        "checks": checks}, indent=2), encoding="utf-8")
    print(f"HISTORY: {succeeded}/{len(portfolios)} portfolios, {len(results)} completed months")
    return 0 if results else 2
