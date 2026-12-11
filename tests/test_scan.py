import datetime as dt
import json

import pytest

from renewscan import Severity, scan
from renewscan.cli import main
from renewscan.fetch import Fetcher
from renewscan.model import NOTICE
from renewscan.report import html_report, markdown, terminal

TODAY = dt.date(2026, 12, 11)


def run(url, j="ca,ny,nyc", **kw):
    return scan(url, jurisdictions=j, as_of=TODAY, fetcher=Fetcher(delay=0), **kw)


def gaps(r, sev=None):
    return {f.check for f in r.gaps() if sev is None or f.severity is sev}


def test_well_built_app_has_no_possible_gaps(site_url):
    r = run(site_url("goodapp"))
    assert r.gaps() == []
    assert len(r.offers) >= 2
    oks = {f.check for f in r.oks()}
    assert {"disclosure.renewal_statement", "disclosure.recurring_price", "disclosure.trial_terms",
            "consent.separate", "cancel.online_described", "terms.renewal_reminder", "terms.change_notice"} <= oks


def test_gym_that_needs_a_letter_to_cancel(site_url):
    r = run(site_url("gym"))
    high = gaps(r, Severity.HIGH)
    assert {"disclosure.renewal_statement", "disclosure.recurring_price", "cancel.offline_only"} <= high
    assert any(f.check == "signal.countdown" for f in r.notes())


def test_trial_trap(site_url):
    r = run(site_url("trialtrap"))
    assert {"disclosure.trial_terms", "disclosure.renewal_statement", "cancel.offline_only"} <= gaps(r, Severity.HIGH)
    trial = next(f for f in r.gaps() if f.check == "disclosure.trial_terms")
    assert "terms or help pages" in trial.detail  # price exists, but only in the terms
    assert any(f.check == "signal.confirmshaming" for f in r.notes())


def test_preticked_consent(site_url):
    r = run(site_url("preticked"))
    assert "consent.preticked" in gaps(r, Severity.HIGH)


def test_b2b_audience_skips_consumer_only_packs(site_url):
    r = run(site_url("b2bsaas"), j="ca,nyc,us", audience="b2b")
    assert [j["pack"] for j in r.jurisdictions] == ["federal"]
    assert len(r.skipped) == 2
    for f in r.gaps():
        assert all(rr.pack.startswith("US federal") for rr in f.rules)


def test_rules_only_from_selected_jurisdictions(site_url):
    r = run(site_url("gym"), j="ca")
    cites = {rr.citation for f in r.findings for rr in f.rules}
    assert cites and all("Cal." in c for c in cites)
    assert r.selected_by_user


def test_default_is_all_packs_labelled_as_not_selected(site_url):
    r = scan(site_url("gym"), as_of=TODAY, fetcher=Fetcher(delay=0))
    assert not r.selected_by_user
    assert "none selected" in terminal(r)


def test_upcoming_rules_are_labelled_with_a_countdown(site_url):
    r = run(site_url("trialtrap"), j="la")
    f = next(f for f in r.gaps() if f.check == "disclosure.renewal_statement")
    assert f.upcoming_only and f.rules[0].days_until == 21
    later = scan(site_url("trialtrap"), jurisdictions="la", as_of=dt.date(2027, 1, 2), fetcher=Fetcher(delay=0))
    assert not next(f for f in later.gaps() if f.check == "disclosure.renewal_statement").upcoming_only


def test_reports_never_claim_compliance(site_url):
    r = run(site_url("gym"))
    for text in (terminal(r), markdown(r), html_report(r, by="Aryan Ojha")):
        low = text.lower()
        assert "not legal advice" in low
        for banned in ("violation", "non-compliant", "is compliant", "compliant with", "grade "):
            assert banned not in low, banned
    json.dumps(r.to_dict())
    assert r.to_dict()["notice"] == NOTICE


def test_unknown_jurisdiction():
    with pytest.raises(ValueError):
        scan("http://127.0.0.1:9/", jurisdictions="mars")


def test_cli(site_url, tmp_path, capsys):
    out = tmp_path / "r.html"
    assert main(["scan", site_url("gym"), "-j", "ca", "--delay", "0", "--html", str(out)]) == 0
    assert out.read_text("utf-8").startswith("<!DOCTYPE html>")
    assert main(["rules"]) == 0
    assert "louisiana" in capsys.readouterr().out
    sites = tmp_path / "s.csv"
    sites.write_text(f"company,domain\nIronHouse,{site_url('gym')}\n", "utf-8")
    assert main(["batch", str(sites), "-j", "nyc", "--delay", "0", "-o", str(tmp_path / "rep")]) == 0
    assert "IronHouse" in (tmp_path / "rep" / "summary.csv").read_text("utf-8")
