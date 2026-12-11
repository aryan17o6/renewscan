"""Command line: ``renewscan scan example.com -j ca,nyc``."""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import re
import sys
from pathlib import Path

from . import __version__, monitor, rules, safety
from .fetch import Fetcher
from .model import NOTICE
from .report import html_report, markdown, terminal
from .scan import scan

EPILOG = """examples:
  renewscan scan example.com -j ca,ny,nyc
  renewscan scan example.com -j ca --html report.html --by "Your Name"
  renewscan scan example.com -j la --as-of 2027-01-01        # see rules that start later
  renewscan batch sites.csv -j ca,nyc -o reports/
  renewscan scan mysite.com -j ca --authorized-by "Jane Doe <jane@mysite.com>"
  renewscan monitor monitor.yaml                             # only sites whose owners authorised it
  renewscan optout add example.com                           # never scan this domain again
  renewscan rules                                            # list rule packs

renewscan reads public pages only: no logins, no purchases, no payment fields, no CAPTCHAs.
It is not legal advice and does not decide which laws apply to a business.
"""


def _common(p: argparse.ArgumentParser) -> None:
    g = p.add_argument_group("what to check against (you choose; renewscan does not decide what applies)")
    g.add_argument("-j", "--jurisdictions", default="all",
                   help="comma-separated: ca, ny, nyc, la, us (default: all packs, labelled as not selected)")
    g.add_argument("--audience", choices=["b2c", "b2b"], default="b2c",
                   help="who the subscription is sold to; b2b skips consumer-only packs (default b2c)")
    g.add_argument("--as-of", type=dt.date.fromisoformat, default=None, metavar="YYYY-MM-DD",
                   help="evaluate rules as of this date (default today)")
    m = p.add_argument_group("permission (see 'Safety' in the README)")
    m.add_argument("--authorized-by", metavar="WHO",
                   help="the site owner authorised this scan (name and email); without it renewscan runs in "
                        "cautious public mode and stops if the site's terms restrict automated access")
    s = p.add_argument_group("scan options")
    s.add_argument("--browser", action="store_true", help="render pages in headless Chromium (needs Playwright)")
    s.add_argument("--max-pages", type=int, default=None, help="cap pages read (public mode max 8, authorized 15)")
    s.add_argument("--timeout", type=float, default=15)
    s.add_argument("--delay", type=float, default=None, help="seconds between requests (public mode minimum 2)")
    s.add_argument("--audit-log", metavar="FILE", help="audit log path (default ~/.renewscan/audit.jsonl)")
    s.add_argument("--no-audit", action="store_true", help="do not write the audit log")


def _policy(a: argparse.Namespace) -> safety.Policy:
    return safety.authorized_policy(a.authorized_by) if a.authorized_by else safety.public_policy()


def _run(target: str, a: argparse.Namespace):
    policy = _policy(a)
    delay = max(a.delay if a.delay is not None else policy.delay, 2.0 if policy.mode == "public" else 0.0)
    return scan(target, jurisdictions=a.jurisdictions, audience=a.audience, as_of=a.as_of, max_pages=a.max_pages,
                browser=a.browser, fetcher=Fetcher(timeout=a.timeout, delay=delay), policy=policy,
                audit=safety.AuditLog(a.audit_log, enabled=not a.no_audit))


def cmd_scan(a: argparse.Namespace) -> int:
    r = _run(a.target, a)
    if a.json:
        print(json.dumps(r.to_dict(), indent=2, ensure_ascii=False))
    elif a.markdown:
        print(markdown(r), end="")
    else:
        print(terminal(r), end="")
    if a.html:
        Path(a.html).write_text(html_report(r, a.by or "", a.contact or ""), "utf-8")
        print(f"wrote {a.html}", file=sys.stderr)
    return 0 if r.findings or r.stopped else 2


