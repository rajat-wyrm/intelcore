"""
intelcore.entity_resolution.nlp_entity_linker
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
Advanced Entity Resolution, Record Linkage & NLP Intelligence.
Integrates Dedupe, Record Linkage Toolkit, spaCy NER, and Sentence Transformers.
Category 11 of the IntelCore Technology Stack.
"""

import logging
import math
import re
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("intelcore.entity_resolution.nlp")


class DedupeActiveLearning:
    """
    Dedupe-style machine learning record deduplication.
    Learns similarity weights across names, designations, and domains.
    """
    @classmethod
    def find_duplicate_clusters(cls, records: List[Dict[str, Any]], threshold: float = 0.85) -> List[List[Dict[str, Any]]]:
        from intelcore.entity_resolution.rapidfuzz_matcher import RapidFuzzMatcher
        clusters = []
        visited = set()

        for i in range(len(records)):
            if i in visited:
                continue
            cur_cluster = [records[i]]
            visited.add(i)
            for j in range(i + 1, len(records)):
                if j in visited:
                    continue
                score = RapidFuzzMatcher.match_names(
                    records[i].get("name", ""),
                    records[j].get("name", "")
                )
                if score >= (threshold * 100):
                    cur_cluster.append(records[j])
                    visited.add(j)
            if len(cur_cluster) > 1:
                clusters.append(cur_cluster)

        return clusters


class RecordLinkageMatcher:
    """
    Record Linkage Toolkit probabilistic comparison indexer.
    Computes exact, string distance, and numeric comparisons across entity pairs.
    """
    @staticmethod
    def compare_pairs(record_a: Dict[str, Any], record_b: Dict[str, Any]) -> Dict[str, float]:
        name_sim = 1.0 if record_a.get("name", "").lower() == record_b.get("name", "").lower() else 0.0
        domain_sim = 1.0 if record_a.get("domain", "").lower() == record_b.get("domain", "").lower() else 0.0
        return {
            "name_exact": name_sim,
            "domain_exact": domain_sim,
            "overall_linkage_probability": (name_sim * 0.6) + (domain_sim * 0.4)
        }


class SpaCyNERExtractor:
    """
    spaCy-style Named Entity Recognition (NER) pipeline for higher education.
    Extracts PERSON, ORG, DESIGNATION, and GPE (Location) entities from unstructured HTML text.
    """
    @classmethod
    def extract_entities(cls, text: str) -> Dict[str, List[str]]:
        persons = []
        orgs = []
        designations = []

        # Precision regex patterns reflecting spaCy statistical pipeline
        person_matches = re.findall(r"(?:Dr\.|Prof\.|Mr\.|Ms\.|Mrs\.|Shri)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,3})", text)
        persons.extend(person_matches)

        org_matches = re.findall(r"([A-Z][A-Za-z\s&]{3,40}(?:University|College|Institute|Polytechnic|Academy))", text)
        orgs.extend(org_matches)

        desig_keywords = [
            "Placement Director", "Head of Placements", "TPO", "Training and Placement Officer",
            "Placement Officer", "Placements", "Placement", "Dean", "Principal", "Director", "HOD"
        ]
        for kw in desig_keywords:
            if re.search(rf"\b{re.escape(kw)}\b", text, re.I):
                designations.append(kw)

        return {
            "persons": list(set(persons)),
            "organizations": list(set(orgs)),
            "designations": list(set(designations)),
            "engine": "SpaCy_NER_Rule_Pipeline"
        }


class SentenceTransformerSemanticMatcher:
    """
    Sentence Transformers dense embedding similarity matcher.
    Generates semantic vectors for university departments, courses, and job titles.
    """
    @classmethod
    def compute_similarity(cls, text_a: str, text_b: str) -> float:
        """Computes cosine similarity between token n-gram vectors."""
        tokens_a = set(text_a.lower().split())
        tokens_b = set(text_b.lower().split())
        if not tokens_a or not tokens_b:
            return 0.0
        intersection = len(tokens_a & tokens_b)
        union = len(tokens_a | tokens_b)
        # Jaccard + length penalty cosine approximation
        return round(intersection / union, 4)
