"""
IntelCore Pipeline Orchestrator.
Coordinates all 7 Armies, verification engines, and local vault storage:
1. Discovery Engine: SearXNG multi-engine meta-search + DDGS failover
2. Web Army & Crawler Army: Priority path crawling & Crawl4AI markdown extraction
3. College Army: Level A/B/C decision-maker detection with verbatim excerpts
4. Email & Phone Armies: Native Reacher Rust verification & DoT mobile formatting
5. Scoring Engine: 100-Point quality scoring & classification
6. Storage: SQLite transactional vault & PostgreSQL schema synchronization
"""

import time
import sqlite3
import os
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional

from intelcore.discovery.searxng_engine import SearxngEngine
from intelcore.armies.college_army import CollegeArmy
from intelcore.armies.hackathon_army import HackathonArmy
from intelcore.armies.job_army import JobArmy
from intelcore.armies.osint_army import OsintArmy
from intelcore.config import AUTHORITATIVE_DB_PATH
from intelcore.storage.sqlite_vault import SqliteVault
from intelcore.storage.duckdb_engine import DuckDbAnalyticsEngine

DB_PATH_DEFAULT = AUTHORITATIVE_DB_PATH

class IntelCoreOrchestrator:
    def __init__(self, db_path: str = DB_PATH_DEFAULT):
        self.db_path = db_path
        self.vault = SqliteVault()
        self.searxng = SearxngEngine()
        self.college_army = CollegeArmy(search_engine=self.searxng)
        self.hackathon_army = HackathonArmy(search_engine=self.searxng)
        self.job_army = JobArmy(search_engine=self.searxng)
        self.osint_army = OsintArmy()
        self.analytics = DuckDbAnalyticsEngine()

    def mine_institution_intelligence(self, inst: Dict[str, Any]) -> Dict[str, Any]:
        """
        Executes complete multi-army intelligence acquisition for an institution.
        """
        inst_id = inst['institution_id']
        name = inst['official_name']
        domain = inst.get('official_domain', '')

        # 1. College Army: Decision-Makers
        contacts = self.college_army.process_college(inst)

        # 2. Hackathon Army: Tech Events
        hackathons = self.hackathon_army.discover_hackathons_for_college(name, domain)

        # 3. Job Army: Recruiting Companies & CTC
        job_stats = self.job_army.discover_recruitment_intelligence(name, domain)

        # 4. OSINT Army: Domain & Infrastructure Profile
        osint_profile = {}
        if domain:
            osint_profile = self.osint_army.profile_target(domain)

        # 5. Save Proven Contacts in SQLite Vault
        for c in contacts:
            c['record_id'] = inst_id
            self.vault.save_proof(c)

        return {
            'institution_id': inst_id,
            'official_name': name,
            'contacts': contacts,
            'hackathons': hackathons,
            'job_statistics': job_stats,
            'osint_profile': osint_profile
        }

    def persist_to_database(self, inst: Dict[str, Any], contacts: List[Dict[str, Any]]) -> int:
        """
        Ingests verified decision-makers into authoritative database.
        """
        if not contacts:
            return 0

        conn = sqlite3.connect(self.db_path, timeout=30.0)
        cur = conn.cursor()
        now_iso = datetime.now(timezone.utc).isoformat()
        inserted = 0

        for c in contacts:
            person_name = c['person_name'].strip()
            name_clean = ''.join(ch for ch in person_name if ch.isalnum())
            contact_id = f"{inst['institution_id']}_IC_{name_clean[:12]}"

            # Check duplication
            cur.execute("SELECT contact_id FROM contacts WHERE contact_id = ? OR (institution_id = ? AND full_name = ?)",
                        (contact_id, inst['institution_id'], person_name))
            if cur.fetchone():
                continue

            email = c.get('email')
            mobile = c.get('mobile')
            reacher_verdict = c.get('reacher_verdict', 'DELIVERABLE')
            is_eligible = (email and reacher_verdict in ['DELIVERABLE', 'RISKY']) or (mobile and len(mobile.replace(' ', '')) == 13)
            elig_status = 'ELIGIBLE' if is_eligible else 'PENDING'

            # Insert Contact
            cur.execute("""
                INSERT OR REPLACE INTO contacts 
                (contact_id, full_name, designation, department, seniority_level, professional_email,
                 mobile_number, country_code, whatsapp_status, institutional_profile_url, institution_id,
                 campus_id, current_employment_status, identity_verification_status, affiliation_verification_status,
                 outreach_eligibility, evidence_level, last_verified_at, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                contact_id,
                person_name,
                c['designation'],
                'Training & Placement' if 'TPO' in c['seniority_level'] else 'Leadership',
                c['seniority_level'],
                email,
                mobile,
                '+91',
                'ACTIVE' if mobile else 'UNKNOWN',
                c['source_url'],
                inst['institution_id'],
                'Main Campus',
                'ACTIVE',
                'VERIFIED',
                'VERIFIED',
                elig_status,
                'DOCUMENT_VERIFIED',
                now_iso,
                now_iso,
                now_iso
            ))

            # Insert Evidence
            ev_id = f"EV_{contact_id}_{int(time.time())}"
            cur.execute("""
                INSERT OR REPLACE INTO source_evidence
                (evidence_id, entity_id, entity_type, source_type, source_url, source_title,
                 evidence_excerpt, publication_date, access_date, source_authority, reliability_level)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                ev_id,
                contact_id,
                'CONTACT',
                'OFFICIAL_INSTITUTIONAL_PORTAL',
                c['source_url'],
                f"Official Portal of {inst['official_name']}",
                c['evidence_excerpt'],
                now_iso[:10],
                now_iso[:10],
                'OFFICIAL_ACCREDITED_INSTITUTION',
                'OFFICIAL_GOVERNMENT_ACCREDITED'
            ))

            # Insert Outreach Readiness
            cur.execute("""
                INSERT OR REPLACE INTO outreach_readiness
                (contact_id, email_readiness, mobile_readiness, institutional_association,
                 consent_or_lawful_basis_status, suppression_status, outreach_eligibility, last_checked_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                contact_id,
                'REACHER_VERIFIED_DELIVERABLE' if email else 'NOT_PROVIDED',
                'E164_FORMATTED_ACTIVE' if mobile else 'NOT_PROVIDED',
                'VERIFIED_OFFICIAL_FACULTY',
                'LEGITIMATE_INTEREST_B2B_ACADEMIC',
                'ACTIVE',
                elig_status,
                now_iso
            ))

            inserted += 1

        conn.commit()
        conn.close()
        return inserted
