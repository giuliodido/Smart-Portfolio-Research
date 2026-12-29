"""CSV writer that neutralises spreadsheet formulas."""
import csv

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\n")


def write_csv(path, rows, fields, numeric=()):
    """Text cells that a spreadsheet would execute as formulas are prefixed with a quote."""
    with open(path, "w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({
                k: "'" + v if k not in numeric and isinstance(v, str) and v.startswith(_FORMULA_PREFIXES) else v
                for k, v in row.items()})
