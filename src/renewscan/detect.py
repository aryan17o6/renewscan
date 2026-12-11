"""Find subscription offers, their buttons, and the wording around them."""

from __future__ import annotations

import re

from .dom import Node
from .model import Offer

PRICE = re.compile(r"(?:US\s?)?\$\s?\d{1,4}(?:[.,]\d{2})?")
_PERIOD = (r"(?:/\s?|per\s+|a\s+|each\s+|every\s+)(?:mo(?:nth)?|month|yr|year|annum|week|wk|quarter)\b"
           r"|\bmonthly\b|\bannually\b|\byearly\b|\bweekly\b|\bquarterly\b|\bbilled\s+(?:monthly|annually|yearly|every\s+\w+)")
RECURRING = re.compile(rf"\$\s?\d{{1,4}}(?:[.,]\d{{2}})?\s*(?:USD\s*)?(?:{_PERIOD})|(?:{_PERIOD})[^.$]{{0,25}}\$\s?\d", re.I)
ANNUAL = re.compile(r"/\s?(?:yr|year)\b|per\s+year|\bannual(?:ly)?\b|\byearly\b|billed\s+(?:annually|yearly)|12[- ]month", re.I)
_NUM = r"(?:\d{1,3}|one|two|three|seven|ten|fourteen|thirty)"
TRIAL = re.compile(rf"{_NUM}[- ]?(?:day|week|month)s?\s+(?:free\s+)?trial|free\s+for\s+{_NUM}\s+(?:days?|weeks?|months?)|"
                   r"\btry\s+(?:it\s+)?(?:\w+\s+)?free\b|\bfree\s+trial\b|first\s+(?:month|week)\s+(?:is\s+)?free|start\s+(?:your\s+)?free", re.I)
TRIAL_LENGTH = re.compile(rf"{_NUM}[- ]?(?:day|week|month)s?\s+(?:free\s+)?trial|free\s+for\s+{_NUM}\s+(?:days?|weeks?|months?)|"
                          r"first\s+(?:month|week)\s+(?:is\s+)?free", re.I)
POST_TRIAL_PRICE = re.compile(r"(?:\bthen\b|after\s+(?:the\s+|your\s+)?[^.$]{0,25}?trial[^.$]{0,60}?|"
                              r"trial\s+ends[^.$]{0,60}?)\s*(?:just\s+|only\s+)?\$\s?\d", re.I)
RENEWAL = re.compile(r"renews?\s+automatically|auto[- ]?renew|automatically\s+renew|\brecurring\b|until\s+(?:you\s+)?cancel|"
                     r"until\s+cancell?ed|subscription\s+(?:continues|renews)|will\s+be\s+(?:charged|billed)\s+(?:every|each|monthly|annually|"
                     r"yearly|automatically)|charged\s+(?:automatically|every|each)|billed\s+(?:automatically|every|each)|"
                     r"continuous\s+service|renewal\s+(?:term|period)", re.I)
CANCEL_INFO = re.compile(r"cancel\s+(?:anytime|any\s+time|at\s+any\s+time|online|in\s+(?:your\s+)?account|from\s+(?:your\s+)?account|"
                         r"in\s+(?:the\s+)?(?:app|settings)|before)|how\s+to\s+cancel|to\s+cancel,?\s+(?:go|visit|click|open)|"
                         r"manage\s+(?:your\s+)?subscription|cancellation\s+policy", re.I)

_CTA = re.compile(
    r"^(?:start|begin|try|get|join|subscribe|sign\s?up|buy|choose|select|claim|activate|continue|upgrade|go|"
    r"become|unlock|order|book|enroll|register)\b", re.I)
_CTA_WORDS = re.compile(r"trial|free|subscri|join|member|plan|started|premium|pro\b|now|sign\s?up|buy|checkout|"
                        r"payment|unlock|order|box|enroll|access|continue", re.I)


def is_cta(n: Node) -> bool:
    if n.tag not in {"a", "button", "input"} and n.attrs.get("role") != "button":
        return False
    if n.tag == "input" and n.attrs.get("type", "").lower() not in {"submit", "button"}:
        return False
    t = n.text() or n.attrs.get("aria-label", "")
    return 2 < len(t) <= 45 and bool(_CTA.search(t)) and bool(_CTA_WORDS.search(t))


def context_of(n: Node, min_chars: int = 140, max_chars: int = 1400, max_up: int = 5) -> str:
    """Text of the smallest ancestor block around a button that has enough words to be the offer."""
    best = n.text()
    for i, a in enumerate(n.ancestors()):
        t = a.text()
        if len(t) > max_chars:
            break
        best = t
        if len(t) >= min_chars or i + 1 >= max_up:
            break
    return best


