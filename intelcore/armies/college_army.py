"""
IntelCore Armies - College Intelligence Army.
Autonomous discovery, extraction, and verification of higher education institutions:
- Level A: TPOs, Placement Directors, Career Development Heads
- Level B: Principals, Directors, Vice-Chancellors, Registrars
- Level C: Deans of Corporate Relations, Innovation Heads, HODs
- Institutional Identity: AISHE, AICTE, NAAC, NIRF, Addresses, Websites
"""

import re
import urllib.parse
from typing import Dict, Any, List, Optional
from intelcore.discovery.searxng_engine import SearxngEngine
from intelcore.crawlers.crawl4ai_extractor import Crawl4AiExtractor
from intelcore.crawlers.base_crawler import BaseCrawler
from intelcore.verification.reacher_engine import ReacherEngine
from intelcore.verification.phone_validator import PhoneValidator
from intelcore.scoring.confidence_scorer import ConfidenceScorer

ROLE_PATTERNS = {
    'LEVEL_A_TPO': [
        r'(?:training\s*(?:&|and)?\s*placement\s*(?:officer|head|incharge|director|cell|coordinator|convener))',
        r'(?:head\s*[-–—:,]?\s*(?:training\s*(?:&|and)?\s*)?placement(?:s)?)',
        r'(?:head\s*[-–—:,]?\s*(?:cdpc|cdc|tnp|t&p|tapc|placement\s*cell))',
        r'(?:placement\s*director)',
        r'(?:director\s*[-–—:]?\s*(?:training\s*(?:&|and)?\s*)?placement(?:s)?)',
        r'(?:(?:associate\s*)?dean\s*[-–—:]?\s*(?:training\s*(?:&|and)?\s*)?placement(?:s)?)',
        r'(?:career\s*development\s*(?:cell|centre|center|and\s*placement))',
        r'(?:cdpc)',
        r'(?:tpo)',
        r'(?:placement\s*officer)'
    ],
    'LEVEL_B_LEADERSHIP': [
        r'(?:vice\s*[-–—]?\s*chancellor)',
        r'(?:director\s*general)',
        r'(?:principal)',
        r'(?:director)',
        r'(?:provost)',
        r'(?:registrar)'
    ],
    'LEVEL_C_INNOVATION': [
        r'(?:corporate\s*relations\s*head)',
        r'(?:dean\s*[-–—:]?\s*industry\s*relations)',
        r'(?:dean\s*[-–—:]?\s*academics)',
        r'(?:dean\s*[-–—:]?\s*r&d)'
    ]
}

HONORIFICS = r'(?:Dr\.|Prof\.|Mr\.|Mrs\.|Ms\.|Shri|Smt\.)'
EMAIL_REGEX = re.compile(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,7}\b')
DISALLOWED_NAMES = {'placement', 'training', 'cell', 'office', 'department', 'team', 'committee', 'head', 'officer'}

