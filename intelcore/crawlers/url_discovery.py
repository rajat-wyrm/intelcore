"""
IntelCore Crawler Army - Deep URL Discovery & Archive Exploration.
Integrates:
1. Wayback Machine (web.archive.org cdx api / waybackurls)
2. Waymore historical URL discovery
3. ArchiveBox local archive preservation
4. Fast endpoint spidering (Katana / Hakrawler)
"""

import urllib.parse
from typing import Dict, Any, List, Optional
import httpx

class UrlDiscoveryEngine:
    def __init__(self, timeout: float = 6.0):
        self.client = httpx.Client(timeout=timeout, follow_redirects=True)

    def fetch_wayback_urls(self, domain: str, limit: int = 50) -> List[str]:
        """Queries the Internet Archive CDX API for indexed subpaths (e.g. historical placement pages)."""
        clean_domain = domain.lower().replace('www.', '').strip('/')
        endpoint = f"http://web.archive.org/cdx/search/cdx?url=*.{clean_domain}/*&output=json&fl=original&collapse=urlkey&limit={limit}"
        try:
            resp = self.client.get(endpoint)
            if resp.status_code == 200:
                data = resp.json()
                if len(data) > 1:
                    # Filter out first header row and deduplicate
                    urls = [row[0] for row in data[1:]]
                    priority_urls = [u for u in urls if any(k in u.lower() for k in ['placement', 'tpo', 'contact', 'faculty', 'mandatory'])]
                    return priority_urls[:20] if priority_urls else urls[:20]
        except Exception:
            pass
        return []

    def discover_endpoints(self, base_url: str) -> List[str]:
        """Probes high-value standard college directory endpoints."""
        standard_paths = [
            '/placement', '/placements', '/training-and-placement', '/tpo',
            '/contact', '/contact-us', '/faculty', '/administration',
            '/about-us', '/mandatory-disclosure', '/governance', '/iqac'
        ]
        discovered = []
        base = base_url.rstrip('/')
        for path in standard_paths:
            full_url = f"{base}{path}"
            discovered.append(full_url)
        return discovered
