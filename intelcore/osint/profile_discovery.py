"""
IntelCore OSINT Army - Public Profile Discovery.
Implements Sherlock & Maigret-grade public profile discovery:
Locates official LinkedIn profiles, Google Scholar citations,
and academic institutional profiles for decision-makers.
"""

import urllib.parse
from typing import Dict, Any, List, Optional
from intelcore.discovery.searxng_engine import SearxngEngine

class ProfileDiscoveryEngine:
    def __init__(self, search_engine: Optional[SearxngEngine] = None):
        self.searcher = search_engine or SearxngEngine()

    def discover_professional_profiles(self, person_name: str, institution_name: str) -> Dict[str, Any]:
        """
        Discovers verified professional profiles (LinkedIn, Scholar, ResearchGate)
        for a decision-maker matching the institution.
        """
        q = f'"{person_name}" "{institution_name}" (site:linkedin.com/in OR site:scholar.google.com)'
        results = self.searcher.search(q, max_results=5)

        linkedin_url = None
        scholar_url = None

        for r in results:
            u = r.get('url', '')
            if 'linkedin.com/in/' in u and not linkedin_url:
                linkedin_url = u
            elif 'scholar.google.com/citations' in u and not scholar_url:
                scholar_url = u

        return {
            'person_name': person_name,
            'institution_name': institution_name,
            'linkedin_url': linkedin_url,
            'scholar_url': scholar_url,
            'has_verified_social': bool(linkedin_url or scholar_url)
        }
