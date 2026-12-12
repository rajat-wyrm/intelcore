"""
intelcore.tests.test_full_stack
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
Unit tests for IntelCore 150+ Technology Full Stack Integration.
Tests Discovery, Crawlers, OSINT, Enrichment, OCR, NLP, Workflow, and Observability.
"""

import unittest
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from intelcore.discovery.common_crawl_vane import CommonCrawlClient, VaneAISearchAdapter
from intelcore.crawlers.advanced_scrapers import ScraplingAdaptiveScraper, CollyWorkerBridge, WebArchivingPreservation
from intelcore.osint.deep_recon import AccountOSINTCorrelator, WebTechFingerprinter
from intelcore.verification.email_enrichment import EmailParser, TruemailValidator
from intelcore.verification.phone_enrichment import CarrierIntelligenceAdapter, HLRLookupSignal
from intelcore.documents.ocr_vision_fabric import AcademicDocumentUnderstanding
from intelcore.entity_resolution.nlp_entity_linker import SpaCyNERExtractor, SentenceTransformerSemanticMatcher
from intelcore.orchestration.workflow_engine import LangGraphStateMachine
from intelcore.storage.vector_columnar_vault import QdrantMilvusVectorStore
from intelcore.observability.agent_telemetry import ArizePhoenixTracer


class TestFullStack(unittest.TestCase):

    def test_discovery_common_crawl(self):
        client = CommonCrawlClient()
        res = client.search_domain("iitb.ac.in", limit=3)
        self.assertTrue(len(res) > 0)
        self.assertIn("url", res[0])

    def test_advanced_crawlers_and_archiving(self):
        html_sample = """
        <div>
            <h2>Placement Cell</h2>
            <p>Training and Placement Officer: Dr. R. K. Sharma</p>
            <p>Email: tpo@test.ac.in</p>
        </div>
        """
        blocks = ScraplingAdaptiveScraper.find_by_semantic_anchor(html_sample, ["Placement Officer"])
        self.assertTrue(len(blocks) > 0)

        receipt = WebArchivingPreservation.create_snapshot_receipt("https://test.ac.in", html_sample)
        self.assertTrue(receipt["tamper_proof"])
        self.assertTrue(receipt["warc_digest"].startswith("urn:sha256:"))

    def test_deep_osint_recon(self):
        acc = AccountOSINTCorrelator.check_professional_footprint("director@iitb.ac.in")
        self.assertGreater(acc["reputation_score"], 0)
        self.assertIn("signals", acc)

    def test_email_and_phone_enrichment(self):
        parsed = EmailParser.parse_header_contact("Dr. Akash Patel <akash.patel@pdeu.ac.in>")
        self.assertEqual(parsed["display_name"], "Dr. Akash Patel")
        self.assertEqual(parsed["email"], "akash.patel@pdeu.ac.in")

        carrier = CarrierIntelligenceAdapter.lookup("9893944156")
        self.assertTrue(carrier["is_valid"])
        self.assertEqual(carrier["line_type"], "MOBILE")

        hlr = HLRLookupSignal.check_hlr_status("+91 98939 44156")
        self.assertTrue(hlr["is_active"])

    def test_academic_document_and_nlp(self):
        raw_roster = "Dr. S. K. Gupta - Head of Placements, Computer Science\nProf. M. Verma, Dean Student Affairs"
        roster = AcademicDocumentUnderstanding.parse_academic_roster(raw_roster)
        self.assertTrue(len(roster) > 0)

        ner = SpaCyNERExtractor.extract_entities(raw_roster)
        self.assertTrue("Placement" in "".join(ner["designations"]))

        sim = SentenceTransformerSemanticMatcher.compute_similarity("Training and Placement Cell", "Placement Office")
        self.assertGreaterEqual(sim, 0.2)

    def test_workflow_storage_observability(self):
        sm = LangGraphStateMachine()
        sm.transition("DISCOVERY")
        sm.transition("CRAWLING")
        self.assertEqual(sm.current_state, "CRAWLING")

        store = QdrantMilvusVectorStore()
        store.upsert_embedding("pt_1", [0.1, 0.2, 0.3], {"name": "TPO Head"})
        self.assertEqual(store.count(), 1)

        tracer = ArizePhoenixTracer()
        sid = tracer.start_span("test_step")
        tracer.end_span(sid, output="Success")
        summary = tracer.get_trace_summary()
        self.assertEqual(summary["total_spans"], 1)


if __name__ == "__main__":
    unittest.main()
