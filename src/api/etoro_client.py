"""The only module that opens network connections."""
import json
import os
import re
import time
import uuid
from pathlib import Path

import requests

from .allowlist import EndpointNotAllowed, build_url, validate_request
from .redaction import SecretHeaders, register_secret

MAX_BYTES = 4_000_000
TIMEOUT = 20
KEY_NAMES = ("ETORO_API_KEY", "ETORO_USER_KEY")


class EtoroError(Exception):
    """API failure with a message that is safe to display."""
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def read_env_file(path=".env"):
    """Parse KEY=VALUE pairs from a local .env file."""
    values = {}
    file = Path(path)
    if file.is_file():
        for line in file.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key, value = key.strip(), value.strip().strip('"').strip("'")
            if key in (*KEY_NAMES, "ETORO_ENV"):
                values[key] = value
                if key in KEY_NAMES:
                    register_secret(value)
    return values


def load_env(path=".env"):
    """Process environment takes precedence over .env, so CI or a secret manager wins."""
    for key, value in read_env_file(path).items():
        os.environ.setdefault(key, value)


def client_headers():
    """Build the authentication headers. Raises EtoroError on missing or malformed keys."""
    keys = [os.environ.get(name, "").strip() for name in KEY_NAMES]
    if not all(keys):
        raise EtoroError("Missing ETORO_API_KEY / ETORO_USER_KEY in local .env")
    for key in keys:
        register_secret(key)
        # HTTP libraries echo the raw value when rejecting a malformed header.
        if not re.fullmatch(r"[\x21-\x7e]{1,4096}", key):
            raise EtoroError("API key contains characters that are not valid in an HTTP header")
    return SecretHeaders({"x-api-key": keys[0], "x-user-key": keys[1],
                          "x-request-id": str(uuid.uuid4()), "Accept": "application/json"})


def send(url, headers, timeout=TIMEOUT):
    """Single GET. Returns (status, body)."""
    validate_request("GET", url)
    with requests.Session() as session:
        # requests strips only Authorization on cross-host redirects; custom key headers would follow.
        with session.get(url, headers=headers, timeout=timeout,
                         allow_redirects=False, stream=True) as response:
            body = bytearray()
            if response.status_code < 300:
                for chunk in response.iter_content(65536):
                    body += chunk
                    if len(body) > MAX_BYTES:
                        raise EtoroError("Response too large")
            return response.status_code, bytes(body)


def _reject_constant(_):
    raise ValueError("Non-finite number in JSON")


def get_json(name, params=None, username=None, attempts=3, transport=send,
             sleep=time.sleep, headers=None):
    """GET an allowlisted endpoint with bounded retries on 429/5xx/network errors."""
    try:
        url = build_url(name, params, username)
    except EndpointNotAllowed as exc:
        raise EtoroError(str(exc)) from None
    for attempt in range(attempts):
        last = attempt == attempts - 1
        try:
            status, body = transport(url, headers or client_headers(), TIMEOUT)
        except (requests.RequestException, OSError, ValueError) as exc:
            if last:
                # Original exception is dropped: it can carry the prepared request and its headers.
                raise EtoroError(f"Network error for {name}: {type(exc).__name__}") from None
        else:
            if status in (401, 403):
                raise EtoroError(f"eToro HTTP {status}: check key, scope, environment and access", status)
            if 300 <= status < 400:
                raise EtoroError(f"eToro HTTP {status}: redirect refused for {name}", status)
            retryable = status == 429 or status >= 500
            if status >= 400 and (not retryable or last):
                raise EtoroError(f"eToro HTTP {status} for {name}", status)
            if status < 300:
                if len(body) > MAX_BYTES:
                    raise EtoroError("Response too large")
                try:
                    payload = json.loads(body.decode("utf-8"), parse_constant=_reject_constant)
                except (UnicodeError, ValueError, RecursionError):
                    raise EtoroError(f"Invalid JSON from {name}") from None
                if not isinstance(payload, (dict, list)):
                    raise EtoroError(f"Unexpected response type from {name}")
                return payload
        sleep(min(2 ** attempt, 4))
    raise EtoroError("Retries exhausted")
