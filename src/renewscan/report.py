"""Terminal, Markdown and HTML reports. No grades, no scores, no compliance verdicts."""

from __future__ import annotations

import html
import os
import sys

from .checks import GUIDED_CHECKLIST
from .model import NOTICE, Finding, ScanResult

_ICON = {"high": "✖", "medium": "▲", "low": "•", "info": "i", "ok": "✓"}
_ANSI = {"high": "31", "medium": "33", "low": "36", "info": "34", "ok": "32"}


def _c(t: str, sev: str) -> str:
    if not sys.stdout.isatty() or os.environ.get("NO_COLOR"):
        return t
    return f"\033[{_ANSI[sev]}m{t}\033[0m"


def _checked_against(r: ScanResult) -> str:
    names = ", ".join(j["name"] for j in r.jurisdictions) or "nothing (all packs skipped)"
    how = "selected by you" if r.selected_by_user else "all available packs; none selected"
    return f"{names} ({how})"


def _when(f: Finding) -> str:
    up = [x for x in f.rules if x.state == "upcoming"]
    if f.upcoming_only and up:
        d = min(x.days_until or 0 for x in up)
        return f"  [upcoming: starts in {d} day{'s' if d != 1 else ''}]"
    return ""


def _mode(r: ScanResult) -> str:
    return f"authorized by {r.authorized_by}" if r.scan_mode == "authorized" else "public mode (no authorization)"


def _preflight(r: ScanResult) -> str:
    p = r.preflight or {}
    if not p:
        return "robots.txt obeyed"
    if p.get("terms_restrict_automation"):
        t = "terms restrict automated access"
    elif p.get("terms_checked"):
        t = "terms checked, no restriction on automated access found"
    else:
        t = "no terms page found to check"
    return f"robots.txt obeyed; {t}"


def terminal(r: ScanResult) -> str:
    head = [f"renewscan · {r.url} · {r.mode} scan · {_mode(r)} · as of {r.as_of}",
            f"Preflight: {_preflight(r)}"]
    if r.stopped and not r.findings:
        ev = (r.preflight or {}).get("evidence") or []
        return "\n".join(head + ["", f"Stopped: {r.stopped}"] + [f"  ↳ “{e}”" for e in ev[:2]]) + "\n"
    if r.errors and not r.pages:
        return "\n".join(head + ["", f"  {r.errors[0]}"]) + "\n"
    c = r.counts()
    lines = head + [f"Checked against: {_checked_against(r)}",
             f"Possible gaps: {c['high']} high · {c['medium']} medium · {c['low']} low   "
             f"(offers found: {len(r.offers)}, pages read: {len(r.pages)})", ""]
    for f in r.gaps():
        sev = f.severity.value
        lines.append(_c(f"{_ICON[sev]} {sev.upper():6}", sev) + f" Possible gap: {f.title}{_when(f)}")
        if f.detail:
            lines.append(f"         {f.detail}")
        for rr in f.rules[:4]:
            lines.append(f"         Rule: {rr.citation} ({rr.pack}){'' if rr.state == 'in_force' else ' [upcoming]'}")
        if f.suggestion:
            lines.append(f"         Suggested change: {f.suggestion}")
        for e in f.evidence[:2]:
            lines.append(f"         ↳ {e}")
        lines.append(f"         Coverage: {f.coverage.value} · confidence: {f.confidence}")
    if r.notes():
        lines.append("")
        for f in r.notes():
            lines.append(_c("i NOTE  ", "info") + f" {f.title}. {f.detail}")
    if r.oks():
        lines += ["", _c("Found as expected: ", "ok") + "; ".join(f.title for f in r.oks())]
    for s in r.skipped:
        lines.append(f"Skipped: {s}")
    if r.stopped:
        lines.append(f"Stopped early: {r.stopped}")
    lines += ["", "Not legal advice. " + NOTICE.split(". ", 1)[1]]
    return "\n".join(lines) + "\n"


