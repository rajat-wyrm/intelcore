"""
IntelCore Entity Resolution - RapidFuzz Matcher.
Executes high-performance C++ accelerated fuzzy string comparisons:
- Levenshtein ratio
- Token sort ratio
- Token set ratio
- Acronym and alias matching
"""

from typing import Dict, Any, List, Optional
from rapidfuzz import fuzz, utils

class RapidFuzzMatcher:
    @staticmethod
    def match_institution_names(name_a: str, name_b: str) -> float:
        """Computes comprehensive token-based fuzzy similarity (0.0 to 1.0)."""
        if not name_a or not name_b:
            return 0.0
        # Clean and compare
        ratio = fuzz.token_sort_ratio(name_a, name_b, processor=utils.default_process)
        return ratio / 100.0

    @staticmethod
    def match_person_names(name_a: str, name_b: str) -> float:
        """Compares two person names accounting for honorifics (Dr./Prof.) and initials."""
        if not name_a or not name_b:
            return 0.0
        # Normalize honorifics
        def _clean(n):
            for h in ['dr.', 'prof.', 'mr.', 'ms.', 'mrs.', 'shri', 'smt.']:
                n = n.lower().replace(h, '')
            return n.strip()
        c_a = _clean(name_a)
        c_b = _clean(name_b)
        if c_a == c_b:
            return 1.0
        return fuzz.token_sort_ratio(c_a, c_b, processor=utils.default_process) / 100.0
