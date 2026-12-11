"""Checks. Each returns findings keyed by a check id that rule packs refer to."""

from __future__ import annotations

from dataclasses import dataclass, field

from . import detect as d
from .dom import Node
from .model import Coverage, Finding, Offer, Severity

H, M, L, INFO, OK = Severity.HIGH, Severity.MEDIUM, Severity.LOW, Severity.INFO, Severity.OK


@dataclass
class Site:
    url: str
    pages: dict[str, Node] = field(default_factory=dict)   # url -> DOM
    kinds: dict[str, str] = field(default_factory=dict)    # url -> pricing|signup|terms|help|home|other
    offers: list[Offer] = field(default_factory=list)

    def text_of(self, *kinds: str) -> str:
        return " ".join(n.text() for u, n in self.pages.items() if not kinds or self.kinds.get(u) in kinds)

    def urls_of(self, *kinds: str) -> list[str]:
        return [u for u in self.pages if self.kinds.get(u) in kinds]


def _cut(text: str, n: int = 220) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 1].rsplit(" ", 1)[0] + "…"


# ---------------------------------------------------------------- A. offer disclosure

def check_disclosure(site: Site) -> list[Finding]:
    if not site.offers:
        return [Finding("disclosure.none_found", "No subscription offer found on the public pages scanned", INFO,
                        "renewscan looks for a subscribe or trial button with a price or trial nearby. None was found, "
                        "so the disclosure checks could not run. The offer may sit behind a login or load with "
                        "JavaScript (try --browser), or the site may not sell subscriptions.",
                        coverage=Coverage.NOT_REACHABLE)]
    terms_text = site.text_of("terms", "help")
    out: list[Finding] = []

    def gap(check: str, title: str, sev: Severity, missing: list[Offer], what: str, suggestion: str) -> None:
        elsewhere = bool(_FINDERS[check](terms_text)) if check in _FINDERS else False
        detail = (f"Near {len(missing)} of {len(site.offers)} subscribe/trial button(s), the page does not say {what}."
                  + (" Similar wording appears in the terms or help pages, but not next to the button."
                     if elsewhere else ""))
        ev = [f"“{o.cta}” on {o.url}: {_cut(o.context)}" for o in missing[:3]]
        out.append(Finding(check, title, sev, detail, suggestion, ev, Coverage.CHECKED, "medium"))

    def ok(check: str, title: str) -> None:
        out.append(Finding(check, title, OK))

    no_renew = [o for o in site.offers if not d.RENEWAL.search(o.context)]
    if no_renew:
        gap("disclosure.renewal_statement", "No statement that the subscription renews automatically, near the button",
            H, no_renew, "that the subscription renews automatically or continues until cancelled",
            "Add one line directly under the button, for example: “Renews automatically at $X/month until you cancel.”")
    else:
        ok("disclosure.renewal_statement", "Auto-renewal stated next to every subscribe button")

    no_price = [o for o in site.offers if not o.period]
    if no_price:
        gap("disclosure.recurring_price", "Recurring price and billing frequency not shown near the button", H, no_price,
            "the recurring price together with how often it is charged",
            "Show the amount and the period next to the button, for example “$12.99 per month, billed monthly”.")
    else:
        ok("disclosure.recurring_price", "Recurring price and billing period shown near every subscribe button")

    trials = [o for o in site.offers if o.trial]
    no_after = [o for o in trials if not d.POST_TRIAL_PRICE.search(o.context)]
    no_len = [o for o in trials if not d.TRIAL_LENGTH.search(o.context)]
    if no_after:
        gap("disclosure.trial_terms", "Price after the free trial not shown near the trial button", H, no_after,
            "what will be charged when the free trial ends",
            "State the trial length and the price that follows, for example “Free for 7 days, then $9.99/month.”")
    elif no_len:
        gap("disclosure.trial_terms", "Free-trial length not shown near the trial button", M, no_len,
            "how long the free trial lasts", "State the trial length next to the button, for example “7-day free trial”.")
    elif trials:
        ok("disclosure.trial_terms", "Trial length and post-trial price shown near trial buttons")

    no_cancel = [o for o in site.offers if not d.CANCEL_INFO.search(o.context)]
    if no_cancel:
        gap("disclosure.cancel_info", "Cancellation policy not mentioned near the button", M, no_cancel,
            "how or when the subscription can be cancelled",
            "Add a short cancellation line near the button, for example “Cancel anytime online in Account > Subscription.”")
    else:
        ok("disclosure.cancel_info", "Cancellation mentioned near every subscribe button")
    return out


