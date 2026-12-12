"""
IntelCore Discovery Engine - SearXNG & Multi-Engine Meta-Search.
Interfaces with self-hosted private SearXNG (127.0.0.1:8888) with upstream engines:
Google, Brave, DuckDuckGo, Bing.
Includes automatic cooldown handling and DDGS failover.
"""

import time
import random
from typing import Dict, Any, List, Optional
import httpx
from duckduckgo_search import DDGS

SEARXNG_DEFAULT_URL = "http://127.0.0.1:8888/search"

class SearxngEngine:
    def __init__(self, endpoint: str = SEARXNG_DEFAULT_URL, timeout: float = 8.0):
        self.endpoint = endpoint
        self.timeout = timeout
        self.client = httpx.Client(timeout=timeout, follow_redirects=True)
        self.cooldown_until = 0.0

    def is_healthy(self) -> bool:
        try:
            base_url = self.endpoint.replace('/search', '')
            resp = self.client.get(base_url, timeout=4.0)
            return resp.status_code == 200
        except Exception:
            return False

    def search(self, query: str, max_results: int = 10, language: str = 'en-IN') -> List[Dict[str, Any]]:
        """
        Executes query on SearXNG meta-search instance.
        Falls back to DuckDuckGo direct if SearXNG is unavailable or rate-limited.
        """
        results = []
        if time.time() > self.cooldown_until:
            try:
                params = {
                    'q': query,
                    'format': 'json',
                    'language': language,
                    'safesearch': '0'
                }
                resp = self.client.get(self.endpoint, params=params)
                if resp.status_code == 200:
                    data = resp.json()
                    for r in data.get('results', [])[:max_results]:
                        results.append({
                            'title': r.get('title', ''),
                            'url': r.get('url', ''),
                            'content': r.get('content', ''),
                            'engine': r.get('engine', 'searxng'),
                            'score': r.get('score', 1.0)
                        })
                    return results
                elif resp.status_code in [429, 403, 502]:
                    self.cooldown_until = time.time() + 45.0
            except Exception:
                self.cooldown_until = time.time() + 30.0

        # Failover to DDGS direct
        try:
            with DDGS() as ddgs:
                for r in ddgs.text(query, max_results=max_results):
                    results.append({
                        'title': r.get('title', ''),
                        'url': r.get('href', ''),
                        'content': r.get('body', ''),
                        'engine': 'duckduckgo_failover',
                        'score': 0.8
                    })
        except Exception:
            pass

        return results
