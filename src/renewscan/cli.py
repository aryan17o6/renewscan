"""Command line: ``renewscan scan example.com -j ca,nyc``."""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import re
import sys
from pathlib import Path

from . import __version__, rules
from .fetch import Fetcher
from .model import NOTICE
from .report import html_report, markdown, terminal
from .scan import scan

EPILOG = """examples:
  renewscan scan example.com -j ca,ny,nyc
  renewscan scan example.com -j ca --html report.html --by "Your Name"
  renewscan scan example.com -j la --as-of 2027-01-01        # see rules that start later
  renewscan batch sites.csv -j ca,nyc -o reports/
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
    s = p.add_argument_group("scan options")
    s.add_argument("--browser", action="store_true", help="render pages in headless Chromium (needs Playwright)")
    s.add_argument("--max-pages", type=int, default=15)
    s.add_argument("--timeout", type=float, default=15)
    s.add_argument("--delay", type=float, default=0.5)


def _run(target: str, a: argparse.Namespace):
    return scan(target, jurisdictions=a.jurisdictions, audience=a.audience, as_of=a.as_of, max_pages=a.max_pages,
                browser=a.browser, fetcher=Fetcher(timeout=a.timeout, delay=a.delay))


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
    return 0 if r.pages else 2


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
        slug = re.sub(r"[^a-z0-9.-]+", "_", t.lower().split("//")[-1].strip("/"))[:80] or "site"
        (out / f"{slug}.json").write_text(json.dumps(r.to_dict(), indent=2, ensure_ascii=False), "utf-8")
        (out / f"{slug}.html").write_text(html_report(r, a.by or "", a.contact or ""), "utf-8")
        c = r.counts()
        top = r.gaps()[0].title if r.gaps() else ""
        summary.append({"company": row.get("company", ""), "target": t, "high": c["high"], "medium": c["medium"],
                        "low": c["low"], "offers_found": len(r.offers), "top_possible_gap": top,
                        "error": "; ".join(r.errors)})
    with open(out / "summary.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(summary[0]) if summary else ["target"])
        w.writeheader()
        w.writerows(summary)
    print(f"wrote {len(summary)} report(s) and summary.csv to {out}/", file=sys.stderr)
    return 0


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