_FINDERS = {
    "disclosure.renewal_statement": d.RENEWAL.search,
    "disclosure.recurring_price": d.RECURRING.search,
    "disclosure.trial_terms": lambda t: d.POST_TRIAL_PRICE.search(t) or d.RECURRING.search(t),
    "disclosure.cancel_info": d.CANCEL_INFO.search,
}


# ---------------------------------------------------------------- B. affirmative consent

def check_consent(site: Site) -> list[Finding]:
    out: list[Finding] = []
    signup = site.urls_of("signup")
    preticked: list[str] = []
    statement = False
    any_form = False
    for url in signup or list(site.pages):
        root = site.pages[url]
        for n in root.iter():
            if n.tag == "form":
                any_form = True
            if n.tag == "input" and n.attrs.get("type", "").lower() == "checkbox":
                label = _label_for(root, n)
                if "checked" in n.attrs and d.CONSENT_WORDS.search(label + " " + n.attrs.get("name", "")):
                    preticked.append(f"{url}: “{_cut(label or n.attrs.get('name', 'checkbox'), 120)}”")
                if d.RENEW_CONSENT.search(label):
                    statement = True
        if signup and d.RENEW_CONSENT.search(root.text()):
            statement = True
    if preticked:
        out.append(Finding("consent.preticked", "Consent box for the subscription is ticked in advance", H,
                           "A checkbox about the subscription, renewal or terms is already ticked when the page loads.",
                           "Leave consent boxes unticked so the customer has to tick them.", preticked[:3],
                           Coverage.CHECKED, "high"))
    if not signup or not any_form:
        out.append(Finding("consent.separate", "Sign-up or checkout form not reachable without an account", INFO,
                           "renewscan stops before payment and never creates accounts, so it could not see whether a "
                           "separate consent to the renewal terms is collected. Use the Guided Check.",
                           coverage=Coverage.NOT_REACHABLE))
    elif statement:
        out.append(Finding("consent.separate", "Separate consent to the renewal terms found on the sign-up page", OK))
    else:
        out.append(Finding("consent.separate", "No separate consent to the renewal terms on the visible sign-up page", M,
                           "The sign-up or checkout page reached does not show a checkbox or statement in which the "
                           "customer agrees to automatic renewal. It may appear on a later step that renewscan "
                           "cannot reach.",
                           "Before payment, add an unticked checkbox such as “I agree that my subscription renews "
                           "automatically at $X/month until I cancel.”", signup[:3], Coverage.PARTIAL, "medium"))
    return out


def _label_for(root: Node, box: Node) -> str:
    bid = box.attrs.get("id")
    if bid:
        for n in root.iter():
            if n.tag == "label" and n.attrs.get("for") == bid:
                return n.text()
    for a in box.ancestors():
        if a.tag == "label":
            return a.text()
        if a.tag in {"div", "p", "li", "span"}:
            t = a.text()
            if t:
                return t[:300]
    return box.attrs.get("aria-label", "")


# ---------------------------------------------------------------- C. cancellation

def check_cancellation(site: Site) -> list[Finding]:
    out: list[Finding] = []
    text = site.text_of()
    offline = d.OFFLINE_CANCEL.findall(text)
    online = d.ONLINE_CANCEL.search(text)
    off_ev = [_cut(m.group(0) if hasattr(m, "group") else str(m), 160)
              for m in d.OFFLINE_CANCEL.finditer(text)][:3]
    if offline and not online:
        out.append(Finding("cancel.offline_only", "Cancellation seems to need a call, email, letter or visit", H,
                           "The public pages describe cancelling only through an offline or support channel, and no "
                           "online way to cancel was found.",
                           "Offer cancellation online, as easy as signing up, for example a “Cancel subscription” "
                           "button in account settings, and describe it on the help page.", off_ev,
                           Coverage.PARTIAL, "medium"))
    elif online:
        out.append(Finding("cancel.online_described", "Online cancellation is described", OK))
        if offline:
            out.append(Finding("cancel.offline_only", "Offline cancellation routes also mentioned", INFO,
                               "Both online and offline routes are described; check that the online one is not "
                               "harder to find.", evidence=off_ev))
    else:
        out.append(Finding("cancel.online_described", "No description of online cancellation found", M,
                           "None of the public help, FAQ or terms pages scanned explains how to cancel online.",
                           "Add a help article: “How to cancel: go to Account > Subscription > Cancel.”",
                           site.urls_of("help", "terms")[:3], Coverage.PARTIAL, "medium"))
    link = next(((h, t) for u, root in site.pages.items() for (h, t) in _links(root) if d.CANCEL_LINK.search(t)), None)
    if link:
        out.append(Finding("cancel.link_visible", f"Cancel or manage-subscription link visible (“{_cut(link[1], 60)}”)", OK))
    else:
        out.append(Finding("cancel.link_visible", "No cancel or manage-subscription link visible without logging in", L,
                           "No link such as “Cancel subscription” or “Manage subscription” appears on the public "
                           "pages. Many sites show it only after login, which is fine if it is easy to find there.",
                           "Add a footer or help link to the cancellation page.", coverage=Coverage.PARTIAL,
                           confidence="low"))
    return out


