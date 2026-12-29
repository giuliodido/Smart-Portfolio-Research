"""Authentication smoke test and credential diagnostics. No secrets are written."""
import json
import os
from pathlib import Path

from .etoro_client import KEY_NAMES, EtoroError, client_headers, get_json, load_env, read_env_file, send

CHECKS = (("watchlists", None), ("market_search", {"internalSymbolFull": "AAPL"}))


def _save(path, data):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return target


def verify(output="output/connection_status.json", transport=send):
    """Check the API credentials with one read-only call and save the outcome."""
    load_env()
    try:
        payload = get_json("watchlists", transport=transport)
    except EtoroError as exc:
        print("ERROR:", exc)
        return 1
    target = _save(output, {"status": "connected", "endpoint": "watchlists",
                            "environment_setting": os.environ.get("ETORO_ENV", "demo"),
                            "response_type": type(payload).__name__,
                            "note": "Authentication test only; no Smart Portfolio catalog verified"})
    print("SUCCESS: eToro read-only API responded. Saved:", target)
    return 0


def diagnose(path=".env", transport=send):
    """Report where credentials come from and how the API answers, without values."""
    disk = read_env_file(path)
    info = {"credential_sources": {}, "checks": []}
    for key in KEY_NAMES:
        process, file = os.environ.get(key, ""), disk.get(key, "")
        info["credential_sources"][key] = {
            "file_present": bool(file), "process_present": bool(process),
            "process_overrides_file": bool(process and file and process != file),
            "effective_source": "process" if process else ("file" if file else "missing")}
    load_env(path)
    try:
        headers = client_headers()
    except EtoroError as exc:
        info["error"] = str(exc)
        return info
    for name, params in CHECKS:
        try:
            get_json(name, params, attempts=1, transport=transport, headers=headers)
            info["checks"].append({"endpoint": name, "http_status": 200})
        except EtoroError as exc:
            key = "http_status" if exc.status else "error"
            info["checks"].append({"endpoint": name, key: exc.status or str(exc)})
    info["note"] = ("403 can indicate permissions, expiry, IP whitelist or endpoint restrictions. "
                    "This diagnostic cannot prove the root cause.")
    return info


def run_diagnostics(output="output/auth_diagnostic.json"):
    """Save and print the diagnosis; non-zero exit code if no call succeeds."""
    result = diagnose()
    _save(output, result)
    print(json.dumps(result, indent=2))
    return 0 if any(c.get("http_status") == 200 for c in result["checks"]) else 2
