"""Polite HTTP fetching with the standard library.

renewscan only ever requests public pages, the way a browser would: no login,
no form submission, no probing for hidden paths, at most a handful of pages per
site, and robots.txt is respected.
"""

from __future__ import annotations

import gzip
import time
import urllib.error
import urllib.request
import urllib.robotparser
import zlib
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

from . import __version__

USER_AGENT = f"renewscan/{__version__} (+https://github.com/aryan17o6/renewscan)"
MAX_BYTES = 3_000_000


@dataclass
class Page:
    url: str
    final_url: str = ""
    status: int = 0
    headers: dict[str, str] = field(default_factory=dict)
    html: str = ""
    error: str = ""

    @property
    def ok(self) -> bool:
        return not self.error and 200 <= self.status < 400 and bool(self.html)


def normalize_target(target: str) -> str:
    """``example.com`` -> ``https://example.com/``."""
    target = target.strip()
    if "://" not in target:
        target = "https://" + target
    parts = urlsplit(target)
    return f"{parts.scheme}://{parts.netloc}{parts.path or '/'}"


class Fetcher:
    def __init__(self, timeout: float = 15, delay: float = 0.5, respect_robots: bool = True,
                 user_agent: str = USER_AGENT):
        self.timeout = timeout
        self.delay = delay
        self.respect_robots = respect_robots
        self.user_agent = user_agent
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}
        self._last = 0.0

    def allowed(self, url: str) -> bool:
        if not self.respect_robots:
            return True
        parts = urlsplit(url)
        base = f"{parts.scheme}://{parts.netloc}"
        if base not in self._robots:
            rp = urllib.robotparser.RobotFileParser()
            try:
                page = self._raw(base + "/robots.txt")
                rp.parse(page.html.splitlines() if page.status == 200 else [])
            except Exception:  # noqa: BLE001 - unreachable robots.txt means no rules
                rp.parse([])
            self._robots[base] = rp
        rp = self._robots[base]
        return True if rp is None else rp.can_fetch(self.user_agent, url)

    def get(self, url: str) -> Page:
        if not self.allowed(url):
            return Page(url=url, error="blocked by robots.txt")
        return self._raw(url)

    def head_scheme(self, host: str) -> Page:
        """Fetch ``http://host/`` without following redirects, to see where it sends you."""
        url = f"http://{host}/"

        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k):  # noqa: ANN002, ANN003
                return None

        opener = urllib.request.build_opener(NoRedirect)
        req = urllib.request.Request(url, headers={"User-Agent": self.user_agent})
        try:
            with opener.open(req, timeout=self.timeout) as r:  # noqa: S310
                return Page(url=url, final_url=r.geturl(), status=r.status, headers=dict(r.headers))
        except urllib.error.HTTPError as e:
            return Page(url=url, final_url=url, status=e.code, headers=dict(e.headers or {}))
        except Exception as e:  # noqa: BLE001
            return Page(url=url, error=str(e))

    def _raw(self, url: str) -> Page:
        wait = self.delay - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        self._last = time.monotonic()
        req = urllib.request.Request(url, headers={
            "User-Agent": self.user_agent,
            "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5",
            "Accept-Language": "en-IN,en;q=0.9,hi;q=0.6",
            "Accept-Encoding": "gzip, deflate",
        })
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:  # noqa: S310
                body = r.read(MAX_BYTES)
                enc = (r.headers.get("Content-Encoding") or "").lower()
                if enc == "gzip":
                    body = gzip.decompress(body)
                elif enc == "deflate":
                    body = zlib.decompress(body)
                charset = r.headers.get_content_charset() or "utf-8"
                return Page(url=url, final_url=r.geturl(), status=r.status,
                            headers={k.lower(): v for k, v in r.headers.items()},
                            html=body.decode(charset, errors="replace"))
        except urllib.error.HTTPError as e:
            return Page(url=url, final_url=url, status=e.code, error=f"HTTP {e.code}")
        except Exception as e:  # noqa: BLE001
            return Page(url=url, error=f"{type(e).__name__}: {e}")


def same_site(a: str, b: str) -> bool:
    ha, hb = urlsplit(a).hostname or "", urlsplit(b).hostname or ""
    strip = lambda h: h[4:] if h.startswith("www.") else h  # noqa: E731
    return strip(ha) == strip(hb) or strip(hb).endswith("." + strip(ha))


def absolute(base: str, href: str) -> str:
    return urljoin(base, href.strip())
