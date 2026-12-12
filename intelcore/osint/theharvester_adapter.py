"""
IntelCore OSINT Army - theHarvester Domain Intelligence.
Harvests publicly indexed emails, subdomains, and staff rosters
across search engine indices without active intrusion.
"""

import re
from typing import Dict, Any, List, Set, Optional
from intelcore.discovery.searxng_engine import SearxngEngine

class TheHarvesterAdapter:
    def __init__(self, search_engine: Optional[SearxngEngine] = None):
        self.searcher = search_engine or SearxngEngine()

    def harvest_domain(self, domain: str) -> Dict[str, Any]:
        """
        Discovers publicly indexed email addresses and subdomains for a domain.
        """
        clean_domain = domain.lower().replace('www.', '').strip('/')
        queries = [
            f'site:{clean_domain} "@{clean_domain}"',
            f'"{clean_domain}" email contact officer',
            f'site:{clean_domain} "placement" OR "tpo"'
        ]

        found_emails: Set[str] = set()
        found_subdomains: Set[str] = set()

        email_regex = re.compile(rf'\b[a-zA-Z0-9._%+-]+@{re.escape(clean_domain)}\b', re.IGNORECASE)

        for q in queries:
            results = self.searcher.search(q, max_results=8)
            for r in results:
                content = (r.get('title', '') + ' ' + r.get('content', '')).lower()
                for em in email_regex.findall(content):
                    found_emails.add(em.lower())

                # Check subdomains from result URLs
                url = r.get('url', '')
                if clean_domain in url:
                    sub = url.split('://')[-1].split('/')[0]
                    if sub.endswith(clean_domain) and sub != clean_domain:
                        found_subdomains.add(sub)

        return {
            'domain': clean_domain,
            'discovered_emails': sorted(list(found_emails)),
            'discovered_subdomains': sorted(list(found_subdomains)),
            'source': 'theharvester_passive_intel'
        }
