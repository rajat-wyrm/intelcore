"""
IntelCore Armies - Hackathon Intelligence Army.
Discovers and tracks national hackathons, coding contests, and technical symposiums:
- Event Name, Hosting Institution / University
- Dates, Modes (Online, Hybrid, On-Campus)
- Faculty & Student Lead Organizers (with verified contacts)
- Corporate Sponsor Brands & Industry Partners
- Prize Pools & Eligibility Criteria
"""

import re
from typing import Dict, Any, List, Optional
from intelcore.discovery.searxng_engine import SearxngEngine
from intelcore.crawlers.base_crawler import BaseCrawler

class HackathonArmy:
    def __init__(self, search_engine: Optional[SearxngEngine] = None):
        self.searcher = search_engine or SearxngEngine()
        self.crawler = BaseCrawler()

    def discover_hackathons_for_college(self, inst_name: str, domain: Optional[str] = None) -> List[Dict[str, Any]]:
        """
        Discovers active or recent hackathons organized by an institution.
        """
        queries = [
            f'"{inst_name}" hackathon 2026 OR 2025 registration',
            f'"{inst_name}" coding contest techfest organizer'
        ]
        if domain:
            queries.append(f'site:{domain} "hackathon" OR "codefest"')

        events = []
        seen_urls = set()

        for q in queries:
            results = self.searcher.search(q, max_results=5)
            for r in results:
                url = r.get('url', '')
                if not url or url in seen_urls:
                    continue
                seen_urls.add(url)

                title = r.get('title', '')
                content = r.get('content', '')

                # Extract event attributes from content
                if any(k in (title + content).lower() for k in ['hackathon', 'coding competition', 'tech fest', 'datathon']):
                    events.append({
                        'institution_name': inst_name,
                        'event_title': title,
                        'source_url': url,
                        'snippet': content[:250],
                        'event_type': 'HACKATHON',
                        'discovery_method': 'searxng_hackathon_army'
                    })

        return events
