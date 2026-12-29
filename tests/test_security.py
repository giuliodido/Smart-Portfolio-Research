import contextlib
import io
import logging
import os
import tempfile
import traceback
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import requests

from src.api import etoro_client, redaction
from src.api.allowlist import EndpointNotAllowed, build_url, validate_request
from src.api.connect import diagnose
from src.api.etoro_client import EtoroError, client_headers, get_json, load_env, send

API, USER = "secret-api-value", "secret-user-value"
KEYS = {"ETORO_API_KEY": API, "ETORO_USER_KEY": USER}
BASE = "https://public-api.etoro.com"


def never(*_):
    raise AssertionError("network must not be reached")


class AllowlistTests(unittest.TestCase):
    def test_non_get_methods_rejected(self):
        for method in ("POST", "PUT", "PATCH", "DELETE", "HEAD", "get"):
            with self.assertRaises(EndpointNotAllowed):
                validate_request(method, BASE + "/api/v1/watchlists")

    def test_foreign_or_malformed_urls_rejected(self):
        for url in ("http://public-api.etoro.com/api/v1/watchlists",
                    "https://public-api.etoro.com.evil.test/api/v1/watchlists",
                    "https://public-api.etoro.com@evil.test/api/v1/watchlists",
                    "https://public-api.etoro.com:8443/api/v1/watchlists",
                    "https://127.0.0.1/api/v1/watchlists",
                    BASE + "/api/v1/trading/execution/demo/market-open-orders",
                    BASE + "/api/v1/watchlists/../trading/info/real/pnl",
                    BASE + "/api/v1/watchlists%2F..",
                    BASE + "/api/v1/watchlists?x=1"):
            with self.subTest(url=url), self.assertRaises(EndpointNotAllowed):
                validate_request("GET", url)

    def test_path_injection_through_username_rejected(self):
        for name in ("..", "../..", "a/b", "a?x=1", "a#b", "a%2e", ""):
            with self.subTest(name=name), self.assertRaises(EndpointNotAllowed):
                build_url("monthly_gain", username=name)

    def test_client_rejects_unknown_endpoint_before_network(self):
        with self.assertRaises(EtoroError):
            get_json("execute_trade", transport=never)

    def test_transport_validates_url_itself(self):
        with self.assertRaises(EndpointNotAllowed):
            send("https://evil.test/", {})

    def test_redirects_are_not_followed(self):
        response = MagicMock(status_code=302)
        response.__enter__.return_value = response
        with patch.object(requests.Session, "get", return_value=response) as get:
            with patch.dict(os.environ, KEYS), self.assertRaisesRegex(EtoroError, "redirect refused"):
                get_json("watchlists")
        self.assertIs(get.call_args.kwargs["allow_redirects"], False)


class SecretLeakTests(unittest.TestCase):
    def assert_clean(self, text):
        self.assertNotIn(API, text)
        self.assertNotIn(USER, text)

    @patch.dict(os.environ, KEYS)
    def test_http_errors(self):
        for status in (400, 401, 403, 429, 500):
            with self.subTest(status=status), self.assertRaises(EtoroError) as caught:
                get_json("watchlists", transport=lambda *_: (status, b""), sleep=lambda _: None)
            self.assert_clean(str(caught.exception))

    @patch.dict(os.environ, KEYS)
    def test_network_error_traceback_is_clean(self):
        def fail(url, headers, timeout):
            raise requests.ConnectionError(f"failed with x-api-key: {headers['x-api-key']} {USER}")
        try:
            get_json("watchlists", transport=fail, sleep=lambda _: None)
        except EtoroError:
            self.assert_clean(traceback.format_exc())
        else:
            self.fail("expected EtoroError")

    @patch.dict(os.environ, {"ETORO_API_KEY": "bad\nsecret-api-value", "ETORO_USER_KEY": USER})
    def test_malformed_key_is_not_echoed(self):
        with self.assertRaises(EtoroError) as caught:
            client_headers()
        self.assert_clean(str(caught.exception))

    @patch.dict(os.environ, KEYS)
    def test_header_repr_and_log_records(self):
        redaction.install()
        headers = client_headers()
        self.assert_clean(repr(headers))
        stream = io.StringIO()
        logger = logging.getLogger("redaction-test")
        logger.propagate = False
        handler = logging.StreamHandler(stream)
        logger.addHandler(handler)
        self.addCleanup(logger.removeHandler, handler)
        logger.error("headers %s", dict(headers))
        try:
            raise RuntimeError(f"x-user-key: {USER} and {API}")
        except RuntimeError:
            logger.exception("failure")
        self.assert_clean(stream.getvalue())
        self.assertIn(redaction.MASK, stream.getvalue())

    def test_diagnostics_output_has_no_secrets(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True):
            env = Path(tmp) / ".env"
            env.write_text(f"ETORO_API_KEY={API}\nETORO_USER_KEY={USER}\n")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                result = diagnose(env, lambda *_: (403, b"body"))
            self.assertEqual([c["http_status"] for c in result["checks"]], [403, 403])
            self.assert_clean(str(result) + out.getvalue())


class ClientBehaviourTests(unittest.TestCase):
    @patch.dict(os.environ, KEYS)
    def test_retry_then_success(self):
        answers = iter([(429, b""), (200, b'{"ok": true}')])
        self.assertEqual(get_json("watchlists", transport=lambda *_: next(answers), sleep=lambda _: None),
                         {"ok": True})

    @patch.dict(os.environ, KEYS)
    def test_invalid_payloads_rejected(self):
        for body in (b"<html>", b'"text"', b'{"a": NaN}', b"\xff"):
            with self.subTest(body=body), self.assertRaises(EtoroError):
                get_json("watchlists", transport=lambda *_: (200, body))

    def test_process_environment_wins_over_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = Path(tmp) / ".env"
            env.write_text("ETORO_API_KEY=from-file\nETORO_USER_KEY=from-file\n")
            with patch.dict(os.environ, {"ETORO_API_KEY": "from-process"}, clear=True):
                load_env(env)
                self.assertEqual(os.environ["ETORO_API_KEY"], "from-process")
                self.assertEqual(os.environ["ETORO_USER_KEY"], "from-file")
