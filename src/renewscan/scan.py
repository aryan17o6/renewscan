"""Scan one website: discover pages, find offers, run checks, attach the rules the customer selected."""

from __future__ import annotations

import datetime as dt
import re
from urllib.parse import urlsplit

from . import checks, rules, safety
from .detect import offers as find_offers
from .dom import links, parse, title
from .fetch import Fetcher, absolute, normalize_target, same_site
from .model import Finding, RuleRef, ScanResult

KINDS = [
    ("terms", re.compile(r"terms|conditions|\btos\b|legal|eula|subscription[-_ ]?(?:terms|agreement)|billing[-_ ]?policy|"
                         r"refund|cancellation[-_ ]?policy|auto[-_ ]?renew", re.I)),
    ("help", re.compile(r"help|faq|support|how[-_ ]?to[-_ ]?cancel|cancel|manage[-_ ]?(?:subscription|membership)|"
                        r"contact|account|billing", re.I)),
    ("signup", re.compile(r"sign[-_ ]?up|register|checkout|cart|get[-_ ]?started|start[-_ ]?(?:free|trial|now|membership)|"
                          r"free[-_ ]?trial|\btrial\b|\bjoin\b|subscribe|onboard|enrol", re.I)),
    ("pricing", re.compile(r"pricing|prices|plans?\b|membership|subscription|premium|\bpro\b|offer|compare", re.I)),
]


def classify(url: str, text: str = "") -> str:
    path = urlsplit(url).path or "/"
    if path in ("", "/"):
        return "home"
    for kind, rx in KINDS:
        if rx.search(path) or (text and rx.search(text)):
            return kind
    return "other"


def scan(target: str, *, jurisdictions: str | list[str] | None = None, audience: str = "b2c",
         as_of: dt.date | None = None, max_pages: int | None = None, browser: bool = False,
         fetcher: Fetcher | None = None, policy: safety.Policy | None = None,
         audit: safety.AuditLog | None = None) -> ScanResult:
    """Scan one site. ``policy`` defaults to the cautious public mode (see :mod:`renewscan.safety`)."""
    as_of = as_of or dt.date.today()
    policy = policy or safety.public_policy()
    audit = audit or safety.AuditLog()
    packs = rules.select(jurisdictions)
    url = normalize_target(target)
    result = ScanResult(target=target, url=url, scanned_at=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                        as_of=as_of.isoformat(), audience=audience,
                        selected_by_user=jurisdictions not in (None, "all", ["all"]),
                        mode="browser" if browser else "static", scan_mode=policy.mode,
                        authorized_by=policy.authorized_by)

    usable = []
    for p in packs:
        if audience == "b2b" and p.audience == "b2c":
            result.skipped.append(f"{p.name}: covers consumer (B2C) offers only; skipped because you chose --audience b2b")
            continue
        usable.append(p)
    result.jurisdictions = [{"pack": p.id, "name": p.name, "version": p.version, "verified_from_primary_source": p.verified,
                             "reviewed_by_lawyer": p.reviewed_by_lawyer,
                             "upcoming": sorted({r.effective.isoformat() for r in p.rules if r.state(as_of) == "upcoming"})}
                            for p in usable]

    if safety.is_opted_out(target):
        result.stopped = "this domain is on your opt-out list; nothing was fetched"
        audit.write(event="skipped", target=target, reason=result.stopped, mode=policy.mode)
        return result

    base_fetcher = fetcher or Fetcher(delay=policy.delay)
    if browser:
        from .browser import BrowserFetcher

        base_fetcher = BrowserFetcher(base_fetcher)
    guarded = safety.AuditedFetcher(base_fetcher, audit, policy, target)
    limit = min(max_pages or policy.max_pages, policy.max_pages)
    audit.write(event="scan_start", target=target, mode=policy.mode, authorized_by=policy.authorized_by,
                max_pages=limit, jurisdictions=[p.id for p in usable])
    try:
        return _scan_site(result, url, guarded, usable, as_of, limit, policy)
    finally:
        audit.write(event="scan_end", target=target, requests=guarded.requests, stopped=result.stopped)
        guarded.close()


