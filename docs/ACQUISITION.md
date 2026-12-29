# Data acquisition

All requests are `GET`, require local read-only credentials and the `--live` flag.

## Monthly history

`GET /api/v2/portfolios/{username}/gain/monthly`, part of the [eToro public API](https://api-portal.etoro.com/) gain time series. The current partial month is excluded and the compounded gains must match `totalGain`. Successful rows are merged into `output/returns.csv`; results per portfolio are recorded in `output/history_audit.json`. Availability for a given Smart Portfolio depends on the account and is not guaranteed.

Portfolio names come from `--portfolio`, otherwise from `output/discovered_catalog.csv` and `data/catalog.csv`.

## Discovery (experimental)

`GET /api/v1/portfolios/search?type=smart-portfolio`. Observed in the third-party [etoro-mcp](https://github.com/florinel-chis/etoro-mcp/blob/master/src/etoro_mcp/tools/users.py) client, not confirmed by the official reference. It may return 403, 404, no results or another schema. A successful run is a sample, not a census.

Outputs: `output/discovered_catalog.csv`, `output/discovery_audit.json` and `output/discovery_raw/`. Raw responses stay local; do not share them.
