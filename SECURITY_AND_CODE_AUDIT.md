# Security and Code Audit

Scope: all Python modules, tests, Windows scripts and CI workflow. Method: manual code review and unit tests. No live API calls, no penetration test, no dependency vulnerability scan.

## Findings and remediation

| # | Severity | Finding | Remediation |
| --- | --- | --- | --- |
| 1 | High | `requests` and `urllib` followed redirects and kept `x-api-key` / `x-user-key` on the new host (only `Authorization` is stripped). | Redirects disabled; a 3xx response is an error. |
| 2 | High | Portfolio names from CSV files or `--portfolio` were formatted into the URL path unvalidated, so `../` segments could redirect an authenticated request to another API path. | Identifier regex and full-path validation before every request. |
| 3 | Medium | Endpoint control was split: one allowlist in the client, separate URL construction in discovery, history and diagnostics. | One allowlist and one transport function for all requests. |
| 4 | Medium | A key containing control characters could be echoed by the HTTP library in an exception message. No general redaction layer existed. | Key format check, redaction of exceptions and logs, original network exceptions suppressed. |
| 5 | Medium | Discovery and history downloads had incomplete or no response size limits; history had no retry policy. | Streaming size cap and shared bounded retries. |
| 6 | Medium | Benchmark and 50/50 pair returns were compounded across missing months. | No total is produced unless the common months are contiguous. |
| 7 | Low | Account P&L endpoints were allowlisted but unused. | Removed (least privilege). |
| 8 | Low | Diagnostics preferred `.env` over the process environment while the client did the opposite. | Same precedence everywhere; an override is still reported. |
| 9 | Low | API-supplied text was written to CSV without formula neutralisation. | Text cells starting with formula characters are prefixed. |
| 10 | Low | Downloaded returns were written into the tracked `data/` directory. | Default target is `output/returns.csv`, which is ignored by Git. |
| 11 | Low | Holdings above 100% were labelled partial; duplicate holdings were accepted. | `INCONSISTENT_WEIGHTS` status; duplicates rejected. |
| 12 | Maintainability | `smart.py` duplicated the monthly logic of `research_engine.py` with different field names; dead code and a path heuristic in history acquisition. | Legacy analyzer and dead code removed. |

No credentials or personal data were found in the source files. The CSV files in `data/` contained only header rows.

## OWASP API Security Top 10 (2023) mapping

The project consumes an API and exposes none, so only the client-side items apply.

- API7 Server Side Request Forgery: fixed origin, path and parameter allowlist, no redirects.
- API8 Security Misconfiguration: secrets outside the repository, CI token limited to read access.
- API9 Improper Inventory Management: single endpoint inventory, unverified endpoint flagged in code.
- API10 Unsafe Consumption of APIs: size limits, schema validation, reconciliation, output escaping.

## Residual risks

- `portfolio_search` comes from a third-party client and is not confirmed by the official reference. Whether its use complies with the provider's terms is the operator's responsibility; remove it from the allowlist if in doubt.
- The official reference documents the gain endpoint for investor usernames. Coverage of Smart Portfolios is not stated there.
- Redaction cannot protect against a debugger, a memory dump or tooling that captures local variables.
- `requests` is pinned by range, not by hash.
- System proxy settings are honoured; TLS verification stays enabled.

## Architectural rationale

Portal pages present each portfolio separately, which limits transparent comparison on uniform metrics: identical common period, pairwise correlation and holdings concentration. This project computes those from explicit, source-attributed inputs.

Read-only and fail-closed behaviour protects data integrity. A missing or inconsistent series is marked `INCOMPLETE`, and computed figures stay `CALCULATED_UNRECONCILED` until checked against the source. The alternative, scraping pages or filling gaps with estimates, would produce numbers that look precise and cannot be audited, and unauthorised scraping may breach the provider's terms.