def markdown(r: ScanResult) -> str:
    c = r.counts()
    out = [f"# Auto-renewal disclosure check: {r.url}", "",
           f"*Scanned {r.scanned_at} ({r.mode}, {_mode(r)}), rules as of {r.as_of}. Preflight: {_preflight(r)}.*  ",
           f"**Checked against:** {_checked_against(r)}  ",
           f"**Possible gaps:** {c['high']} high · {c['medium']} medium · {c['low']} low", "",
           f"> {NOTICE}", ""]
    for f in r.gaps():
        out.append(f"## {f.severity.value.upper()}: possible gap: {f.title}{_when(f)}")
        out.append(f.detail)
        out.append("")
        for rr in f.rules:
            q = f" — “{rr.quote}”" if rr.quote else ""
            out.append(f"- [{rr.citation}]({rr.source_url}) ({rr.pack}){q}")
        if f.suggestion:
            out.append(f"\n**Suggested change:** {f.suggestion}")
        if f.evidence:
            out.append("\nWhat we saw:\n" + "\n".join(f"> {e}" for e in f.evidence[:3]))
        out.append(f"\n*Coverage: {f.coverage.value}; confidence: {f.confidence}.*\n")
    if r.notes():
        out += ["## Notes", ""] + [f"- **{f.title}.** {f.detail}" for f in r.notes()] + [""]
    if r.oks():
        out += ["## Found as expected", ""] + [f"- {f.title}" for f in r.oks()] + [""]
    out += ["## Guided Check (run this yourself while logged in)", ""] + [f"- [ ] {q}" for q in GUIDED_CHECKLIST]
    out += ["", "## Rule packs", "", "| Pack | Version | Primary source read | Lawyer review |", "|---|---|---|---|"]
    out += [f"| {j['name']} | {j['version']} | {j['verified_from_primary_source']} | "
            f"{'yes' if j['reviewed_by_lawyer'] else 'no (draft)'} |" for j in r.jurisdictions]
    return "\n".join(out) + "\n"