def cmd_batch(a: argparse.Namespace) -> int:
    p = Path(a.file)
    raw = p.read_text("utf-8-sig")
    if p.suffix.lower() == ".csv":
        rows = list(csv.DictReader(raw.splitlines()))
        col = next((k for k in (rows[0] if rows else {}) if k.lower().strip() in ("domain", "website", "url", "site")), None)
        if col is None:
            raise ValueError(f"{p}: needs a 'domain' (or website/url) column")
        targets = [(r[col].strip(), r) for r in rows if (r.get(col) or "").strip()]
    else:
        targets = [(ln.strip(), {}) for ln in raw.splitlines() if ln.strip() and not ln.startswith("#")]
    out = Path(a.output)
    out.mkdir(parents=True, exist_ok=True)
    summary = []
    for i, (t, row) in enumerate(targets, 1):
        print(f"[{i}/{len(targets)}] {t} ...", file=sys.stderr, flush=True)
        r = _run(t, a)
        status = ("skipped: opt-out list" if r.stopped and "opt-out" in r.stopped else
                  "stopped: " + r.stopped if r.stopped and not r.findings else
                  "error" if not r.findings else "scanned")
        slug = re.sub(r"[^a-z0-9.-]+", "_", t.lower().split("//")[-1].strip("/"))[:80] or "site"
        (out / f"{slug}.json").write_text(json.dumps(r.to_dict(), indent=2, ensure_ascii=False), "utf-8")
        (out / f"{slug}.html").write_text(html_report(r, a.by or "", a.contact or ""), "utf-8")
        c = r.counts()
        top = r.gaps()[0].title if r.gaps() else ""
        summary.append({"company": row.get("company", ""), "target": t, "status": status, "high": c["high"], "medium": c["medium"],
                        "low": c["low"], "offers_found": len(r.offers), "top_possible_gap": top,
                        "error": "; ".join(r.errors)})
    with open(out / "summary.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(summary[0]) if summary else ["target"])
        w.writeheader()
        w.writerows(summary)
    print(f"wrote {len(summary)} report(s) and summary.csv to {out}/", file=sys.stderr)
    return 0


def cmd_optout(a: argparse.Namespace) -> int:
    if a.action == "add":
        print(f"added {safety.add_optout(a.domain)} to {safety.optout_file()}; it will never be scanned")
    elif a.action == "remove":
        print("removed" if safety.remove_optout(a.domain) else "not on the list")
    else:
        for d in sorted(safety.optouts()):
            print(d)
    return 0


def cmd_monitor(a: argparse.Namespace) -> int:
    changes = monitor.run(a.config, a.state_dir, fetcher=Fetcher(timeout=a.timeout, delay=a.delay or 0.5),
                          audit=safety.AuditLog(a.audit_log, enabled=not a.no_audit))
    print(monitor.summary(changes), end="")
    return 1 if any(c.new_high for c in changes) else 0


def cmd_rules(a: argparse.Namespace) -> int:
    today = a.as_of or dt.date.today()
    for pid in rules.available():
        p = rules.load(pid)
        review = "lawyer-reviewed" if p.reviewed_by_lawyer else "draft, not lawyer-reviewed"
        print(f"{pid}  {p.name}  v{p.version}  [{p.audience}; primary source: {p.verified}; {review}]")
        for r in p.rules:
            st = r.state(today)
            when = f" (starts {r.effective})" if st == "upcoming" else " (pending)" if st == "pending" else ""
            print(f"    {r.id:32} {r.citation}{when}")
    print("\n" + NOTICE)
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="renewscan", epilog=EPILOG, formatter_class=argparse.RawDescriptionHelpFormatter,
                                 description="Compare a subscription website's public pages with the text of US "
                                             "automatic-renewal rules you select, and list possible gaps with evidence.")
    ap.add_argument("--version", action="version", version=f"renewscan {__version__}")
    sub = ap.add_subparsers(dest="command", metavar="command")
    p = sub.add_parser("scan", help="scan one website")
    p.add_argument("target")
    _common(p)
    p.add_argument("--json", action="store_true")
    p.add_argument("--markdown", action="store_true")
    p.add_argument("--html", metavar="FILE")
    p.add_argument("--by", help="your name, shown on the HTML report")
    p.add_argument("--contact", help="your email, shown on the HTML report")
    p.set_defaults(func=cmd_scan)
    p = sub.add_parser("batch", help="scan many sites from .txt or .csv (domain column)")
    p.add_argument("file")
    _common(p)
    p.add_argument("-o", "--output", default="renewscan-reports")
    p.add_argument("--by")
    p.add_argument("--contact")
    p.set_defaults(func=cmd_batch)
    p = sub.add_parser("monitor", help="re-scan sites whose owners authorised monitoring; report changes")
    p.add_argument("config", help="YAML file: sites with url, jurisdictions, authorized_by, authorization_date")
    p.add_argument("--state-dir", default=".renewscan-monitor")
    p.add_argument("--timeout", type=float, default=15)
    p.add_argument("--delay", type=float, default=None)
    p.add_argument("--audit-log")
    p.add_argument("--no-audit", action="store_true")
    p.set_defaults(func=cmd_monitor)
    p = sub.add_parser("optout", help="manage domains that must never be scanned")
    p.add_argument("action", choices=["add", "remove", "list"])
    p.add_argument("domain", nargs="?", default="")
    p.set_defaults(func=cmd_optout)
    p = sub.add_parser("rules", help="list rule packs and their status")
    p.add_argument("--as-of", type=dt.date.fromisoformat, default=None)
    p.set_defaults(func=cmd_rules)
    return ap


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = build_parser()
    a = ap.parse_args(argv)
    if not getattr(a, "func", None):
        ap.print_help()
        return 0
    try:
        return a.func(a)
    except (ValueError, FileNotFoundError, RuntimeError) as e:
        print(f"renewscan: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