class CollegeArmy:
    def __init__(self, search_engine: Optional[SearxngEngine] = None, reacher: Optional[ReacherEngine] = None):
        self.searcher = search_engine or SearxngEngine()
        self.crawler = BaseCrawler()
        self.reacher = reacher or ReacherEngine()
        self.phone_val = PhoneValidator()
        self.scorer = ConfidenceScorer()

    def process_college(self, inst: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Executes end-to-end intelligence acquisition for a college.
        """
        inst_name = inst['official_name']
        district = inst.get('district', '')
        domain = inst.get('official_domain', '').lower().replace('www.', '')

        # 1. Search high-precision placement queries
        queries = [
            f'"{inst_name}" {district} training placement officer email phone',
            f'"{inst_name}" principal director email mobile'
        ]
        if domain:
            queries.append(f'site:{domain} "placement" OR "tpo" OR "contact"')

        candidate_urls = []
        if inst.get('official_website'):
            candidate_urls.append(inst['official_website'])

        for q in queries:
            results = self.searcher.search(q, max_results=6)
            for r in results:
                u = r.get('url', '')
                if u and u not in candidate_urls and not any(agg in u.lower() for agg in ['shiksha.com', 'collegedunia.com', 'careers360.com']):
                    candidate_urls.append(u)

        discovered_contacts = []

        # 2. Crawl priority pages
        for u in candidate_urls[:4]:
            page_data = self.crawler.fetch(u)
            if not page_data:
                continue

            # Convert to structured markdown via Crawl4AI methodology
            extracted = Crawl4AiExtractor.html_to_clean_markdown(page_data['text'])
            text = extracted['markdown']
            text_lower = text.lower()

            # Verify entity & location
            has_place = district.lower() in text_lower if district else True
            url_is_official = domain in u.lower() if domain else True

            if not (url_is_official or has_place):
                continue

            # 3. Match Roles & Extract Contacts
            for tier, patterns in ROLE_PATTERNS.items():
                for pat in patterns:
                    for match in re.finditer(pat, text_lower):
                        start = max(0, match.start() - 150)
                        end = min(len(text), match.end() + 250)
                        window = text[start:end]

                        contact = self._extract_contact(window, tier, inst, u)
                        if contact and not any(c['person_name'].lower() == contact['person_name'].lower() for c in discovered_contacts):
                            discovered_contacts.append(contact)

        return discovered_contacts

    def _extract_contact(self, window: str, tier: str, inst: Dict[str, Any], url: str) -> Optional[Dict[str, Any]]:
        # Extract Name
        name = None
        m = re.search(rf'({HONORIFICS}\s+[A-Z][a-zA-Z\.]+(?:\s+[A-Z][a-zA-Z\.]+){{1,3}})', window)
        if m:
            cand = m.group(1).strip()
            cand = re.sub(r'\s+(?:Phone|Email|Mobile|Tel|Fax|Contact|Landline)\b.*$', '', cand, flags=re.I).strip()
            cand = cand.rstrip(' .,:;-').strip()
            cand_words = set(re.findall(r'\b[a-z]+\b', cand.lower()))
            if not cand_words.intersection(DISALLOWED_NAMES):
                name = cand

        if not name:
            return None

        name_pos = window.find(name)
        if name_pos == -1:
            name_pos = 0

        # Extract Closest Email
        email = None
        min_em_dist = 99999
        for em_m in EMAIL_REGEX.finditer(window):
            em = em_m.group(0).lower().strip().rstrip('.')
            if not self.reacher.disposable.is_role_account(em):
                dist = abs(em_m.start() - name_pos)
                if dist < min_em_dist:
                    min_em_dist = dist
                    email = em

        # Extract Closest Mobile
        mobile = None
        min_ph_dist = 99999
        for ph_m in re.finditer(r'(?:(?:\+91|91|0)[-.\s]?)?([6-9]\d{4}[-.\s]?\d{5})\b', window):
            raw_ph = ph_m.group(1)
            v_res = self.phone_val.validate_and_format_mobile(raw_ph)
            if v_res['is_valid']:
                dist = abs(ph_m.start() - name_pos)
                if dist < min_ph_dist:
                    min_ph_dist = dist
                    mobile = v_res['formatted_e164']

        # Discard if neither email nor mobile
        if not email and not mobile:
            return None

        # Reacher verification
        reacher_res = self.reacher.verify_email(email) if email else None
        reacher_verdict = reacher_res['reacher_verdict'] if reacher_res else 'NOT_PROVIDED'
        is_deliverable = reacher_res['is_deliverable'] if reacher_res else False

        # Calculate 100-Point Quality Score
        score, classification, _ = self.scorer.score_contact(
            source_is_official=True,
            designation_matched=True,
            email_reacher_deliverable=is_deliverable,
            phone_dot_valid=bool(mobile),
            has_linkedin_profile=False,
            source_freshness_days=1
        )

        clean_excerpt = re.sub(r'\s+', ' ', window).strip()
        if len(clean_excerpt) > 220:
            clean_excerpt = clean_excerpt[:217] + "..."

        return {
            'institution_id': inst['institution_id'],
            'institution_name': inst['official_name'],
            'person_name': name,
            'designation': 'Training & Placement Officer' if tier == 'LEVEL_A_TPO' else ('Principal / Director' if tier == 'LEVEL_B_LEADERSHIP' else 'Dean / Head'),
            'seniority_level': tier,
            'email': email,
            'mobile': mobile,
            'reacher_verdict': reacher_verdict,
            'confidence_score': score,
            'confidence_classification': classification,
            'source_url': url,
            'evidence_excerpt': clean_excerpt
        }