def html_report(r: ScanResult, by: str = "", contact: str = "") -> str:
    e = html.escape
    c = r.counts()

    def card(f: Finding) -> str:
        rules = "".join(
            f'<li><a href="{e(x.source_url)}">{e(x.citation)}</a> · {e(x.pack)}'
            + (f' · <span class="up">upcoming, starts in {x.days_until} days</span>' if x.state == "upcoming" else "")
            + (f'<br><q>{e(x.quote)}</q>' if x.quote else "") + "</li>" for x in f.rules)
        ev = "".join(f"<li>{e(x)}</li>" for x in f.evidence[:3])
        return (f'<section class="card {f.severity.value}"><div class="h"><span class="sev">{f.severity.value}</span>'
                f'<h3>Possible gap: {e(f.title)}</h3></div>'
                + (f"<p>{e(f.detail)}</p>" if f.detail else "")
                + (f'<p class="fix"><b>Suggested change:</b> {e(f.suggestion)}</p>' if f.suggestion else "")
                + (f'<div class="sub">What we saw</div><ul class="ev">{ev}</ul>' if ev else "")
                + (f'<div class="sub">Related rule text</div><ul class="rules">{rules}</ul>' if rules else "")
                + f'<p class="meta">Coverage: {e(f.coverage.value)} · confidence: {e(f.confidence)}</p></section>')

    gaps = "".join(card(f) for f in r.gaps()) or "<p>No possible gaps found by the automated checks.</p>"
    notes = "".join(f"<li><b>{e(f.title)}.</b> {e(f.detail)}</li>" for f in r.notes())
    oks = "".join(f"<li>{e(f.title)}</li>" for f in r.oks())
    guided = "".join(f"<li>☐ {e(q)}</li>" for q in GUIDED_CHECKLIST)
    packs = "".join(f"<tr><td>{e(j['name'])}</td><td>{e(j['version'])}</td><td>{e(j['verified_from_primary_source'])}</td>"
                    f"<td>{'yes' if j['reviewed_by_lawyer'] else 'no (draft)'}</td></tr>" for j in r.jurisdictions)
    who = f"Prepared by {e(by)}" + (f" · {e(contact)}" if contact else "") if by else \
        'Generated with <a href="https://github.com/aryan17o6/renewscan">renewscan</a>'
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Auto-renewal disclosure check: {e(r.url)}</title><style>
body{{font-family:Inter,"Segoe UI",Roboto,Arial,sans-serif;color:#111827;margin:0;background:#f6f7f9}}
main{{max-width:860px;margin:0 auto;padding:36px 28px;background:#fff}}
h1{{font-size:24px;margin:0 0 4px}} .site{{color:#4b5563;font-size:14px;word-break:break-all}}
.notice{{background:#fff7ed;border:1px solid #fed7aa;border-radius:8px;padding:10px 14px;font-size:13px;margin:16px 0}}
.pills span{{display:inline-block;border-radius:999px;padding:3px 11px;font-size:13px;font-weight:600;margin-right:6px}}
.ph{{background:#fee2e2;color:#991b1b}} .pm{{background:#ffedd5;color:#9a3412}} .pl{{background:#e0f2fe;color:#075985}}
h2{{font-size:17px;margin:26px 0 10px;border-bottom:2px solid #111827;padding-bottom:4px}}
.card{{border:1px solid #e5e7eb;border-left:5px solid #9ca3af;border-radius:8px;padding:12px 15px;margin-bottom:12px;break-inside:avoid}}
.card.high{{border-left-color:#dc2626}} .card.medium{{border-left-color:#ea580c}} .card.low{{border-left-color:#0284c7}}
.h{{display:flex;gap:10px;align-items:baseline}} .h h3{{margin:0;font-size:15.5px}} .sev{{text-transform:uppercase;font-size:11px;font-weight:700;color:#6b7280}}
.card p{{margin:7px 0 0;font-size:14px;line-height:1.5}} .sub{{font-size:11px;text-transform:uppercase;letter-spacing:.5px;color:#6b7280;margin-top:9px}}
ul.ev,ul.rules{{margin:4px 0 0;padding-left:18px;font-size:13px;color:#374151}} q{{color:#4b5563;font-style:italic}}
.up{{color:#b45309;font-weight:600}} .meta{{color:#6b7280;font-size:12px!important}}
table{{border-collapse:collapse;font-size:13px}} td,th{{border-bottom:1px solid #e5e7eb;padding:4px 16px 4px 0;text-align:left}}
ul.plain{{font-size:14px;line-height:1.6;padding-left:18px}} footer{{margin-top:28px;border-top:1px solid #e5e7eb;padding-top:10px;font-size:12px;color:#6b7280}}
@media print{{body{{background:#fff}} main{{padding:0}}}}
</style></head><body><main>
<h1>Auto-renewal disclosure check</h1>
<div class="site">{e(r.url)} · scanned {e(r.scanned_at.replace('T', ' '))} · rules as of {e(r.as_of)} · {e(r.mode)} scan · {e(_mode(r))}<br>Preflight: {e(_preflight(r))}{(' · stopped early: ' + e(r.stopped)) if r.stopped else ''}</div>
<div class="notice"><b>Not legal advice.</b> {e(NOTICE)}</div>
<p><b>Checked against:</b> {e(_checked_against(r))}</p>
<div class="pills"><span class="ph">{c['high']} high</span><span class="pm">{c['medium']} medium</span><span class="pl">{c['low']} low</span></div>
<h2>Possible gaps to review</h2>{gaps}
{f'<h2>Notes</h2><ul class="plain">{notes}</ul>' if notes else ''}
{f'<h2>Found as expected</h2><ul class="plain">{oks}</ul>' if oks else ''}
<h2>Guided Check: please run this yourself while logged in</h2><ul class="plain" style="list-style:none;padding-left:0">{guided}</ul>
<h2>Rule packs used</h2><table><tr><th>Pack</th><th>Version</th><th>Primary source read</th><th>Lawyer review</th></tr>{packs}</table>
<footer>{who}.<br>Pages read: {e(', '.join(r.pages))}</footer></main></body></html>
"""
