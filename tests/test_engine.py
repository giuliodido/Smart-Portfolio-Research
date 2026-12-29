import datetime as dt
import tempfile
import unittest
from pathlib import Path

from src.engine.research import compound, drawdown, load_returns, pearson, period_total, run, summarize, weight_status
from src.engine.risk_lab import stats

SRC = "https://example.org"
HEADER = "portfolio,date,return_pct,source_url,frequency\n"


def monthly(*pairs):
    return {("monthly", m): {"r": r, "source": SRC} for m, r in pairs}


class MetricTests(unittest.TestCase):
    def test_compounding_and_drawdown(self):
        self.assertAlmostEqual(compound([.1, -.1]), -.01)
        self.assertAlmostEqual(drawdown([.2, -.25]), -.25)

    def test_cagr_of_constant_growth(self):
        s = stats([0.01] * 12)
        self.assertAlmostEqual(s["cagr_pct"], (1.01 ** 12 - 1) * 100, places=4)
        self.assertEqual(s["max_drawdown_pct"], 0)
        self.assertIsNone(s["sharpe_zero_rf"])

    def test_drawdown_and_recovery(self):
        s = stats([0.2, -0.5, 1.0])
        self.assertEqual(s["max_drawdown_pct"], -50.0)
        self.assertEqual(s["longest_underwater_months"], 1)

    def test_unreconciled_and_incomplete_statuses(self):
        ok = summarize("P", monthly(("2026-01", .1), ("2026-02", -.1)))
        self.assertEqual(ok["status"], "CALCULATED_UNRECONCILED")
        self.assertEqual(ok["max_drawdown_resolution"], "month_end_only")
        gap = summarize("P", monthly(("2026-01", .1), ("2026-03", .1)))
        self.assertEqual(gap["status"], "INCOMPLETE")
        self.assertNotIn("cagr_pct", gap)

    def test_correlation_needs_six_points(self):
        self.assertIsNone(pearson([1, 2], [2, 3]))

    def test_no_total_across_missing_month(self):
        months = [f"2026-{m:02d}" for m in (1, 2, 3, 5, 6, 7)]
        self.assertIsNone(period_total(months, [.01] * 6))

    def test_weight_status(self):
        self.assertEqual([weight_status(w) for w in (60, 100, 130)],
                         ["PARTIAL_HOLDINGS", "COMPLETE_WEIGHTS", "INCONSISTENT_WEIGHTS"])


class InputTests(unittest.TestCase):
    def load(self, row):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "returns.csv"
            path.write_text(HEADER + row, encoding="utf-8")
            return load_returns(path)

    def test_invalid_rows_rejected(self):
        good = f"A,2026-01,2,{SRC},monthly\n"
        for rows in (good + good, "A,2026-01,2,,monthly\n", f"A,2026-13,2,{SRC},monthly\n",
                     f"A,2026-01,nan,{SRC},monthly\n", f"A,2026-01,-101,{SRC},monthly\n"):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                self.load(rows)

    def test_empty_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(run(Path(tmp), Path(tmp) / "output")["audit"]["portfolios_with_returns"], 0)
