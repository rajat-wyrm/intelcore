"""
IntelCore Entity Resolution - Splink-Grade Probabilistic Linkage.
Resolves duplicate records across heterogeneous web sources using
multi-attribute probabilistic weights (Name, Role, Domain, District).
"""

from typing import Dict, Any, List, Tuple
from intelcore.entity_resolution.rapidfuzz_matcher import RapidFuzzMatcher

class SplinkEntityResolver:
    def __init__(self, match_threshold: float = 0.85):
        self.matcher = RapidFuzzMatcher()
        self.match_threshold = match_threshold

    def calculate_linkage_probability(self, record_a: Dict[str, Any], record_b: Dict[str, Any]) -> float:
        """
        Calculates Fellegi-Sunter probabilistic match score across attributes.
        """
        # 1. Exact email match -> 100% same person
        em_a = (record_a.get('email') or '').lower().strip()
        em_b = (record_b.get('email') or '').lower().strip()
        if em_a and em_b and em_a == em_b:
            return 1.0

        # 2. Exact mobile match -> 100% same person
        ph_a = record_a.get('mobile')
        ph_b = record_b.get('mobile')
        if ph_a and ph_b and ph_a == ph_b:
            return 1.0

        score = 0.0
        total_weight = 0.0

        # Name match weight: 40%
        name_sim = self.matcher.match_person_names(record_a.get('person_name', ''), record_b.get('person_name', ''))
        score += name_sim * 0.40
        total_weight += 0.40

        # Institution/Domain match weight: 35%
        dom_a = (record_a.get('domain') or '').lower()
        dom_b = (record_b.get('domain') or '').lower()
        if dom_a and dom_b and dom_a == dom_b:
            score += 0.35
        else:
            inst_sim = self.matcher.match_institution_names(record_a.get('institution_name', ''), record_b.get('institution_name', ''))
            score += inst_sim * 0.35
        total_weight += 0.35

        # Designation/Seniority match weight: 25%
        desig_sim = self.matcher.match_institution_names(record_a.get('designation', ''), record_b.get('designation', ''))
        score += desig_sim * 0.25
        total_weight += 0.25

        return round(score / total_weight, 4)

    def is_same_entity(self, record_a: Dict[str, Any], record_b: Dict[str, Any]) -> bool:
        return self.calculate_linkage_probability(record_a, record_b) >= self.match_threshold

SplinkResolver = SplinkEntityResolver
