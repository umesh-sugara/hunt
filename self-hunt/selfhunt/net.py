"""The only module that opens connections: HTTPS GET to an allowlist of public feeds (C7).
One stated exception: the opt-in `--with-ats` source (sources/ats.py) reuses HUNT's board readers,
which fetch with HUNT's own GET-only client; it is off by default and never runs in tests."""
from __future__ import annotations

import urllib.request
from urllib.parse import urlparse

ALLOWED_HOSTS = frozenset({
    "hn.algolia.com",
    "remoteok.com",
    "weworkremotely.com",
    "api.github.com",
    "boards-api.greenhouse.io",
    "api.lever.co",
    "api.ashbyhq.com",
})
USER_AGENT = "selfhunt/0.1 (+https://github.com/umesh-sugara)"


class NotAllowed(ValueError):
    pass


def check(url: str) -> None:
    parts = urlparse(url)
    if parts.scheme != "https" or parts.hostname not in ALLOWED_HOSTS:
        raise NotAllowed(f"refused: {url}")


MAX_BYTES = 8 * 1024 * 1024  # the WWR feed is ~2.4 MB


class AllowlistRedirect(urllib.request.HTTPRedirectHandler):
    """Every redirect hop is checked too, so an allowlisted host cannot bounce a GET elsewhere."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_OPENER = urllib.request.build_opener(AllowlistRedirect)


def http_get(url: str, timeout: float = 20.0) -> str:
    check(url)
    req = urllib.request.Request(url, method="GET", headers={"User-Agent": USER_AGENT})
    with _OPENER.open(req, timeout=timeout) as resp:  # noqa: S310 - scheme/host checked above
        return resp.read(MAX_BYTES).decode("utf-8", errors="replace")
