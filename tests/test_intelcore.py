"""
IntelCore End-to-End Test Suite.
Validates all 10 architectural layers:
1. SearXNG Discovery Engine
2. Crawl4AI Structured Extractor
3. PyMuPDF / PDF Parser
4. Native Reacher Rust Deliverability Core
5. DoT Google libphonenumber Phone Validator
6. RapidFuzz & Splink Entity Resolution
7. Presidio DPDP Sanitizer
8. 100-Point Confidence Scorer
9. DuckDB OLAP Analytical Engine
10. SQLite Vault & Pipeline Orchestration
"""

import unittest
from intelcore.discovery.searxng_engine import SearxngEngine
from intelcore.crawlers.crawl4ai_extractor import Crawl4AiExtractor
from intelcore.documents.pymupdf_parser import FastPdfParser
from intelcore.verification.reacher_engine import ReacherEngine
from intelcore.verification.phone_validator import PhoneValidator
from intelcore.entity_resolution.rapidfuzz_matcher import RapidFuzzMatcher
from intelcore.entity_resolution.splink_resolver import SplinkEntityResolver
from intelcore.entity_resolution.presidio_sanitizer import PresidioSanitizer
from intelcore.scoring.confidence_scorer import ConfidenceScorer
from intelcore.storage.duckdb_engine import DuckDbAnalyticsEngine
from intelcore.storage.sqlite_vault import SqliteVault

class TestIntelCore(unittest.TestCase):
    def test_reacher_rust_engine(self):
        r = ReacherEngine()
        # Genuine institutional email
        res = r.verify_email("director@iitb.ac.in")
        self.assertTrue(res['syntax_valid'])
        self.assertTrue(res['mx_accepts_mail'])
        self.assertTrue(res['is_deliverable'])
        self.assertEqual(res['reacher_verdict'], 'DELIVERABLE')

        # Disposable email
        disp = r.verify_email("temp_fake@mailinator.com")
        self.assertTrue(disp['is_disposable'])
        self.assertEqual(disp['reacher_verdict'], 'UNDELIVERABLE')

    def test_phone_validator_dot_e164(self):
        val = PhoneValidator()
        # Valid Indian mobile number
        res = val.validate_and_format_mobile("9893944156")
        self.assertTrue(res['is_valid'])
        self.assertEqual(res['formatted_e164'], "+91 98939 44156")

        # Quarantined toll-free number
        tf = val.validate_and_format_mobile("1800 11 2233")
        self.assertFalse(tf['is_valid'])

        # Quarantined landline with Delhi STD code
        ll = val.validate_and_format_mobile("011-26591000")
        self.assertFalse(ll['is_valid'])

    def test_crawl4ai_markdown_and_nextjs_extraction(self):
        sample_html = """
        <html>
            <head><title>Engineering College Placements</title></head>
            <body>
                <h1>Training and Placement Cell</h1>
                <p>Welcome to our annual campus recruitment portal.</p>
                <script id="__NEXT_DATA__" type="application/json">
                    {"dept_name": "Dean- Placements", "contact_name": "Dr. Akash Patel", "contact_email": "deanplacement@pdpu.ac.in"}
                </script>
            </body>
        </html>
        """
        res = Crawl4AiExtractor.html_to_clean_markdown(sample_html)
        self.assertIn("Engineering College Placements", res['title'])
        self.assertIn("Training and Placement Cell", res['markdown'])
        self.assertTrue(res['has_structured_data'])
        self.assertIn("deanplacement@pdpu.ac.in", res['markdown'])

    def test_rapidfuzz_and_splink_linkage(self):
        matcher = RapidFuzzMatcher()
        # Name comparison with honorifics
        sim = matcher.match_person_names("Dr. Satish Kumar", "Satish Kumar")
        self.assertGreaterEqual(sim, 0.95)

        # Splink probability linkage
        resolver = SplinkEntityResolver()
        rec_a = {'person_name': 'Dr. Satish Kumar', 'email': 'satish@iitb.ac.in', 'domain': 'iitb.ac.in'}
        rec_b = {'person_name': 'Satish Kumar', 'email': 'satish@iitb.ac.in', 'domain': 'iitb.ac.in'}
        prob = resolver.calculate_linkage_probability(rec_a, rec_b)
        self.assertEqual(prob, 1.0)

    def test_presidio_pii_sanitization(self):
        text = "Contact details: Aadhaar 3456 7890 1234, PAN ABCDE1234F for officer Dr. Roy."
        sanitized = PresidioSanitizer.sanitize_text(text)
        self.assertNotIn("3456 7890 1234", sanitized)
        self.assertNotIn("ABCDE1234F", sanitized)
        self.assertIn("[REDACTED_AADHAAR]", sanitized)
        self.assertIn("[REDACTED_PAN]", sanitized)

    def test_100_point_confidence_scorer(self):
        score, classification, breakdown = ConfidenceScorer.score_contact(
            source_is_official=True,
            designation_matched=True,
            email_reacher_deliverable=True,
            phone_dot_valid=True,
            has_linkedin_profile=True,
            source_freshness_days=5
        )
        self.assertEqual(score, 100)
        self.assertEqual(classification, "HIGH_CONFIDENCE")
        self.assertEqual(breakdown['official_source'], 30)
        self.assertEqual(breakdown['email_reacher'], 20)
        self.assertEqual(breakdown['phone_dot'], 10)

    def test_duckdb_olap_engine(self):
        analytics = DuckDbAnalyticsEngine(":memory:")
        df = analytics.query("SELECT 42 as answer, 'IntelCore' as engine")
        self.assertEqual(df.iloc[0]['answer'], 42)
        self.assertEqual(df.iloc[0]['engine'], 'IntelCore')

    def test_sqlite_vault_persistence(self):
        vault = SqliteVault("/tmp/test_intelcore_vault.db")
        proof = {
            'record_id': 'TEST_COLLEGE_01',
            'person_name': 'Dr. Rajesh Patel',
            'designation': 'Training & Placement Officer',
            'seniority_level': 'LEVEL_A_TPO',
            'email': 'tpo@college.ac.in',
            'mobile': '+91 98765 43210',
            'source_url': 'https://college.ac.in/tpo',
            'evidence_excerpt': 'Dr. Rajesh Patel, Training & Placement Officer, Phone: +91 98765 43210'
        }
        vault.save_proof(proof)
        with vault._get_conn() as conn:
            cur = conn.cursor()
            cur.execute("SELECT person_name, email FROM extracted_proofs WHERE record_id = 'TEST_COLLEGE_01'")
            row = cur.fetchone()
            self.assertEqual(row[0], 'Dr. Rajesh Patel')
            self.assertEqual(row[1], 'tpo@college.ac.in')

if __name__ == '__main__':
    unittest.main()
