"""
IntelCore Scoring Engine - 100-Point Quality & Confidence Scoring Model.
Implements the multi-dimensional scoring framework specified in Section 14:
- Official institutional source provenance: up to 30 pts
- Contact / designation match: up to 20 pts
- Email verification signals (Reacher SMTP deliverable): up to 20 pts
- Phone validation signals (DoT valid mobile): up to 10 pts
- LinkedIn / professional profile consistency: up to 10 pts
- Source freshness: up to 10 pts

Classifications:
- 90–100: High confidence
- 75–89: Strong
- 55–74: Moderate
- 30–54: Weak
- Below 30: Unconfirmed
"""

from typing import Dict, Any, Tuple

class ConfidenceScorer:
    @staticmethod
    def score_contact(
        source_is_official: bool,
        designation_matched: bool,
        email_reacher_deliverable: bool,
        phone_dot_valid: bool,
        has_linkedin_profile: bool,
        source_freshness_days: int = 1
    ) -> Tuple[int, str, Dict[str, int]]:
        """
        Calculates 100-point composite score and returns (score, classification, breakdown).
        """
        breakdown = {
            'official_source': 0,
            'designation_match': 0,
            'email_reacher': 0,
            'phone_dot': 0,
            'linkedin_profile': 0,
            'source_freshness': 0
        }

        # 1. Official institutional source (30 pts)
        if source_is_official:
            breakdown['official_source'] = 30
        else:
            breakdown['official_source'] = 10 # Aggregator or external lead

        # 2. Contact / Designation match (20 pts)
        if designation_matched:
            breakdown['designation_match'] = 20
        else:
            breakdown['designation_match'] = 5

        # 3. Email verification signals (20 pts)
        if email_reacher_deliverable:
            breakdown['email_reacher'] = 20
        else:
            breakdown['email_reacher'] = 0

        # 4. Phone validation signals (10 pts)
        if phone_dot_valid:
            breakdown['phone_dot'] = 10
        else:
            breakdown['phone_dot'] = 0

        # 5. LinkedIn / Profile consistency (10 pts)
        if has_linkedin_profile:
            breakdown['linkedin_profile'] = 10
        else:
            breakdown['linkedin_profile'] = 0

        # 6. Source freshness (10 pts)
        if source_freshness_days <= 30:
            breakdown['source_freshness'] = 10
        elif source_freshness_days <= 180:
            breakdown['source_freshness'] = 7
        else:
            breakdown['source_freshness'] = 4

        total_score = sum(breakdown.values())

        if total_score >= 90:
            classification = "HIGH_CONFIDENCE"
        elif total_score >= 75:
            classification = "STRONG"
        elif total_score >= 55:
            classification = "MODERATE"
        elif total_score >= 30:
            classification = "WEAK"
        else:
            classification = "UNCONFIRMED"

        return total_score, classification, breakdown
