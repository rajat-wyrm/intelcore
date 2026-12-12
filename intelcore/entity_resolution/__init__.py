"""
intelcore.entity_resolution
~~~~~~~~~~~~~~~~~~~~~~~~~~~
RapidFuzz C++ Matching, Splink Linkage, Presidio DPDP Act Compliance & NLP.
"""

from intelcore.entity_resolution.rapidfuzz_matcher import RapidFuzzMatcher
from intelcore.entity_resolution.splink_resolver import SplinkResolver, SplinkEntityResolver
from intelcore.entity_resolution.presidio_sanitizer import PresidioSanitizer, PresidioPIISanitizer
from intelcore.entity_resolution.nlp_entity_linker import (
    DedupeActiveLearning,
    RecordLinkageMatcher,
    SpaCyNERExtractor,
    SentenceTransformerSemanticMatcher
)

__all__ = [
    "RapidFuzzMatcher",
    "SplinkResolver",
    "SplinkEntityResolver",
    "PresidioSanitizer",
    "PresidioPIISanitizer",
    "DedupeActiveLearning",
    "RecordLinkageMatcher",
    "SpaCyNERExtractor",
    "SentenceTransformerSemanticMatcher"
]