def _scan_site(result: ScanResult, url: str, fetcher, usable, as_of: dt.date, max_pages: int,
               policy: safety.Policy) -> ScanResult:
    home = fetcher.get(url)
    if not home.ok:
        result.stopped = fetcher.stopped
        result.errors.append(f"Could not load {url}: {fetcher.stopped or home.error or 'HTTP ' + str(home.status)}")
        return result
    base = home.final_url or url
    site = checks.Site(url=base)
    home_dom = parse(home.html)
    site.pages[base] = home_dom
    site.kinds[base] = "home"
    queue = _candidates(home_dom, base)
    visited = {base.rstrip("/")}

    # Preflight: read the site's own terms before anything else and respect a ban on automated access.
    terms_links = [(u, t) for u, t in queue if classify(u, t) == "terms"]
    pre = {"robots_txt": "obeyed", "terms_checked": None, "terms_restrict_automation": False, "evidence": []}
    if terms_links:
        tu, tt = terms_links[0]
        visited.add(tu.rstrip("/"))
        tp = fetcher.get(tu)
        if tp.ok:
            tdom = parse(tp.html)
            site.pages[tu] = tdom
            site.kinds[tu] = "terms"
            pre["terms_checked"] = tu
            pre["evidence"] = [safety.redact(x) for x in safety.terms_restrictions(tdom.text())]
            pre["terms_restrict_automation"] = bool(pre["evidence"])
    result.preflight = pre
    if pre["terms_restrict_automation"] and policy.stop_if_terms_restrict:
        result.stopped = ("the site's terms appear to restrict automated access, so renewscan stopped after reading "
                          "the home page and the terms. Ask the owner for authorization and re-run with --authorized-by.")
        result.pages = dict(site.kinds)
        return result

    while queue and len(site.pages) < max_pages and not fetcher.stopped:
        u, text = queue.pop(0)
        if u.rstrip("/") in visited:
            continue
        visited.add(u.rstrip("/"))
        pg = fetcher.get(u)
        if not pg.ok or "html" not in pg.headers.get("content-type", "text/html"):
            continue
        dom = parse(pg.html)
        site.pages[u] = dom
        site.kinds[u] = classify(u, text + " " + title(dom))
        if site.kinds[u] in ("pricing", "signup"):  # follow sign-up links one level deeper
            for cu, ct in _candidates(dom, base):
                if cu.rstrip("/") not in visited and classify(cu, ct) == "signup":
                    queue.insert(0, (cu, ct))
    if fetcher.stopped:
        result.stopped = fetcher.stopped

    for u, dom in site.pages.items():
        site.offers += find_offers(dom, u)
    result.pages = dict(site.kinds)
    result.offers = site.offers

    found: list[Finding] = []
    found += checks.check_disclosure(site)
    found += checks.check_consent(site)
    found += checks.check_cancellation(site)
    found += checks.check_terms(site)
    found.append(checks.guided_note())
    found += checks.check_signals(site)
    for f in found:  # reports never carry personal data
        f.evidence = [safety.redact(e) for e in f.evidence]
    for o in result.offers:
        o.context = safety.redact(o.context)
    result.findings = _attach_rules(found, usable, as_of)
    return result


def _candidates(dom, base: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    order = {"pricing": 0, "signup": 1, "terms": 2, "help": 3}
    for href, text in links(dom):
        if not href or href.startswith(("mailto:", "tel:", "javascript:", "#")):
            continue
        u = absolute(base, href).split("#")[0]
        if not same_site(base, u) or u.rstrip("/") == base.rstrip("/"):
            continue
        kind = classify(u, text)
        if kind in order and all(u.rstrip("/") != x.rstrip("/") for x, _ in out):
            out.append((u, text))
    out.sort(key=lambda x: order[classify(*x)])
    return out


_ALWAYS_KEEP = ("signal.", "disclosure.none_found", "terms.missing")


def _attach_rules(found: list[Finding], packs, as_of: dt.date) -> list[Finding]:
    """Attach the selected rules that each check relates to. A possible gap that no selected rule relates to
    is dropped, so the report only compares the site with the rules the customer chose."""
    out = []
    for f in found:
        for p in packs:
            for r in p.rules:
                st = r.state(as_of)
                if f.check in r.checks and st != "pending":
                    f.rules.append(RuleRef(r.id, r.title, r.citation, r.quote, r.source_url, p.name, st,
                                           r.days_until(as_of)))
        if f.rules or f.check.startswith(_ALWAYS_KEEP):
            out.append(f)
    return out
