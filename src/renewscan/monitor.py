"""Monitoring: re-scan authorised sites on a schedule and report what changed.

Monitoring means visiting a site again and again, so it only runs for sites
whose owner has authorised it. Every entry in the config must name who
authorised it and when; entries without that are refused, not scanned.

Config (YAML)::

    sites:
      - url: example.com
        jurisdictions: ca,nyc
        audience: b2c
        authorized_by: "Jane Doe, Head of Legal, Example Inc <jane@example.com>"
        authorization_date: 2026-12-11
        authorization_note: "Order form #12"

Run it from cron or a scheduled CI job; it exits 1 when a new high possible gap appears.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from . import safety
from .fetch import Fetcher
from .scan import scan


@dataclass
class SiteChange:
    url: str
    status: str                      # scanned | refused | stopped | error
    message: str = ""
    new: list[dict] = field(default_factory=list)
    resolved: list[dict] = field(default_factory=list)
    still_open: int = 0

    @property
    def new_high(self) -> bool:
        return any(g["severity"] == "high" for g in self.new)


def load_config(path: str | Path) -> list[dict]:
    data = yaml.safe_load(Path(path).read_text("utf-8")) or {}
    sites = data.get("sites") or []
    if not isinstance(sites, list) or not sites:
        raise ValueError(f"{path}: expected a 'sites:' list")
    return sites


def check_authorization(entry: dict) -> str | None:
    """Return a reason to refuse, or None if the entry is properly authorised."""
    if not str(entry.get("url", "")).strip():
        return "missing url"
    by = str(entry.get("authorized_by") or "").strip()
    if len(by) < 3:
        return "no 'authorized_by': monitoring needs the site owner's authorization"
    when = entry.get("authorization_date")
    if not when:
        return "no 'authorization_date'"
    try:
        d = when if isinstance(when, dt.date) else dt.date.fromisoformat(str(when))
    except ValueError:
        return "authorization_date must be YYYY-MM-DD"
    if d > dt.date.today():
        return "authorization_date is in the future"
    return None


def _slug(url: str) -> str:
    return re.sub(r"[^a-z0-9.-]+", "_", url.lower().split("//")[-1].strip("/"))[:80] or "site"


def _gap_key(f: dict) -> str:
    return f["check"]


def run(config: str | Path, state_dir: str | Path = ".renewscan-monitor", fetcher: Fetcher | None = None,
        audit: safety.AuditLog | None = None, as_of: dt.date | None = None) -> list[SiteChange]:
    state = Path(state_dir)
    changes: list[SiteChange] = []
    for entry in load_config(config):
        url = str(entry.get("url", "")).strip()
        why = check_authorization(entry)
        if why:
            changes.append(SiteChange(url or "?", "refused", why))
            continue
        policy = safety.authorized_policy(str(entry["authorized_by"]))
        r = scan(url, jurisdictions=entry.get("jurisdictions", "all"), audience=entry.get("audience", "b2c"),
                 as_of=as_of, policy=policy, fetcher=fetcher, audit=audit)
        if not r.findings:
            changes.append(SiteChange(url, "stopped" if r.stopped else "error",
                                      r.stopped or "; ".join(r.errors) or "nothing scanned"))
            continue
        now = r.to_dict()
        gaps_now = {_gap_key(f): f for f in now["findings"] if f["severity"] in ("high", "medium", "low")}
        folder = state / _slug(url)
        folder.mkdir(parents=True, exist_ok=True)
        last_path = folder / "last.json"
        before = json.loads(last_path.read_text("utf-8")) if last_path.exists() else None
        gaps_before = ({_gap_key(f): f for f in before["findings"] if f["severity"] in ("high", "medium", "low")}
                       if before else {})
        ch = SiteChange(url, "scanned", "first scan, baseline saved" if before is None else "compared with last scan")
        if before is not None:
            ch.new = [{"check": k, "title": v["title"], "severity": v["severity"]} for k, v in gaps_now.items()
                      if k not in gaps_before]
            ch.resolved = [{"check": k, "title": v["title"], "severity": v["severity"]} for k, v in gaps_before.items()
                           if k not in gaps_now]
        ch.still_open = len(gaps_now)
        stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        (folder / f"{stamp}.json").write_text(json.dumps(now, indent=2, ensure_ascii=False), "utf-8")
        last_path.write_text(json.dumps(now, indent=2, ensure_ascii=False), "utf-8")
        changes.append(ch)
    return changes


def summary(changes: list[SiteChange]) -> str:
    lines = ["renewscan monitor", ""]
    for c in changes:
        lines.append(f"{c.url}: {c.status} · {c.message}")
        for g in c.new:
            lines.append(f"   NEW {g['severity'].upper():6} possible gap: {g['title']}")
        for g in c.resolved:
            lines.append(f"   RESOLVED       {g['title']}")
        if c.status == "scanned":
            lines.append(f"   open possible gaps: {c.still_open}")
    lines += ["", "Not legal advice. Sites are monitored only with the owner's recorded authorization."]
    return "\n".join(lines) + "\n"
