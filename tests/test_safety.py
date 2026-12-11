import datetime as dt
import json

from renewscan import monitor, safety, scan
from renewscan.cli import main
from renewscan.fetch import Fetcher, Page

TODAY = dt.date(2026, 12, 11)


def _scan(url, **kw):
    return scan(url, jurisdictions="ca", as_of=TODAY, fetcher=Fetcher(delay=0), **kw)


def test_public_mode_stops_when_terms_restrict_automation(site_url):
    r = _scan(site_url("noscrape"))
    assert r.scan_mode == "public"
    assert r.preflight["terms_restrict_automation"] is True
    assert r.stopped and "authorized" in r.stopped
    assert r.findings == []
    assert set(r.pages.values()) <= {"home", "terms"}  # nothing beyond home + terms was read


def test_authorized_mode_scans_and_records_who(site_url):
    r = _scan(site_url("noscrape"), policy=safety.authorized_policy("Jane Doe <jane@ironworks.example>"))
    assert r.stopped is None
    assert r.authorized_by.startswith("Jane Doe")
    assert any(f.check == "cancel.offline_only" for f in r.gaps())


def test_terms_without_restriction_pass_preflight(site_url):
    r = _scan(site_url("goodapp"))
    assert r.preflight["terms_checked"] and not r.preflight["terms_restrict_automation"]
    assert r.stopped is None and r.findings


def test_authorization_needs_a_name():
    import pytest

    with pytest.raises(ValueError):
        safety.authorized_policy(" ")


def test_restriction_wording():
    t = safety.terms_restrictions
    assert t("You may not use bots or crawlers to access the Service.")
    assert t("Scraping of this website is prohibited.")
    assert not t("We use automated systems to send renewal reminders.")
    assert not t("You can cancel online at any time.")


def test_public_mode_is_capped():
    p = safety.public_policy()
    assert p.max_pages <= 8 and p.delay >= 2 and p.stop_if_terms_restrict


class _Refusing:
    def __init__(self, status):
        self.status, self.calls = status, 0

    def allowed(self, url):
        return True

    def get(self, url):
        self.calls += 1
        return Page(url=url, final_url=url, status=self.status, headers={}, html="")


def test_stops_on_refusal_and_does_not_retry():
    for status in (403, 429, 503):
        f = _Refusing(status)
        r = scan("https://example.com", fetcher=f, as_of=TODAY)
        assert f.calls == 1
        assert r.stopped and str(status) in r.stopped


def test_opt_out_list_blocks_everything(site_url):
    safety.add_optout("http://127.0.0.1")
    f = _Refusing(200)
    r = scan("https://127.0.0.1/x", fetcher=f, as_of=TODAY)
    assert f.calls == 0 and "opt-out" in r.stopped
    assert safety.remove_optout("127.0.0.1")
    assert not safety.is_opted_out("127.0.0.1")


def test_subdomains_of_opted_out_domain_are_skipped():
    safety.add_optout("www.example.com")
    assert safety.is_opted_out("shop.example.com")
    assert not safety.is_opted_out("example.org")


def test_audit_log_records_every_request(site_url, tmp_path):
    log = safety.AuditLog(tmp_path / "a.jsonl")
    _scan(site_url("goodapp"), audit=log)
    events = [json.loads(x) for x in (tmp_path / "a.jsonl").read_text(encoding="utf-8").splitlines()]
    kinds = [e["event"] for e in events]
    assert kinds[0] == "scan_start" and kinds[-1] == "scan_end"
    assert kinds.count("request") >= 3
    assert all(e["mode"] == "public" for e in events if e["event"] == "request")


def test_personal_data_is_redacted(site_url):
    assert safety.redact("mail a@b.co or call +1 (555) 010-2233, $9.99/mo") == "mail [email] or call [phone], $9.99/mo"
    r = _scan(site_url("noscrape"), policy=safety.authorized_policy("Owner"))
    blob = json.dumps(r.to_dict())
    assert "legal@ironworks.example" not in blob and "010-2233" not in blob


def test_monitor_refuses_unauthorised_and_diffs(site_url, tmp_path):
    cfg = tmp_path / "m.yaml"
    cfg.write_text(f"""sites:
  - url: {site_url('gym')}
    jurisdictions: ca
    authorized_by: "Gym Owner <owner@gym.example>"
    authorization_date: 2026-12-01
  - url: {site_url('trialtrap')}
    jurisdictions: ca
""", encoding="utf-8")
    state = tmp_path / "state"
    first = monitor.run(cfg, state, fetcher=Fetcher(delay=0), as_of=TODAY)
    assert first[0].status == "scanned" and first[0].new == [] and first[0].still_open >= 3
    assert first[1].status == "refused" and "authorized_by" in first[1].message

    # pretend last time there was one fewer gap and one gap that has since been fixed
    last = next(state.glob("*/last.json"))
    data = json.loads(last.read_text(encoding="utf-8"))
    data["findings"] = [f for f in data["findings"] if f["check"] != "cancel.offline_only"]
    data["findings"].append({"check": "consent.preticked", "title": "Pre-ticked box", "severity": "high"})
    last.write_text(json.dumps(data), encoding="utf-8")
    second = monitor.run(cfg, state, fetcher=Fetcher(delay=0), as_of=TODAY)
    assert [g["check"] for g in second[0].new] == ["cancel.offline_only"]
    assert [g["check"] for g in second[0].resolved] == ["consent.preticked"]
    assert second[0].new_high
    assert "not legal advice" in monitor.summary(second).lower()


def test_monitor_rejects_future_authorization():
    assert monitor.check_authorization({"url": "x.com", "authorized_by": "Owner", "authorization_date": "2999-01-01"})


def test_cli_scan_public_stop_and_optout(site_url, capsys):
    assert main(["scan", site_url("noscrape"), "-j", "ca", "--delay", "0"]) == 0
    out = capsys.readouterr().out
    assert "Stopped:" in out and "public mode" in out
    assert main(["optout", "add", "blocked.example"]) == 0
    assert main(["optout", "list"]) == 0
    assert "blocked.example" in capsys.readouterr().out
