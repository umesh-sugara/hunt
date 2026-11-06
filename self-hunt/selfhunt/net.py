"""The only module that opens connections: HTTPS GET to an allowlist of public feeds (C7)."""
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


def http_get(url: str, timeout: float = 20.0) -> str:
    check(url)
    req = urllib.request.Request(url, method="GET", headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - scheme/host checked above
        return resp.read().decode("utf-8", errors="replace")
