"""Browser rendering. Skipped when Playwright or a Chromium/Chrome is not available."""

import datetime as dt

import pytest

from renewscan import scan
from renewscan.fetch import Fetcher


def _ok() -> bool:
    try:
        from playwright.sync_api import sync_playwright

        from renewscan.browser import _launch

        with sync_playwright() as p:
            _launch(p).close()
        return True
    except Exception:  # noqa: BLE001
        return False


pytestmark = pytest.mark.skipif(not _ok(), reason="no Playwright browser available")


def test_offer_built_by_javascript_needs_browser_mode(site_url):
    static = scan(site_url("jsapp"), jurisdictions="ca", as_of=dt.date(2026, 12, 11), fetcher=Fetcher(delay=0))
    assert static.offers == []
    rendered = scan(site_url("jsapp"), jurisdictions="ca", as_of=dt.date(2026, 12, 11), fetcher=Fetcher(delay=0),
                    browser=True)
    assert rendered.mode == "browser" and len(rendered.offers) == 1
    assert not [f for f in rendered.gaps() if f.check.startswith("disclosure.")]
