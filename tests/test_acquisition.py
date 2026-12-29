import contextlib
import datetime as dt
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.api import acquisition, history

TODAY = dt.date(2026, 10, 21)
KEYS = {"ETORO_API_KEY": "test-api", "ETORO_USER_KEY": "test-user"}


def gains(*values):
    return [{"date": f"2026-{m:02d}-01", "gain": g} for m, g in values]


def quiet(function, *args, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()):
        return function(*args, **kwargs)


class DiscoveryTests(unittest.TestCase):
    def test_only_valid_smart_portfolios_accepted(self):
        result = acquisition.validate_search({"results": [
            {"username": "AI-Revolution", "type": "smart-portfolio"},
            {"username": "person", "type": "trader"},
            {"username": "../../escape", "type": "smart-portfolio"}]})
        self.assertEqual([r["portfolio"] for r in result], ["AI-Revolution"])

    def test_schema_failure(self):
        with self.assertRaises(ValueError):
            acquisition.validate_search({"people": []})

    @patch.dict(os.environ, KEYS)
    def test_search_url(self):
        def transport(url, headers, timeout):
            self.assertIn("type=smart-portfolio", url)
            return 200, b'{"results":[]}'
        self.assertEqual(acquisition.search("tech", transport=transport), {"results": []})

    def test_deduplication_formula_escaping_and_empty_run(self):
        payload = {"results": [{"username": "BigTech", "type": "smart-portfolio", "fullName": "=1+1"}]}
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(quiet(acquisition.run, ["a", "b"], tmp, fetch=lambda _: payload), 0)
            content = (Path(tmp) / "discovered_catalog.csv").read_text(encoding="utf-8-sig")
            self.assertEqual(content.count("BigTech"), 1)
            self.assertIn("'=1+1", content)
            self.assertEqual(quiet(acquisition.run, ["a"], tmp, fetch=lambda _: {"results": []}), 2)


class HistoryTests(unittest.TestCase):
    def test_reconciles_and_excludes_current_month(self):
        payload = {"username": "BigTech", "gains": gains((8, .1), (9, -.05), (10, .02)),
                   "totalGain": 1.1 * 0.95 * 1.02 - 1}
        self.assertEqual(history.validate_monthly(payload, "BigTech", TODAY),
                         [("2026-08", .1), ("2026-09", -.05)])

    def test_rejected_payloads(self):
        for payload in ({"gains": gains((8, .1)), "totalGain": .5},
                        {"gains": gains((8, .1), (8, .1)), "totalGain": .21},
                        {"gains": [{"date": "2026-08-01"}], "totalGain": 0},
                        {"username": "Other", "gains": gains((8, .1)), "totalGain": .1},
                        {"gains": gains((8, .1))}):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                history.validate_monthly(payload, "BigTech", TODAY)

    @patch.dict(os.environ, KEYS)
    def test_forbidden_portfolio_is_marked_incomplete(self):
        def transport(url, headers, timeout):
            if "/Blocked/" in url:
                return 403, b""
            return 200, json.dumps({"gains": [{"date": "2020-01-01", "gain": -.1}], "totalGain": -.1}).encode()
        with tempfile.TemporaryDirectory() as tmp:
            out, audit = Path(tmp) / "returns.csv", Path(tmp) / "audit.json"
            quiet(history.run, ["Blocked", "Good", "../x"], out, audit, delay=0, transport=transport)
            checks = {c["portfolio"]: c for c in json.loads(audit.read_text())["checks"]}
            self.assertEqual(checks["Blocked"]["status"], "INCOMPLETE")
            self.assertEqual(checks["Blocked"]["http_status"], 403)
            self.assertEqual(checks["../x"]["status"], "INCOMPLETE")
            self.assertIn("Good,2020-01,-10,", out.read_text(encoding="utf-8-sig"))
