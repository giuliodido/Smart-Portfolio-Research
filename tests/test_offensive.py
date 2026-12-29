"""Attack-driven tests: hostile CSV, JSON and names."""
import base64
import contextlib
import hashlib
import io
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import main
from src.api.allowlist import EndpointNotAllowed, build_url
from src.api.etoro_client import EtoroError, get_json
from src.engine.research import load_returns, load_universe, read_csv, run
from src.reporting.csv_io import write_csv
from src.reporting.html_report import write_report

ROOT = Path(__file__).resolve().parents[1]
HEADER = "portfolio,date,return_pct,source_url,frequency\n"
SRC = "https://example.org"


def csv_file(tmp, name, body):
    path = Path(tmp) / name
    path.write_text(body, encoding="utf-8")
    return path


class HostileInputTests(unittest.TestCase):
    def test_non_finite_and_overflowing_returns_rejected(self):
        for value in ("nan", "inf", "-inf", "1e309", "1e200"):
            with self.subTest(value=value), tempfile.TemporaryDirectory() as tmp, self.assertRaises(ValueError):
                load_returns(csv_file(tmp, "r.csv", HEADER + f"A,2026-01,{value},{SRC},monthly\n"))

    def test_non_finite_holding_weight_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            csv_file(tmp, "holdings.csv", f"portfolio,instrument,weight_pct,source_url\nA,X,nan,{SRC}\n")
            with self.assertRaises(ValueError), contextlib.redirect_stdout(io.StringIO()):
                run(Path(tmp), Path(tmp) / "out")

    def test_truncated_row_is_a_controlled_error(self):
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(ValueError):
            load_returns(csv_file(tmp, "r.csv", HEADER + "A,2026-01\n"))

    def test_oversized_file_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = csv_file(tmp, "r.csv", HEADER)
            with patch("src.engine.research.MAX_BYTES", 10), self.assertRaises(ValueError):
                read_csv(path, {"portfolio"})

    def test_same_name_in_both_categories_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            row = HEADER + f"A,2026-01,1,{SRC},monthly\n"
            with self.assertRaises(ValueError):
                load_universe(csv_file(tmp, "a.csv", row), csv_file(tmp, "b.csv", row))

    @patch.dict(os.environ, {"ETORO_API_KEY": "test-api", "ETORO_USER_KEY": "test-user"})
    def test_deeply_nested_json_is_a_controlled_error(self):
        body = b"[" * 200_000 + b"]" * 200_000
        with self.assertRaises(EtoroError):
            get_json("watchlists", transport=lambda *_: (200, body))

    def test_ssrf_names_rejected(self):
        for name in ("@evil.test", "//evil.test", "a\r\nHost: evil.test", "a\n", "%2e%2e", "a\\..\\b", "http://169.254.169.254"):
            with self.subTest(name=name), self.assertRaises(EndpointNotAllowed):
                build_url("monthly_gain", username=name)

    def test_formula_cells_neutralised(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "o.csv"
            write_csv(path, [{"a": v} for v in ("=cmd|'/c calc'!A1", "+1", "-1", "@x", "\t=1", "\n=1")], ["a"])
            cells = path.read_text(encoding="utf-8-sig")
            self.assertEqual(cells.count("'"), 8)

    def test_hostile_values_cannot_leave_attributes(self):
        name = "x' onmouseover='alert(1)\"><script>alert(2)</script>"
        results = {"monthly": {name: {"2026-01": .1}}, "metrics": [{"portfolio": name}],
                   "benchmarks": [], "concentration": [], "themes": {name: name}, "assets": {name: [name]}}
        with tempfile.TemporaryDirectory() as tmp:
            page = write_report(results, tmp).read_text(encoding="utf-8")
        self.assertNotIn("<script>alert", page)
        self.assertNotIn("onmouseover='", page)

    def test_hostile_name_is_never_used_as_a_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "data"
            root.mkdir()
            csv_file(root, "returns.csv", HEADER + f"../../escape,2026-01,1,{SRC},monthly\n")
            with contextlib.redirect_stdout(io.StringIO()):
                main.analyze(root, root / "returns.csv", Path(tmp) / "out")
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ["data", "out"])


class DashboardTests(unittest.TestCase):
    def test_categories_labelled_and_script_pinned_by_hash(self):
        data = ROOT / "data" / "demo"
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            main.analyze(data, data / "returns.csv", tmp)
            page = (Path(tmp) / "report.html").read_text(encoding="utf-8")
            rankings = (Path(tmp) / "smart_rankings.csv").read_text(encoding="utf-8-sig")
        for expected in ("data-kind='CopyTrader'", "data-kind='Smart Portfolio'", "data-data='incomplete'", 'id="f-sortino"'):
            self.assertIn(expected, page)
        self.assertNotIn("script-src 'unsafe-inline'", page)
        script = re.search(r"<script>(.*?)</script>", page, re.S).group(1)
        self.assertIn(base64.b64encode(hashlib.sha256(script.encode()).digest()).decode(), page)
        self.assertEqual({line.split(",")[0] for line in rankings.splitlines()[1:]}, {"CopyTrader", "Smart Portfolio"})


if __name__ == "__main__":
    unittest.main()
