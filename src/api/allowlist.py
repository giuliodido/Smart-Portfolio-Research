"""Single source of truth for every network destination this project may reach."""
import re
from dataclasses import dataclass, field
from urllib.parse import parse_qsl, urlencode, urlsplit

SCHEME = "https"
HOST = "public-api.etoro.com"

# Must start with an alphanumeric or underscore, so "." and ".." cannot form a path segment.
USERNAME = r"[A-Za-z0-9_][A-Za-z0-9_.-]{1,99}"


class EndpointNotAllowed(ValueError):
    """Requested endpoint or parameter is outside the read-only allowlist."""
    pass


@dataclass(frozen=True)
class Endpoint:
    """Permitted GET endpoint with its accepted query parameters."""
    template: str
    query: dict = field(default_factory=dict)
    documented: bool = True

    @property
    def path_pattern(self):
        """Regular expression matching the endpoint path."""
        return re.escape(self.template).replace(re.escape("{username}"), USERNAME)


ENDPOINTS = {
    "watchlists": Endpoint("/api/v1/watchlists"),
    "market_search": Endpoint("/api/v1/market-data/search",
                              {"internalSymbolFull": r"[A-Za-z0-9._-]{1,20}"}),
    "monthly_gain": Endpoint("/api/v2/portfolios/{username}/gain/monthly"),
    # Observed in a third-party client, not confirmed in the official reference.
    "portfolio_search": Endpoint("/api/v1/portfolios/search",
                                 {"type": r"smart-portfolio", "query": r"[A-Za-z0-9 _.-]{1,80}",
                                  "limit": r"100|[1-9][0-9]?"}, documented=False),
}


def validate_request(method, url):
    """Reject anything that is not an exact GET match; returns the endpoint name."""
    if method != "GET":
        raise EndpointNotAllowed("Only GET requests are permitted")
    parts = urlsplit(url)
    # Exact netloc comparison also rejects userinfo, explicit ports and look-alike hosts.
    if parts.scheme != SCHEME or parts.netloc != HOST or parts.fragment:
        raise EndpointNotAllowed("URL is outside the permitted origin")
    for name, endpoint in ENDPOINTS.items():
        if re.fullmatch(endpoint.path_pattern, parts.path):
            pairs = parse_qsl(parts.query, keep_blank_values=True)
            if len(pairs) != len({k for k, _ in pairs}):
                raise EndpointNotAllowed("Duplicate query parameter")
            for key, value in pairs:
                if key not in endpoint.query or not re.fullmatch(endpoint.query[key], value):
                    raise EndpointNotAllowed("Unsupported query parameter")
            return name
    raise EndpointNotAllowed("Path is not in the read-only allowlist")


def build_url(name, params=None, username=None):
    """Build an allowlisted URL. Raises EndpointNotAllowed."""
    if name not in ENDPOINTS:
        raise EndpointNotAllowed("Endpoint is not in the read-only allowlist")
    path = ENDPOINTS[name].template
    if "{username}" in path:
        if not isinstance(username, str) or not re.fullmatch(USERNAME, username):
            raise EndpointNotAllowed("Invalid portfolio identifier")
        path = path.replace("{username}", username)
    url = f"{SCHEME}://{HOST}{path}"
    if params:
        url += "?" + urlencode(params)
    validate_request("GET", url)
    return url
