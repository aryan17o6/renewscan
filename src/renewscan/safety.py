"""Safety settings: keep scanning polite, permission-aware and easy to defend.

Two modes:

* **public** (default): for sites you do not own and have no agreement with.
  Reads at most 8 pages, waits 2 seconds between requests, obeys robots.txt,
  reads the site's terms first and **does not scan** if they forbid automated
  access, and stops as soon as the site refuses (401/403) or asks us to slow
  down (429/503).
* **authorized**: for a site whose owner has authorised the check (your own
  site, or a customer who asked for it). Requires the name of the person who
  authorised it, which is printed on the report and written to the audit log.
  robots.txt and refusals are still obeyed; terms that restrict automation are
  reported but do not stop the scan, because the owner has agreed.

Always on: an opt-out list (domains that asked not to be scanned are skipped),
an audit log of every request, and redaction of email addresses and phone
numbers from report evidence, so reports carry no personal data.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from .fetch import Page


@dataclass(frozen=True)
class Policy:
    mode: str                 # "public" | "authorized"
    authorized_by: str | None
    max_pages: int
    delay: float
    stop_if_terms_restrict: bool

    @property
    def label(self) -> str:
        return f"authorized by {self.authorized_by}" if self.mode == "authorized" else "public (no authorization)"


def public_policy() -> Policy:
    return Policy("public", None, max_pages=8, delay=2.0, stop_if_terms_restrict=True)


def authorized_policy(by: str) -> Policy:
    by = (by or "").strip()
    if len(by) < 3:
        raise ValueError("Authorized mode needs the name (and ideally email) of the person who authorised the scan, "
                         'e.g. --authorized-by "Jane Doe <jane@example.com>".')
    return Policy("authorized", by, max_pages=15, delay=0.5, stop_if_terms_restrict=False)


# ---------------------------------------------------------------- terms that restrict automated access

_AUTOMATION = (r"(?:scrap(?:e|er|ers|ing)|crawl(?:er|ers|ing)?|spider(?:s|ing)?|\brobots?\b|\bbots?\b|data\s+mining|"
               r"harvest(?:ing)?|automated\s+(?:means|systems?|tools?|software|access|queries|requests|data\s+collection|"
               r"scripts?|processes)|automatic\s+(?:means|devices?))")
_PROHIBIT = (r"(?:may\s+not|shall\s+not|must\s+not|will\s+not|agree\s+not\s+to|do\s+not|prohibit(?:ed|s)?|not\s+permitted|"
             r"forbidden|without\s+(?:our\s+)?(?:the\s+)?(?:express\s+)?(?:prior\s+)?(?:written\s+)?(?:consent|permission|authori[sz]ation))")
TERMS_RESTRICT = re.compile(rf"[^.]{{0,200}}?(?:{_PROHIBIT}[^.]{{0,200}}?{_AUTOMATION}|{_AUTOMATION}[^.]{{0,200}}?{_PROHIBIT})[^.]{{0,120}}",
                            re.I)


def terms_restrictions(text: str, limit: int = 2) -> list[str]:
    """Sentences in a site's terms that forbid scraping, crawling, bots or automated access."""
    out = []
    for m in TERMS_RESTRICT.finditer(text):
        s = " ".join(m.group(0).split())
        if 20 < len(s) and s not in out:
            out.append(s[:300])
        if len(out) >= limit:
            break
    return out


REFUSED = {401, 403}
SLOW_DOWN = {429, 503}


def refusal(page: Page) -> str | None:
    if page.error == "blocked by robots.txt":
        return "robots.txt does not allow this page for renewscan"
    if page.status in REFUSED:
        return f"the site refused automated access (HTTP {page.status}); not retried"
    if page.status in SLOW_DOWN:
        return f"the site asked us to slow down or stop (HTTP {page.status}); stopped"
    return None


# ---------------------------------------------------------------- personal data never goes into reports

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE = re.compile(r"(?<![\w$])(?:\+?\d[\d\-().\s]{7,}\d)(?![\w])")


def redact(text: str) -> str:
    return _PHONE.sub("[phone]", _EMAIL.sub("[email]", text))


# ---------------------------------------------------------------- opt-out list and audit log

def home_dir() -> Path:
    return Path(os.environ.get("RENEWSCAN_HOME", Path.home() / ".renewscan"))


def _domain(target: str) -> str:
    host = urlsplit(target if "://" in target else "https://" + target).hostname or target
    return host[4:] if host.startswith("www.") else host


def optout_file() -> Path:
    return home_dir() / "optout.txt"


def optouts() -> set[str]:
    f = optout_file()
    if not f.exists():
        return set()
    return {ln.strip().lower() for ln in f.read_text("utf-8").splitlines() if ln.strip() and not ln.startswith("#")}


def is_opted_out(target: str) -> bool:
    d = _domain(target).lower()
    return any(d == o or d.endswith("." + o) for o in optouts())


def add_optout(target: str) -> str:
    d = _domain(target).lower()
    f = optout_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    if d not in optouts():
        with f.open("a", encoding="utf-8") as fh:
            fh.write(d + "\n")
    return d


def remove_optout(target: str) -> bool:
    d = _domain(target).lower()
    current = optouts()
    if d not in current:
        return False
    optout_file().write_text("".join(x + "\n" for x in sorted(current - {d})), "utf-8")
    return True


class AuditLog:
    """Append-only JSON-lines record of every request: what, when, why, under which mode."""

    def __init__(self, path: Path | str | None = None, enabled: bool = True):
        self.enabled = enabled
        self.path = Path(path) if path else home_dir() / "audit.jsonl"

    def write(self, **event) -> None:
        if not self.enabled:
            return
        event = {"time": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), **event}
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(event, ensure_ascii=False) + "\n")
        except OSError:
            pass  # never fail a scan because the log could not be written


class AuditedFetcher:
    """Wraps a fetcher: logs every request and stops the scan once the site refuses or asks us to slow down."""

    def __init__(self, inner, audit: AuditLog, policy: Policy, target: str):
        self.inner, self.audit, self.policy, self.target = inner, audit, policy, target
        self.stopped: str | None = None
        self.requests = 0

    def allowed(self, url: str) -> bool:
        return self.inner.allowed(url) if hasattr(self.inner, "allowed") else True

    def get(self, url: str) -> Page:
        if self.stopped:
            return Page(url=url, error=f"not fetched: {self.stopped}")
        page = self.inner.get(url)
        self.requests += 1
        why = refusal(page)
        self.audit.write(event="request", target=self.target, url=url, status=page.status, error=page.error or None,
                         mode=self.policy.mode, authorized_by=self.policy.authorized_by)
        if why and (page.status in REFUSED | SLOW_DOWN or self.requests == 1):
            self.stopped = why
        return page

    def close(self) -> None:
        if hasattr(self.inner, "close"):
            self.inner.close()