def offers(root: Node, url: str) -> list[Offer]:
    out: list[Offer] = []
    seen: set[tuple[str, str]] = set()
    for n in root.iter():
        if not is_cta(n):
            continue
        ctx = context_of(n)
        price_m = RECURRING.search(ctx) or PRICE.search(ctx)
        trial_m = TRIAL.search(ctx) or TRIAL.search(n.text())
        if not price_m and not trial_m:
            continue
        key = (n.text().lower(), ctx[:120])
        if key in seen:
            continue
        seen.add(key)
        rec = RECURRING.search(ctx)
        out.append(Offer(url=url, cta=n.text() or n.attrs.get("aria-label", ""), context=ctx,
                         price=price_m.group(0).strip() if price_m else None,
                         period=rec.group(0).strip() if rec else None,
                         trial=trial_m.group(0).strip() if trial_m else None))
    return out


# ---------------------------------------------------------------- cancellation wording

OFFLINE_CANCEL = re.compile(
    r"(?:call|phone|telephone|ring)\s+(?:us\s+)?(?:at\s+[\d\-\(\) .+]{7,20}\s+)?to\s+cancel|"
    r"to\s+cancel[^.]{0,90}?\b(?:call|phone|telephone|contact\s+(?:our\s+)?(?:customer\s+)?(?:support|service|care|team)|"
    r"e-?mail\s+us|send\s+(?:us\s+)?an?\s+e-?mail|write\s+to|by\s+mail|letter|in\s+person|visit\s+(?:the|our|any|your)\s+"
    r"(?:front\s+desk|club|gym|location|store|branch))|"
    r"cancell?ations?\s+(?:requests?\s+)?(?:must|should|can\s+only)\s+be\s+(?:made|sent|submitted|requested)\s+(?:by|in|via|through)\s+"
    r"(?:writing|mail|e-?mail|phone|telephone|person)|certified\s+(?:mail|letter)", re.I)
ONLINE_CANCEL = re.compile(
    r"cancel\s+(?:online|anytime\s+online|in\s+(?:your\s+)?account|from\s+(?:your\s+)?(?:account|dashboard|profile)|"
    r"in\s+(?:the\s+)?(?:app|settings))|(?:account|profile|subscription|billing)\s+(?:settings|page|section)[^.]{0,70}cancel|"
    r"click\s+(?:on\s+)?[\"“'‘]?cancel|cancel[^.]{0,40}(?:with\s+one\s+click|in\s+a\s+few\s+clicks)|"
    r"go\s+to\s+[^.]{0,40}(?:subscription|membership|billing|account)[^.]{0,40}(?:select|choose|click|tap)[^.]{0,20}cancel", re.I)
CANCEL_LINK = re.compile(r"\bcancel\b|manage\s+(?:my\s+|your\s+)?(?:subscription|membership|plan)|"
                         r"(?:subscription|membership|billing)\s+settings", re.I)

# ---------------------------------------------------------------- consent

CONSENT_WORDS = re.compile(r"renew|recurring|subscription|auto|billed|charged|until\s+(?:you\s+)?cancel|agree|consent|"
                           r"authori[sz]e|terms", re.I)
RENEW_CONSENT = re.compile(r"(?:agree|consent|authori[sz]e|understand|accept)[^.]{0,160}(?:renew|recurring|until\s+(?:you\s+)?cancel|"
                           r"charged\s+(?:every|each|automatically)|billed\s+(?:every|each|automatically))|"
                           r"(?:renew|recurring)[^.]{0,160}(?:agree|consent|authori[sz]e)", re.I)

# ---------------------------------------------------------------- terms

REMINDER = re.compile(r"(?:remind|notif|notice|e-?mail|alert)[^.]{0,90}(?:before|prior\s+to|ahead\s+of|in\s+advance\s+of)"
                      r"[^.]{0,50}(?:renew|charge|billing)", re.I)
CHANGE_NOTICE = re.compile(r"(?:notify|notice|inform|e-?mail|tell)[^.]{0,90}(?:change|increase)[^.]{0,50}(?:price|fee|terms|plan)|"
                           r"(?:price|fee)\s+(?:change|increase)s?[^.]{0,90}(?:notify|notice|advance|inform)", re.I)

# ---------------------------------------------------------------- dark-pattern signals

COUNTDOWN = re.compile(r"(?:offer|deal|sale|discount|price)\s+(?:ends|expires)\s+in|\b\d{1,2}:\d{2}:\d{2}\b|"
                       r"only\s+\d+\s+(?:left|spots|seats)", re.I)
CONFIRMSHAME = re.compile(r"no,?\s+thanks?,?\s+i\s+(?:don'?t|do\s+not)\s+(?:want|like|need)|i'?d\s+rather\s+(?:pay|miss|lose)|"
                          r"i\s+(?:don'?t|do\s+not)\s+(?:like|want)\s+(?:saving|savings|deals|discounts|money)", re.I)
