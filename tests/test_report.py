import contextlib
import io
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import main
from src.reporting.html_report import common_period, write_report

ROOT = Path(__file__).resolve().parents[1]


class ReportTests(unittest.TestCase):
    def test_demo_report_is_generated_offline(self):
        data = ROOT / "data" / "demo"
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            with patch.object(socket, "socket", side_effect=AssertionError("network used")):
                self.assertEqual(main.analyze(data, data / "returns.csv", tmp), 0)
            page = (Path(tmp) / "report.html").read_text(encoding="utf-8")
        for expected in ("Common-period comparison", "Correlation matrix", "Demo-Technology",
                         "INCOMPLETE", "Synthetic demo data", "36 months"):
            self.assertIn(expected, page)
        self.assertNotIn("src=", page)

    def test_names_are_escaped(self):
        name = "<img src=x onerror=alert(1)>"
        results = {"monthly": {name: {"2026-01": .1}}, "metrics": [{"portfolio": name}],
                   "benchmarks": [], "concentration": []}
        with tempfile.TemporaryDirectory() as tmp:
            self.assertNotIn("<img", write_report(results, tmp).read_text(encoding="utf-8"))

    def test_common_period_excludes_gapped_series(self):
        months = [f"2025-{m:02d}" for m in range(1, 13)]
        full = {m: .01 for m in months}
        gapped = {m: .01 for m in months if m != "2025-06"}
        rows, common, excluded = common_period({"A": full, "B": gapped})
        self.assertEqual(([r["portfolio"] for r in rows], len(common), excluded), (["A"], 12, ["B"]))
