import datetime as dt

from renewscan import detect as d
from renewscan import rules
from renewscan.dom import parse


def ctx_offers(html):
    return d.offers(parse(html), "https://x/")


def test_offer_detection_and_context():
    o = ctx_offers('<div><p>Pro $12.99/month. Renews automatically until you cancel.</p><a href="/s">Start free trial</a></div>')
    assert len(o) == 1 and o[0].period and o[0].trial
    assert d.RENEWAL.search(o[0].context)


def test_buttons_without_price_or_trial_are_not_offers():
    assert ctx_offers('<div><p>Read our blog about sleep and wellbeing every week.</p><a href="/b">Get started</a></div>') == []


def test_recurring_price_patterns():
    for t in ["$9.99/mo", "$9.99 per month", "$120 billed annually", "billed monthly at $5", "$4 a week"]:
        assert d.RECURRING.search(t), t
    assert not d.RECURRING.search("Only $49.")


def test_post_trial_price():
    assert d.POST_TRIAL_PRICE.search("Free for 7 days, then $9.99/month")
    assert d.POST_TRIAL_PRICE.search("after the 7-day free trial my subscription renews automatically at $9.99")
    assert not d.POST_TRIAL_PRICE.search("Try it free today")


def test_cancellation_wording():
    assert d.OFFLINE_CANCEL.search("To cancel, please call our support team")
    assert d.OFFLINE_CANCEL.search("Cancellations must be made in writing.")
    assert d.OFFLINE_CANCEL.search("call us at 1-800-555-0100 to cancel")
    assert d.ONLINE_CANCEL.search("You can cancel online in your account")
    assert d.ONLINE_CANCEL.search('go to Account > Subscription and click "Cancel subscription"')


def test_rule_packs_load_and_have_sources():
    for pid in rules.available():
        p = rules.load(pid)
        assert p.rules and not p.reviewed_by_lawyer
        for r in p.rules:
            assert r.citation and r.source_url.startswith("https://")
    assert [p.id for p in rules.select("ca,NYC,la")] == ["california", "new_york_city", "louisiana"]


def test_rule_dates():
    la = rules.load("louisiana").rules[0]
    assert la.state(dt.date(2026, 12, 11)) == "upcoming" and la.days_until(dt.date(2026, 12, 11)) == 21
    assert la.state(dt.date(2027, 1, 1)) == "in_force"
    fed = {r.id: r for r in rules.load("federal").rules}
    assert fed["us.ftc.negative_option.pending"].state(dt.date(2026, 12, 11)) == "pending"
