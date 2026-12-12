"""
IntelCore Armies - Job & Corporate Recruitment Army.
Extracts campus recruitment data and corporate hiring intelligence:
- Companies visiting campuses for recruitment
- Placement statistics: Highest CTC, Average CTC, Total Offers
- Corporate Relations & Campus Hiring decision-makers
"""

import re
from typing import Dict, Any, List, Optional
from intelcore.discovery.searxng_engine import SearxngEngine
from intelcore.documents.table_extractor import TabularDataExtractor

class JobArmy:
    def __init__(self, search_engine: Optional[SearxngEngine] = None):
        self.searcher = search_engine or SearxngEngine()
        self.table_extractor = TabularDataExtractor()

    def discover_recruitment_intelligence(self, inst_name: str, domain: Optional[str] = None) -> Dict[str, Any]:
        """
        Discovers recruiter statistics and top hiring companies for an institution.
        """
        queries = [
            f'"{inst_name}" placement report "highest package" "recruiters"',
            f'"{inst_name}" campus recruitment companies list'
        ]
        if domain:
            queries.append(f'site:{domain} "past recruiters" OR "our recruiters"')

        companies = set()
        highest_ctc = None
        average_ctc = None

        for q in queries:
            results = self.searcher.search(q, max_results=4)
            for r in results:
                content = (r.get('title', '') + ' ' + r.get('content', ''))
                # Extract salary mentions e.g. 45 LPA, 12.5 LPA
                ctc_matches = re.findall(r'(\d+(?:\.\d+)?)\s*(?:LPA|lpa|lakhs?|Lakhs?)', content)
                for num_str in ctc_matches:
                    try:
                        val = float(num_str)
                        if val > 1.0 and val < 150.0:
                            if not highest_ctc or val > highest_ctc:
                                highest_ctc = val
                    except Exception:
                        pass

                # Detect known enterprise tech recruiters
                for comp in ['Google', 'Microsoft', 'Amazon', 'TCS', 'Infosys', 'Wipro', 'Cognizant', 'Accenture', 'L&T', 'Deloitte', 'IBM', 'Oracle', 'Capgemini']:
                    if comp.lower() in content.lower():
                        companies.add(comp)

        return {
            'institution_name': inst_name,
            'top_recruiters': sorted(list(companies)),
            'highest_ctc_lpa': highest_ctc,
            'average_ctc_lpa': average_ctc,
            'source': 'job_army_analytics'
        }
