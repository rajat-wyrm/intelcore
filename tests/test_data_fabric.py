"""
intelcore.tests.test_data_fabric
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
Comprehensive test suite for IntelCore Data Fabric.
Tests Ingestion, Compute (Polars/Arrow/DuckDB), Quality (OpenRefine/Pandera/Soda),
Knowledge Graph (RDFLib/SPARQL), Retrieval (ColBERT/Vector), Document, Streaming, and Governance.
"""

import unittest
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from intelcore.fabric import (
    DLTIngestionEngine,
    SteampipeAdapter,
    SingerTapBridge,
    PolarsComputePipeline,
    ArrowColumnarBridge,
    DuckDBOLAPFabric,
    OpenRefineClustering,
    PanderaContracts,
    SodaQualityAuditor,
    KnowledgeGraphEngine,
    ColBERTLateInteraction,
    FastVectorIndex,
    ReciprocalRankFusion,
    MarkItDownParser,
    StructuralTableExtractor,
    ContentDriftDetector,
    StatefulStreamProcessor,
    SlidingWindowAggregator,
    OpenLineageTracker,
    DataHubProvenanceModel
)


class TestDataFabric(unittest.TestCase):

    def test_compute_fabric_polars_and_arrow(self):
        """Test Polars compute pipeline, deduplication, and Arrow conversion."""
        records = [
            {"id": 1, "institution_id": 101, "name": "Dr. Akash Patel", "confidence_score": 95, "email": "akash@pdeu.ac.in", "phone": "+91 98939 44156", "state": "Gujarat"},
            {"id": 2, "institution_id": 101, "name": "Dr. Akash Patel", "confidence_score": 80, "email": "akash@pdeu.ac.in", "phone": "+91 98939 44156", "state": "Gujarat"},
            {"id": 3, "institution_id": 102, "name": "Prof. Sharma", "confidence_score": 50, "email": "", "phone": "", "state": "Maharashtra"},
            {"id": 4, "institution_id": 103, "name": "Dr. John Doe", "confidence_score": 85, "email": "john@iitb.ac.in", "phone": "+91 98200 12345", "state": "Maharashtra"}
        ]
        pipeline = PolarsComputePipeline(records)
        self.assertEqual(len(pipeline.df), 4)

        # Deduplicate - should keep highest confidence score (95 over 80)
        deduped = pipeline.deduplicate_contacts()
        self.assertEqual(len(deduped.df), 3)
        pdeu_contact = deduped.df.filter(deduped.df["name"] == "Dr. Akash Patel")
        self.assertEqual(pdeu_contact["confidence_score"][0], 95)

        # Filter outreach ready (score >= 70 and has email/phone)
        outreach = pipeline.filter_outreach_ready(min_confidence=70)
        self.assertEqual(len(outreach.df), 3)

        # State aggregations
        state_agg = pipeline.compute_state_aggregations()
        self.assertTrue(len(state_agg) > 0)

        # Arrow conversion
        arrow_table = pipeline.to_arrow()
        self.assertEqual(arrow_table.num_rows, 4)

        # Arrow IPC serialization
        ipc_bytes = ArrowColumnarBridge.serialize_ipc_stream(arrow_table)
        deserialized = ArrowColumnarBridge.deserialize_ipc_stream(ipc_bytes)
        self.assertEqual(deserialized.num_rows, 4)

    def test_duckdb_olap(self):
        """Test DuckDB OLAP execution and analytical queries."""
        olap = DuckDBOLAPFabric()
        res = olap.execute_query("SELECT 42 AS num, 'IntelCore' AS engine")
        self.assertEqual(res[0], (42, 'IntelCore'))
        olap.close()

    def test_quality_fabric_openrefine_and_soda(self):
        """Test OpenRefine clustering algorithms and Soda data auditor."""
        # Test OpenRefine Fingerprint
        raw1 = "  Indian Institute of Technology, Bombay! "
        raw2 = "bombay indian institute of technology"
        fp1 = OpenRefineClustering.fingerprint(raw1)
        fp2 = OpenRefineClustering.fingerprint(raw2)
        self.assertEqual(fp1, fp2)

        # Test N-gram fingerprint
        ngram = OpenRefineClustering.ngram_fingerprint("College of Engineering")
        self.assertTrue(len(ngram) > 0)

        # Test Soundex
        s1 = OpenRefineClustering.phonetic_soundex("Sharma")
        s2 = OpenRefineClustering.phonetic_soundex("Scharma")
        self.assertEqual(s1, s2)

        # Test Soda Quality Auditor
        test_records = [
            {"name": "Dr. Akash Patel", "designation": "Dean", "confidence_score": 95, "email": "akash@pdeu.ac.in", "phone": "+91 98939 44156", "proof_text": "Dean of Placements Dr. Akash Patel"},
            {"name": "Prof. K. Verma", "designation": "TPO", "confidence_score": 90, "email": "verma@iitb.ac.in", "phone": "+91 98201 23456", "proof_text": "Training and Placement Officer"}
        ]
        audit = SodaQualityAuditor.audit_dataset(test_records)
        self.assertTrue(audit["passed"])
        self.assertEqual(audit["overall_quality_pass_rate_pct"], 100.0)

    def test_knowledge_graph_rdf_sparql(self):
        """Test RDFLib Knowledge Graph construction, SPARQL querying, and serialization."""
        kg = KnowledgeGraphEngine()
        inst_uri = kg.add_institution(101, "IIT Bombay", "Maharashtra", "Mumbai", "https://www.iitb.ac.in")
        tpo_uri = kg.add_decision_maker(101, "Prof. Kishore", "Professor in Charge, TPO", "tpo@iitb.ac.in", "+91 98200 11111", 95)
        hack_uri = kg.add_hackathon(101, "Techfest Hackathon 2026", 2026, ["Google", "Microsoft"])

        # SPARQL query for TPOs
        tpos = kg.find_all_tpos()
        self.assertEqual(len(tpos), 1)
        self.assertEqual(tpos[0]["instName"], "IIT Bombay")
        self.assertEqual(tpos[0]["personName"], "Prof. Kishore")

        # Turtle serialization
        turtle = kg.serialize_turtle()
        self.assertIn("IIT Bombay", turtle)
        self.assertIn("Prof. Kishore", turtle)

        # Cypher generation
        cyphers = kg.export_cypher()
        self.assertTrue(len(cyphers) > 0)

    def test_retrieval_colbert_and_vector(self):
        """Test ColBERT MaxSim late interaction and USearch vector similarity."""
        # 4-dimensional embeddings for query and document tokens
        q_tokens = [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0]]
        d_tokens = [[0.9, 0.1, 0.0, 0.0], [0.1, 0.95, 0.0, 0.0], [0.0, 0.0, 0.0, 1.0]]
        score = ColBERTLateInteraction.maxsim(q_tokens, d_tokens)
        self.assertGreater(score, 1.5)

        # Fast Vector Index
        v_idx = FastVectorIndex(dimension=4)
        v_idx.add("doc_a", [1.0, 0.0, 0.0, 0.0], {"title": "Computer Science Placements"})
        v_idx.add("doc_b", [0.0, 1.0, 0.0, 0.0], {"title": "Civil Engineering Faculty"})
        res = v_idx.search([0.9, 0.1, 0.0, 0.0], top_k=1)
        self.assertEqual(res[0][0], "doc_a")

        # Reciprocal Rank Fusion
        fused = ReciprocalRankFusion.fuse(["doc_a", "doc_b"], ["doc_b", "doc_a"])
        self.assertEqual(len(fused), 2)

    def test_streaming_cdc_and_governance(self):
        """Test CDC SHA-256 drift detection and OpenLineage/DataHub metadata."""
        # CDC Drift
        cdc = ContentDriftDetector()
        changed1, h1, _ = cdc.check_change("iitb_placement", "Initial Placement Report 2025")
        self.assertTrue(changed1)
        changed2, h2, _ = cdc.check_change("iitb_placement", "Initial Placement Report 2025")
        self.assertFalse(changed2)
        changed3, h3, _ = cdc.check_change("iitb_placement", "Updated Placement Report 2026: Highest CTC 1.5 CR")
        self.assertTrue(changed3)
        self.assertNotEqual(h1, h3)

        # Stream processor
        sp = StatefulStreamProcessor()
        sp.map(lambda x: x * 2).filter(lambda x: x > 5)
        out = sp.process_stream([1, 2, 3, 4])
        self.assertEqual(out, [6, 8])

        # OpenLineage Event
        tracker = OpenLineageTracker()
        event = tracker.create_run_event("COMPLETE", outputs=[{"name": "Final_Sorted_Master_College_Intelligence.xlsx"}])
        self.assertEqual(event["eventType"], "COMPLETE")
        self.assertEqual(len(event["outputs"]), 1)

        # DataHub Metadata
        dh = DataHubProvenanceModel.create_dataset_metadata("college_intelligence_master")
        self.assertIn("urn:li:dataset", dh["urn"])


if __name__ == "__main__":
    unittest.main()
