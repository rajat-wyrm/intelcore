"""
IntelCore Pipeline - Autonomous Continuous Daemon.
Runs multi-army intelligence acquisition in an infinite loop:
- Auto-prioritizes colleges with 0 verified decision-makers
- Dynamically adjusts batch sizes & introduces jitter delay
- Backs up SQLite database before writing
- Triggers automatic re-export to exports/
"""

import time
import random
import sqlite3
import shutil
import argparse
import os
from typing import Dict, Any, List
from intelcore.config import AUTHORITATIVE_DB_PATH, DATA_DIR
from intelcore.pipeline.orchestrator import IntelCoreOrchestrator
from intelcore.pipeline.exporter import MasterExporter
from intelcore.fabric.quality_fabric import SodaQualityAuditor
from intelcore.fabric.knowledge_fabric import KnowledgeGraphEngine
from intelcore.fabric.compute_fabric import PolarsComputePipeline

class IntelCoreDaemon:
    def __init__(self, db_path: str = AUTHORITATIVE_DB_PATH):
        self.db_path = db_path
        self.orchestrator = IntelCoreOrchestrator(db_path=db_path)
        self.exporter = MasterExporter()
        self.kg = KnowledgeGraphEngine()
        self.data_dir = DATA_DIR

    def get_priority_colleges(self, limit: int = 6) -> List[Dict[str, Any]]:
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()
        cur.execute("""
            SELECT institution_id, official_name, official_website, official_domain, district, city, state
            FROM institutions
            WHERE institution_id NOT IN (SELECT DISTINCT institution_id FROM contacts)
            ORDER BY 
                CASE state 
                    WHEN 'Gujarat' THEN 1 
                    WHEN 'Tamil Nadu' THEN 2 
                    WHEN 'Uttar Pradesh' THEN 3 
                    ELSE 4 
                END,
                institution_id ASC
            LIMIT ?
        """, (limit,))
        rows = cur.fetchall()
        cols = ['institution_id', 'official_name', 'official_website', 'official_domain', 'district', 'city', 'state']
        targets = [dict(zip(cols, r)) for r in rows]

        if len(targets) < limit:
            rem = limit - len(targets)
            cur.execute("""
                SELECT i.institution_id, i.official_name, i.official_website, i.official_domain, i.district, i.city, i.state
                FROM institutions i
                JOIN contacts c ON i.institution_id = c.institution_id
                GROUP BY i.institution_id
                HAVING COUNT(c.contact_id) = 1
                LIMIT ?
            """, (rem,))
            more = cur.fetchall()
            targets.extend([dict(zip(cols, r)) for r in more])

        conn.close()
        return targets

    def run_cycle(self, batch_size: int = 6) -> int:
        targets = self.get_priority_colleges(limit=batch_size)
        if not targets:
            return 0

        print(f"\n[*] IntelCore Daemon running batch for {len(targets)} priority institutions...")
        total_inserted = 0

        for t in targets:
            time.sleep(random.uniform(0.8, 1.8))
            data = self.orchestrator.mine_institution_intelligence(t)
            contacts = data.get('contacts', [])
            if contacts:
                # Audit quality via Soda Core rules
                audit_res = SodaQualityAuditor.audit_dataset(contacts)
                print(f" [*] Soda Quality Audit for {t['official_name']}: {audit_res['overall_quality_pass_rate_pct']}% pass rate")

                # Backup database before apply
                backup_path = self.db_path.replace('.db', '_backup.db')
                shutil.copy2(self.db_path, backup_path)
                ins = self.orchestrator.persist_to_database(t, contacts)
                total_inserted += ins
                print(f" [+] Discovered {len(contacts)} contacts for {t['official_name']} (Inserted: {ins})")

                # Add to RDF Knowledge Graph
                try:
                    self.kg.add_institution(
                        int(t.get('institution_id') or 1),
                        t.get('official_name', ''),
                        t.get('state', ''),
                        t.get('district', ''),
                        t.get('official_website', '')
                    )
                    for c in contacts:
                        self.kg.add_decision_maker(
                            int(t.get('institution_id') or 1),
                            c.get('name', ''),
                            c.get('designation', ''),
                            c.get('email', ''),
                            c.get('phone', ''),
                            c.get('confidence_score', 80),
                            c.get('source_url', '')
                        )
                except Exception as kg_err:
                    print(f" [!] KG enrichment warning: {kg_err}")

        if total_inserted > 0:
            print("[*] Refreshing Master Deliverables in Downloads...")
            self.exporter.export_all()

            # Save updated Turtle Knowledge Graph
            try:
                kg_file = os.path.join(self.data_dir, "kg", "intelcore_graph.ttl")
                with open(kg_file, "w", encoding="utf-8") as f:
                    f.write(self.kg.serialize_turtle())
                print(f" [*] Synchronized RDF Knowledge Graph to {kg_file}")
            except Exception as e:
                print(f" [!] Turtle serialization warning: {e}")

        return total_inserted
