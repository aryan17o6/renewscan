# renewscan 🔁

**Compare a subscription website's public sign-up and cancellation pages with the text of US automatic-renewal rules you choose, and get a list of possible gaps, each with the rule text, what we saw, and a suggested change.**

[![CI](https://github.com/aryan17o6/renewscan/actions/workflows/ci.yml/badge.svg)](https://github.com/aryan17o6/renewscan/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)

> **Not legal advice.** renewscan is an automated technical check of public web pages. It does not decide
> which laws apply to a business, does not say whether a business complies, and does not create a
> lawyer-client relationship. Its rule packs are **drafts** written from primary sources and **not reviewed
> by a lawyer**. Treat every finding as a possible gap to review with your own counsel.

US subscription rules keep multiplying: California's amended Automatic Renewal Law (July 2025), New York
State's GBL § 527-a, New York City's Click-to-Cancel Rule (in force since 1 October 2026), Louisiana's
Click-to-Cancel Act (from 1 January 2027), plus federal ROSCA while the FTC works on a new rule. They mostly ask
for the same things: say clearly that it renews, show the recurring price, get real consent, and make
cancelling as easy as signing up. renewscan checks what can be seen of those things from the outside.

```console
$ pip install git+https://github.com/aryan17o6/renewscan
$ renewscan scan glowbox.example -j ca,ny,nyc

Checked against: California Automatic Renewal Law, New York State automatic renewal law,
                 New York City Click-to-Cancel Rule (selected by you)
Possible gaps: 4 high · 1 medium · 2 low   (offers found: 1, pages read: 3)

✖ HIGH   Possible gap: No statement that the subscription renews automatically, near the button
         Near 1 of 1 subscribe/trial button(s), the page does not say that the subscription renews
         automatically or continues until cancelled. Similar wording appears in the terms or help pages,
         but not next to the button.
         Rule: Cal. Bus. & Prof. Code § 17602(a)(1); § 17601(a)(2) (California Automatic Renewal Law)
         Rule: N.Y. Gen. Bus. Law § 527-a(1)(a) (New York State automatic renewal law)
         Rule: 6 RCNY § 5-110.1(b) (New York City Click-to-Cancel Rule)
         Suggested change: Add one line directly under the button, for example:
                           “Renews automatically at $X/month until you cancel.”
✖ HIGH   Possible gap: Price after the free trial not shown near the trial button
✖ HIGH   Possible gap: Cancellation seems to need a call, email, letter or visit
…
```

<p align="center"><img src="docs/sample-report.png" width="620" alt="Sample HTML report"></p>

## You choose what to check against

renewscan never decides which laws apply to a business. You pick the rule packs; the report says
"selected by you", or "all available packs; none selected" if you didn't pick.

| `-j` | Rule pack | Status (11 Dec 2026) | Primary source read |
|---|---|---|---|
| `ca` | California Automatic Renewal Law, Bus. & Prof. Code §§ 17601–17602 | in force (amended 1 Jul 2025) | partly |
| `ny` | New York State, Gen. Bus. Law § 527-a | in force | yes |
| `nyc` | New York City Click-to-Cancel Rule, 6 RCNY §§ 5-110 to 5-110.3 | in force since 1 Oct 2026 | yes |
| `la` | Louisiana Click-to-Cancel Act, R.S. 51:3321 et seq. (Act 830 of 2026) | **upcoming: 1 Jan 2027** | partly |
| `us` | Federal: ROSCA, 15 U.S.C. § 8403; FTC negative-option rulemaking marked *pending* | in force / pending | partly |

Rules are evaluated **as of a date** (`--as-of`, default today). Rules that start later still show, labelled
"upcoming: starts in N days". Most state laws cover **consumer** offers only: with `--audience b2b`,
consumer-only packs are skipped and the report says so.

Every rule in [`src/renewscan/rules/`](src/renewscan/rules) has an id, a plain-English requirement, a short
quote, the citation, a link to the official source, an effective date, and the checks it relates to. Packs
are versioned and the version is printed in every report. `renewscan rules` lists them.

## What it checks

| Check | What renewscan looks for | Visible without login? |
|---|---|---|
| **Offer disclosure** | Next to each subscribe or trial button: that it renews until cancelled, the recurring price *and* how often, trial length and the price after the trial, how to cancel. Says when the wording exists only in the terms. | Usually |
| **Consent** | A separate consent to the renewal terms on the sign-up page; consent boxes ticked in advance. | Partly |
| **Cancellation** | Help, FAQ and terms describing online cancellation; "call / write / email / visit us to cancel" wording; a visible cancel or manage-subscription link. | Partly |
| **Terms** | Reminders before yearly renewals; advance notice of price or term changes. | Yes |
| **Guided Check** | A checklist you run while logged in: steps to cancel, save offers with a "click to cancel" option, confirmation, reminders. | You supply it |
| **Signals** | Countdown timers, "only N left", confirmshaming decline links. Informational only. | Yes |

Every finding states its **coverage** (*checked*, *partly visible*, *not reachable without an account*) and a
confidence level, because much of a subscription flow sits behind a login that renewscan does not use.

## Use it

```console
renewscan scan example.com -j ca,nyc                     # terminal
renewscan scan example.com -j ca --html report.html --by "Your Name" --contact you@example.com
renewscan scan example.com -j ny --json > report.json
renewscan scan example.com -j la --as-of 2027-01-01      # rules that start later
renewscan scan example.com --browser                     # render JavaScript sites (pip install "renewscan[browser]")
renewscan batch sites.csv -j ca,ny,nyc -o reports/       # one report per site + summary.csv
renewscan rules                                          # list rule packs and dates
renewscan optout add example.com                         # never scan this domain again
renewscan monitor monitor.yaml                           # re-scan sites whose owners authorised it
```

```python
from renewscan import scan
r = scan("example.com", jurisdictions="ca,nyc")
for f in r.gaps():
    print(f.severity.value, f.title, [x.citation for x in f.rules])
```

## Safety: permission first

renewscan is built to cause as little friction as possible for the sites it reads.

| | **Public mode** (default) | **Authorized mode** (`--authorized-by "Name <email>"`) |
|---|---|---|
| Use for | a quick look at a site you have no agreement with | your own site, or a site whose owner asked for the check |
| Pages read | at most 8 | at most 15 |
| Wait between requests | at least 2 seconds | 0.5 seconds |
| `robots.txt` | obeyed | obeyed |
| Site's terms forbid bots, scraping or automated access | **stops** after the home page and the terms, and says why | noted in the report; the owner has agreed |
| Site refuses (401/403) or asks to slow down (429/503) | stops at once, never retries | stops at once, never retries |
| Report header | "public mode (no authorization)" | "authorized by …" |

Always on, in both modes:

* **Preflight.** Before reading anything else, renewscan reads the site's terms and looks for wording that forbids robots, crawlers, scrapers or automated access. The result is printed at the top of every report.
* **Opt-out list.** `renewscan optout add example.com` writes the domain to `~/.renewscan/optout.txt`. Opted-out domains and their subdomains are never fetched, in `scan`, `batch` or `monitor`. If a site owner asks you to stop, add them and keep the list.
* **Audit log.** Every request (URL, time, HTTP status, mode, who authorised it) goes to `~/.renewscan/audit.jsonl`, so you can show exactly what was read and why. Change the path with `--audit-log` or turn it off with `--no-audit`.
* **No personal data in reports.** Email addresses and phone numbers in quoted page text are replaced with `[email]` and `[phone]`. Pages are not stored; only short quotes used as evidence.

### Monitoring needs authorization

Re-visiting a site on a schedule is only done for sites whose owner agreed. Each entry needs `authorized_by` and `authorization_date`; entries without them are refused, not scanned.

```yaml
# monitor.yaml
sites:
  - url: example.com
    jurisdictions: ca,nyc
    audience: b2c
    authorized_by: "Jane Doe, Example Inc <jane@example.com>"
    authorization_date: 2026-12-11
    authorization_note: "Order #12, monthly check"
```

```console
renewscan monitor monitor.yaml --state-dir .renewscan-monitor
```

The first run saves a baseline. Later runs list **new** and **resolved** possible gaps for each site and save a dated JSON copy. The command exits with code 1 when a new high possible gap appears, so a cron job or scheduled CI workflow can alert you. Keep each owner's authorization (email or signed order) on file.

## What it will not do

* Log in, create accounts, buy anything, enter payment details or solve CAPTCHAs. It stops before payment.
* Decide which laws apply to a business, or say that a business complies or does not comply.
* Replace a lawyer. It points to rule text so a person can review it.

It identifies itself in every request (`renewscan/<version> (+https://github.com/aryan17o6/renewscan)`) and follows the rules in *Safety* above.

## Limits

* Wording checks use patterns, so unusual phrasing can be missed or flagged. Confidence is shown per finding.
* "Near the button" means the smallest page section around it; it does not yet measure pixel distance,
  font size or contrast.
* Rule packs are drafts. Louisiana and parts of California were read through mirrors or bill text and must
  be re-checked against the codified text. Contributions that correct a citation are very welcome.
* Not yet: screenshots and evidence bundles, monitoring with change alerts, more states (Colorado,
  Connecticut, Illinois, Virginia and others).

## Contributing

```console
git clone https://github.com/aryan17o6/renewscan && cd renewscan
pip install -e ".[dev,browser]" && playwright install chromium
pytest
```

Tests run against six small local sites in [`tests/fixtures`](tests/fixtures): a well-built consumer app, a
gym that needs a letter to cancel, a free-trial trap, a pre-ticked consent box, a B2B SaaS page, and a
JavaScript-rendered app. No internet needed.

## License

MIT © 2026 [Aryan Ojha](https://github.com/aryan17o6). Provided "as is", without warranty of any kind.
