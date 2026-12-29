"""Experimental Smart Portfolio discovery.

The search endpoint is not confirmed by the official API reference; see docs/ACQUISITION.md.
"""
import csv
import datetime as dt
import json
import re
from pathlib import Path

from .allowlist import HOST, USERNAME, ENDPOINTS
from .etoro_client import EtoroError, get_json, send
from ..reporting.csv_io import write_csv

SEARCH_SOURCE = "https://github.com/florinel-chis/etoro-mcp/blob/master/src/etoro_mcp/tools/users.py"
SEARCH_QUERIES = ("tech", "ai", "energy", "health", "dividend", "crypto", "market", "growth",
                  "value", "innovation", "etf", "finance", "green", "top", "semiconductor", "quantum")
FIELDS = ["portfolio", "full_name", "profile_url", "type", "source_url"]


def validate_search(payload):
    """Keep well-formed Smart Portfolio entries of a search response. Raises ValueError."""
    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        raise ValueError("Unexpected discovery response schema")
    clean = []
    for item in payload["results"]:
        if not isinstance(item, dict) or item.get("type") != "smart-portfolio":
            continue
        name = item.get("username")
        if not isinstance(name, str) or not re.fullmatch(USERNAME, name):
            continue
        clean.append({"portfolio": name, "full_name": str(item.get("fullName") or "")[:200],
                      "profile_url": str(item.get("profileUrl") or "")[:300],
                      "type": "smart-portfolio", "source_url": SEARCH_SOURCE})
    return clean


def search(query, transport=send):
    """Query the portfolio search endpoint."""
    return get_json("portfolio_search", {"type": "smart-portfolio", "query": query, "limit": 100},
                    transport=transport)


def run(queries, output, fetch=search):
    """Run the discovery queries and write the catalogue and its audit."""
    output = Path(output)
    raw_dir = output / "discovery_raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    unique, checks = {}, []
    for index, query in enumerate(queries, 1):
        count = 0
        try:
            payload = fetch(query)
            candidates = validate_search(payload)
            for row in candidates:
                unique.setdefault(row["portfolio"].lower(), row)
            status, count = "ok", len(candidates)
            (raw_dir / f"query_{index:02d}.json").write_text(
                json.dumps({"query": query, "payload": payload}, indent=2), encoding="utf-8")
        except (EtoroError, ValueError) as exc:
            status = str(exc)
        checks.append({"query": query, "status": status, "smart_portfolios": count})
    catalog = output / "discovered_catalog.csv"
    if unique:
        merged = {}
        if catalog.exists():
            with catalog.open(newline="", encoding="utf-8-sig") as handle:
                merged = {r["portfolio"].lower(): r for r in csv.DictReader(handle) if r.get("portfolio")}
        merged.update(unique)
        write_csv(catalog, sorted(merged.values(), key=lambda r: r["portfolio"].lower()), FIELDS)
    report = {"captured_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
              "endpoint": f"https://{HOST}{ENDPOINTS['portfolio_search'].template}",
              "at_least_one_query_succeeded": any(c["status"] == "ok" for c in checks),
              "coverage_complete": False, "portfolios_found": len(unique),
              "historical_returns_acquired": 0,
              "catalog_file_preserved_on_empty_discovery": not unique,
              "warning": "Discovery is not historical performance.",
              "checks": checks}
    (output / "discovery_audit.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"DISCOVERY: {len(unique)} distinct Smart Portfolios; "
          f"{sum(c['status'] == 'ok' for c in checks)}/{len(checks)} queries succeeded")
    return 0 if unique else 2