def _links(root: Node) -> list[tuple[str, str]]:
    return [(n.attrs.get("href", ""), n.text()) for n in root.iter() if n.tag == "a"]


# ---------------------------------------------------------------- D. terms

def check_terms(site: Site) -> list[Finding]:
    out: list[Finding] = []
    terms = site.text_of("terms", "help")
    if not site.urls_of("terms"):
        out.append(Finding("terms.missing", "No terms of service page found", INFO,
                           "No terms, conditions or subscription terms page was linked from the pages scanned.",
                           coverage=Coverage.PARTIAL))
        return out
    annual = any(d.ANNUAL.search(o.context) for o in site.offers)
    if annual:
        if d.REMINDER.search(terms):
            out.append(Finding("terms.renewal_reminder", "Renewal reminders for yearly plans are described", OK))
        else:
            out.append(Finding("terms.renewal_reminder", "Yearly plans: no mention of a reminder before renewal", L,
                               "The site sells yearly plans, but the terms and help pages do not say that customers "
                               "get a reminder before renewal. You may send one anyway; this check only reads the "
                               "public text.", "State in the terms that you email a reminder before each yearly "
                               "renewal, with the amount and how to cancel, and make sure it is sent.",
                               site.urls_of("terms")[:2], Coverage.PARTIAL, "low"))
    if d.CHANGE_NOTICE.search(terms):
        out.append(Finding("terms.change_notice", "Notice before price or term changes is described", OK))
    else:
        out.append(Finding("terms.change_notice", "No mention of notice before price or term changes", L,
                           "The terms do not say customers will be told in advance about price increases or material "
                           "changes.", "Add a clause committing to advance notice of price or material term changes, "
                           "with the timing you follow.", site.urls_of("terms")[:2], Coverage.PARTIAL, "low"))
    return out


# ---------------------------------------------------------------- E. guided check and F. signals

def guided_note() -> Finding:
    return Finding("guided.cancel_flow", "Logged-in cancellation flow not checked: run the Guided Check", INFO,
                   "Some rules concern the cancel flow itself (steps, save offers, a “click to cancel” option, "
                   "confirmation). renewscan does not log in. Use the checklist in the report to record what a "
                   "customer sees.", coverage=Coverage.NOT_REACHABLE)


def check_signals(site: Site) -> list[Finding]:
    out: list[Finding] = []
    text = site.text_of()
    if m := d.COUNTDOWN.search(text):
        out.append(Finding("signal.countdown", "Countdown or scarcity wording on the page", INFO,
                           "Countdown timers and “only N left” messages are often reviewed as pressure tactics.",
                           evidence=[_cut(m.group(0), 80)], confidence="low"))
    if m := d.CONFIRMSHAME.search(text):
        out.append(Finding("signal.confirmshaming", "Decline option worded to shame the customer", INFO,
                           "Decline links such as “No thanks, I don't want to save” are often reviewed as dark patterns.",
                           evidence=[_cut(m.group(0), 80)], confidence="low"))
    return out


GUIDED_CHECKLIST = [
    "Log in as a customer and find the cancel option. How many clicks or screens from the home page?",
    "Can the whole cancellation be completed online, without calling, chatting or emailing?",
    "If a save or discount offer appears, is a clear “cancel” or “click to cancel” option shown at the same time?",
    "Is there a clear confirmation (on screen and by email) that the subscription is cancelled?",
    "For yearly plans: is a reminder sent before renewal, with the amount and how to cancel?",
    "After sign-up, does the customer receive an acknowledgment with the renewal terms and how to cancel?",
]
