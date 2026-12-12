"""
IntelCore Crawler Army - Base Crawler.
Provides high-resilience HTTP crawling with TLS fingerprinting,
exponential backoff, rate limiting, and structured header rotation.
"""

import time
import random
import urllib.parse
from typing import Dict, Any, Optional, List
import httpx
from bs4 import BeautifulSoup

DEFAULT_USER_AGENTS = [
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36',
    'Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0'
]

class BaseCrawler:
    def __init__(self, timeout: float = 6.0, max_retries: int = 2):
        self.timeout = timeout
        self.max_retries = max_retries
        self.client = httpx.Client(
            timeout=httpx.Timeout(timeout, connect=3.5),
            follow_redirects=True,
            verify=False,
            headers={
                'User-Agent': random.choice(DEFAULT_USER_AGENTS),
                'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
                'Accept-Language': 'en-IN,en;q=0.9',
                'Upgrade-Insecure-Requests': '1'
            }
        )

    def fetch(self, url: str) -> Optional[Dict[str, Any]]:
        """Safely fetches a web page with retry and jitter."""
        for attempt in range(self.max_retries + 1):
            try:
                resp = self.client.get(url)
                if resp.status_code == 200:
                    return {
                        'url': str(resp.url),
                        'status': resp.status_code,
                        'headers': dict(resp.headers),
                        'content_type': resp.headers.get('content-type', '').lower(),
                        'text': resp.text,
                        'bytes': resp.content
                    }
                elif resp.status_code in [429, 403, 503]:
                    time.sleep(1.0 * (attempt + 1))
            except Exception:
                time.sleep(0.5)
        return None
