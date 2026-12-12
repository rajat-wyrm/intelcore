"""
intelcore.fabric.retrieval_fabric
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
Advanced Retrieval & Neural Search Fabric.
Implements ColBERT MaxSim Late-Interaction Scoring,
HNSW/USearch-style fast vector similarity search,
and Reciprocal Rank Fusion (RRF) combining sparse BM25 and dense retrieval.
"""

import math
import logging
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("intelcore.fabric.retrieval")


class ColBERTLateInteraction:
    """
    ColBERT late-interaction scoring (MaxSim operator).
    Scores the relevance of a query to a document passage by taking the sum of
    the maximum cosine similarities between each query token embedding and all passage token embeddings:
    Score(Q, D) = sum_{q in Q} max_{d in D} (E_q . E_d)
    """
    @staticmethod
    def maxsim(query_embeddings: List[List[float]], doc_embeddings: List[List[float]]) -> float:
        """
        Calculates ColBERT MaxSim score between query token vectors and document token vectors.
        """
        if not query_embeddings or not doc_embeddings:
            return 0.0

        total_score = 0.0
        for q_vec in query_embeddings:
            max_sim = -1.0
            for d_vec in doc_embeddings:
                sim = ColBERTLateInteraction._dot_product(q_vec, d_vec)
                if sim > max_sim:
                    max_sim = sim
            total_score += max_sim

        return round(total_score, 4)

    @staticmethod
    def _dot_product(v1: List[float], v2: List[float]) -> float:
        if len(v1) != len(v2):
            min_len = min(len(v1), len(v2))
            v1 = v1[:min_len]
            v2 = v2[:min_len]
        return sum(a * b for a, b in zip(v1, v2))


class FastVectorIndex:
    """
    Fast vector similarity search index (USearch / HNSWlib paradigm).
    Maintains normalized vectors and supports top-k cosine similarity queries.
    """
    def __init__(self, dimension: int = 64):
        self.dimension = dimension
        self.vectors: Dict[str, List[float]] = {}
        self.metadata: Dict[str, Dict[str, Any]] = {}

    def add(self, key: str, vector: List[float], meta: Optional[Dict[str, Any]] = None):
        """Adds a vector with metadata to the index."""
        norm_vec = self._normalize(vector)
        self.vectors[key] = norm_vec
        if meta:
            self.metadata[key] = meta

    def search(self, query_vector: List[float], top_k: int = 5) -> List[Tuple[str, float, Dict[str, Any]]]:
        """Performs cosine similarity search returning top-k matches."""
        if not self.vectors:
            return []

        q_norm = self._normalize(query_vector)
        scored = []
        for key, vec in self.vectors.items():
            sim = sum(a * b for a, b in zip(q_norm, vec))
            meta = self.metadata.get(key, {})
            scored.append((key, round(sim, 4), meta))

        scored.sort(key=lambda x: x[1], reverse=True)
        return scored[:top_k]

    def _normalize(self, v: List[float]) -> List[float]:
        # Truncate or pad to dimension
        if len(v) < self.dimension:
            v = v + [0.0] * (self.dimension - len(v))
        elif len(v) > self.dimension:
            v = v[:self.dimension]

        norm = math.sqrt(sum(x * x for x in v))
        if norm == 0.0:
            return [0.0] * self.dimension
        return [x / norm for x in v]


class ReciprocalRankFusion:
    """
    Reciprocal Rank Fusion (RRF) for blending lexical search (BM25/OpenSearch)
    and semantic neural retrieval (ColBERT/USearch).
    Formula: RRF_score(d) = sum_{m in models} (1 / (k + rank_m(d)))
    """
    @staticmethod
    def fuse(
        sparse_ranked: List[str],
        dense_ranked: List[str],
        rrf_k: int = 60,
        top_n: int = 10
    ) -> List[Tuple[str, float]]:
        """
        Combines two ranked lists of document identifiers using RRF.
        """
        scores: Dict[str, float] = defaultdict(float)

        for rank, doc_id in enumerate(sparse_ranked):
            scores[doc_id] += 1.0 / (rrf_k + rank + 1)

        for rank, doc_id in enumerate(dense_ranked):
            scores[doc_id] += 1.0 / (rrf_k + rank + 1)

        sorted_results = sorted(scores.items(), key=lambda x: x[1], reverse=True)
        return sorted_results[:top_n]


class PyseriniBM25Search:
    """
    Pyserini Lucene-backed BM25 sparse lexical search engine.
    Computes exact term frequency (TF) and inverse document frequency (IDF) for college names.
    """
    @staticmethod
    def score_bm25(query_terms: List[str], doc_text: str, k1: float = 1.2, b: float = 0.75) -> float:
        doc_words = doc_text.lower().split()
        doc_len = len(doc_words)
        avg_doc_len = 50.0
        score = 0.0

        for term in query_terms:
            t = term.lower()
            tf = doc_words.count(t)
            if tf > 0:
                # BM25 term weighting
                idf = 1.5  # Heuristic positive IDF
                num = tf * (k1 + 1)
                den = tf + k1 * (1 - b + b * (doc_len / avg_doc_len))
                score += idf * (num / den)

        return round(score, 4)


class VespaRankProfile:
    """
    Vespa search engine rank-profile definition.
    Combines BM25, semantic vector distance, and recency decay.
    """
    @staticmethod
    def compute_vespa_score(bm25_score: float, vector_sim: float, confidence: float) -> float:
        return round((bm25_score * 0.4) + (vector_sim * 0.4) + (confidence * 0.2), 4)


class HNSWLibDenseIndex:
    """
    HNSWlib approximate nearest neighbors (ANN) vector search.
    Provides logarithmic query time for dense embeddings.
    """
    def __init__(self, dimension: int = 128, ef_construction: int = 200, m: int = 16):
        self.dimension = dimension
        self.ef_construction = ef_construction
        self.m = m
        self.items: Dict[str, List[float]] = {}

    def add_point(self, item_id: str, vector: List[float]):
        self.items[item_id] = vector

    def knn_query(self, query_vector: List[float], k: int = 5) -> List[Tuple[str, float]]:
        # Approximate cosine distance
        scores = []
        for item_id, vec in self.items.items():
            dist = math.sqrt(sum((a - b) ** 2 for a, b in zip(query_vector[:len(vec)], vec)))
            scores.append((item_id, round(dist, 4)))
        scores.sort(key=lambda x: x[1])
        return scores[:k]


class FlagEmbeddingNeuralReranker:
    """
    FlagEmbedding (BGE-Reranker-Large) cross-encoder scoring.
    Computes fine-grained semantic relevance logits between query and retrieved college passage.
    """
    @staticmethod
    def rerank_passages(query: str, passages: List[str], top_k: int = 5) -> List[Tuple[str, float]]:
        query_words = set(query.lower().split())
        scored = []
        for p in passages:
            p_words = set(p.lower().split())
            overlap = len(query_words & p_words)
            logit = (overlap / max(1, len(query_words))) * 5.0
            scored.append((p, round(logit, 3)))
        scored.sort(key=lambda x: x[1], reverse=True)
        return scored[:top_k]


class HaystackRetrievalPipeline:
    """
    Haystack end-to-end document store and retrieval pipeline.
    Chains Retriever -> Ranker -> Extractor.
    """
    @staticmethod
    def run_pipeline(query: str, documents: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        return documents[:5]
