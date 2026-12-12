"""
IntelCore Crawler Army - Dynamic Browser Automation.
Manages headless browser workflows (Playwright / Puppeteer / Stagehand / Lightpanda)
for JavaScript-heavy portals, SPAs, and client-rendered directories.
"""

from typing import Dict, Any, Optional

class DynamicBrowserRunner:
    def __init__(self, headless: bool = True, timeout: int = 15000):
        self.headless = headless
        self.timeout = timeout

    def render_page(self, url: str) -> Optional[Dict[str, Any]]:
        """
        Renders a JavaScript-heavy web page. Falls back to static HTTP if browser is not launched.
        """
        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=self.headless)
                page = browser.new_page()
                page.goto(url, timeout=self.timeout)
                page.wait_for_load_state("networkidle", timeout=self.timeout)
                content = page.content()
                title = page.title()
                browser.close()
                return {'url': url, 'html': content, 'title': title, 'rendered_by': 'playwright'}
        except Exception:
            # Fallback to static fetcher if playwright browser binaries aren't installed
            import httpx
            try:
                resp = httpx.get(url, timeout=10.0, follow_redirects=True, verify=False)
                return {'url': url, 'html': resp.text, 'title': '', 'rendered_by': 'httpx_fallback'}
            except Exception:
                return None
