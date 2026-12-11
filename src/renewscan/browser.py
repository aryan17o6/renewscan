"""Optional rendering in headless Chromium (``--browser``) for sites that build pages with JavaScript.

renewscan never clicks buy, submits forms, logs in or enters payment details; it only loads pages.
"""

from __future__ import annotations

import shutil

from .fetch import Fetcher, Page


def _launch(p):  # noqa: ANN001, ANN202
    try:
        return p.chromium.launch(headless=True)
    except Exception:  # noqa: BLE001 - bundled Chromium missing: try a system Chrome
        exe = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")
        if not exe:
            raise
        return p.chromium.launch(headless=True, executable_path=exe, args=["--no-sandbox"])


class BrowserFetcher:
    """Same interface as Fetcher.get, but returns the rendered HTML. robots.txt and delays still apply."""

    def __init__(self, polite: Fetcher):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as e:
            raise RuntimeError('Browser mode needs Playwright: pip install "renewscan[browser]" && '
                               "playwright install chromium") from e
        self.polite = polite
        self._pw = sync_playwright().start()
        self._browser = _launch(self._pw)
        self._ctx = self._browser.new_context(locale="en-US")

    def get(self, url: str) -> Page:
        if not self.polite.allowed(url):
            return Page(url=url, error="blocked by robots.txt")
        page = self._ctx.new_page()
        try:
            resp = page.goto(url, wait_until="load", timeout=30000)
            page.wait_for_timeout(1500)
            headers = {k.lower(): v for k, v in (resp.headers.items() if resp else [])}
            return Page(url=url, final_url=page.url, status=resp.status if resp else 0, headers=headers,
                        html=page.content())
        except Exception as e:  # noqa: BLE001
            return Page(url=url, error=f"{type(e).__name__}: {e}")
        finally:
            page.close()

    def close(self) -> None:
        self._browser.close()
        self._pw.stop()
