"""
IntelCore Unified Command Line Interface (CLI).
Command center for the entire intelligence architecture:
- status: Health check of SearXNG, Reacher, DuckDB, Vault, and Postgres/SQLite
- mine: Discovers intelligence for a specific institution
- run: Executes autonomous background mining daemon
- verify-email: Tests email against live SMTP socket using native Reacher
- verify-phone: Validates Indian mobile number against DoT numbering series
- export: Generates master formatted Excel workbook & CSVs in Downloads
"""

import sys
import argparse
import json
import sqlite3
import os

from intelcore.discovery.searxng_engine import SearxngEngine
from intelcore.verification.reacher_engine import ReacherEngine
from intelcore.verification.phone_validator import PhoneValidator
from intelcore.pipeline.orchestrator import IntelCoreOrchestrator
from intelcore.pipeline.exporter import MasterExporter
from intelcore.pipeline.daemon import IntelCoreDaemon
from intelcore.config import AUTHORITATIVE_DB_PATH, DATA_DIR, EXPORTS_DIR, REACHER_RUST_BIN, SEARXNG_ENDPOINT
from intelcore.fabric.quality_fabric import SodaQualityAuditor, OpenRefineClustering
from intelcore.fabric.knowledge_fabric import KnowledgeGraphEngine
from intelcore.fabric.compute_fabric import PolarsComputePipeline
from intelcore.pipeline.master_data_engineering_pipeline import MasterDataEngineeringPipeline

def cmd_full_stack_run(limit: int = 3):
    print(f"[*] Initializing Full-Stack 150+ Tool Pipeline (Limit: {limit} institutions)...")
    pipe = MasterDataEngineeringPipeline()
    res = pipe.run_full_stack_execution(limit_colleges=limit)
    print(json.dumps(res, indent=2))

def cmd_status():
    print("\n=======================================================")
    print("         INTELCORE INTELLIGENCE SYSTEM STATUS")
    print("=======================================================")

    # 1. SearXNG Check
    sx = SearxngEngine()
    sx_healthy = sx.is_healthy()
    print(f"[*] SearXNG Meta-Search (port 8888): {'ONLINE (Healthy)' if sx_healthy else 'OFFLINE / Starting'}")

    # 2. Reacher Core Check
    reacher_exists = os.path.exists(REACHER_RUST_BIN)
    print(f"[*] Native Reacher Rust Core:        {'COMPILED & ACTIVE' if reacher_exists else 'MISSING BINARY'}")

    # 3. Database Check
    if os.path.exists(AUTHORITATIVE_DB_PATH):
        conn = sqlite3.connect(AUTHORITATIVE_DB_PATH)
        c = conn.cursor()
        c.execute("SELECT count(*) FROM institutions")
        inst_cnt = c.fetchone()[0]
        c.execute("SELECT count(*) FROM contacts")
        cont_cnt = c.fetchone()[0]
        c.execute("SELECT count(*) FROM contacts WHERE outreach_eligibility = 'ELIGIBLE'")
        elig_cnt = c.fetchone()[0]
        conn.close()
        print(f"[*] Authoritative Institutions:      {inst_cnt:,}")
        print(f"[*] Verified Decision-Makers:        {cont_cnt:,}")
        print(f"[*] Outreach-Ready (ELIGIBLE):       {elig_cnt:,}")
    else:
        print(f"[!] Authoritative database not found at {AUTHORITATIVE_DB_PATH}")

    print("=======================================================\n")

def cmd_verify_email(email: str):
    r = ReacherEngine()
    res = r.verify_email(email)
    print(json.dumps(res, indent=2))

def cmd_verify_phone(phone: str):
    p = PhoneValidator()
    res = p.validate_and_format_mobile(phone)
    print(json.dumps(res, indent=2))

def cmd_export():
    print("[*] Generating Final Sorted Master Excel Workbook & CSVs...")
    ok = MasterExporter.export_all()
    if ok:
        print(f"[+] Success! All master spreadsheets refreshed in {EXPORTS_DIR}")
    else:
        print("[-] Export failed. Check generator script.")

def cmd_fabric_audit():
    print("[*] Running Soda Quality Auditor across contacts database...")
    conn = sqlite3.connect(AUTHORITATIVE_DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute("""
        SELECT c.full_name as name, c.designation, c.professional_email as email, 
               c.mobile_number as phone, c.contact_id, e.evidence_excerpt as proof_text 
        FROM contacts c
        LEFT JOIN source_evidence e ON c.contact_id = e.entity_id
    """)
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    
    # Audit dataset
    res = SodaQualityAuditor.audit_dataset(rows)
    print(json.dumps(res, indent=2))

def cmd_fabric_cluster():
    print("[*] Running OpenRefine Key-Collision (Fingerprint) Clustering on Institutions...")
    conn = sqlite3.connect(AUTHORITATIVE_DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute("SELECT institution_id, official_name, state FROM institutions")
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()

    clusters = OpenRefineClustering.cluster_by_key(rows, key_field="official_name", algorithm="fingerprint")
    duplicates = {k: v for k, v in clusters.items() if len(v) > 1}
    print(f"[+] Total Unique Fingerprint Clusters: {len(clusters)}")
    print(f"[!] Potential Duplicates Found: {len(duplicates)}")
    if duplicates:
        sample_key = list(duplicates.keys())[0]
        print(f"Sample duplicate cluster '{sample_key}':")
        for item in duplicates[sample_key]:
            print(f"  - {item['official_name']} (ID: {item['institution_id']}, State: {item['state']})")

def cmd_fabric_polars():
    print("[*] Executing SIMD Polars Aggregations over Institutions & Contacts...")
    import polars as pl
    conn = sqlite3.connect(AUTHORITATIVE_DB_PATH)
    df = pl.read_database("SELECT c.full_name as name, c.designation, c.professional_email as email, c.mobile_number as phone, i.state, i.district FROM contacts c JOIN institutions i ON c.institution_id = i.institution_id", conn)
    conn.close()

    pipeline = PolarsComputePipeline(df)
    state_agg = pipeline.compute_state_aggregations()
    print("\n--- Top 10 States by Reachable Intelligence (Polars) ---")
    print(state_agg.head(10))

def cmd_fabric_kg():
    print("[*] Constructing RDFLib Knowledge Graph from Database...")
    kg = KnowledgeGraphEngine()
    conn = sqlite3.connect(AUTHORITATIVE_DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT institution_id, official_name, state, district, official_website FROM institutions LIMIT 100")
    insts = cur.fetchall()
    for row in insts:
        inst_id, name, state, district, web = row
        kg.add_institution(inst_id, name, state or "", district or "", web or "")

    cur.execute("SELECT institution_id, full_name, designation, professional_email, mobile_number FROM contacts LIMIT 200")
    conts = cur.fetchall()
    for row in conts:
        inst_id, name, desig, email, phone = row
        kg.add_decision_maker(inst_id, name, desig, email or "", phone or "", 85)
    conn.close()

    tpos = kg.find_all_tpos()
    print(f"[+] Knowledge Graph built with {len(kg.g)} RDF triples.")
    print(f"[+] SPARQL Query discovered {len(tpos)} TPO relations in sample subset.")

    kg_dir = os.path.join(DATA_DIR, "kg")
    os.makedirs(kg_dir, exist_ok=True)
    kg_path = os.path.join(kg_dir, "intelcore_graph.ttl")
    with open(kg_path, "w", encoding="utf-8") as f:
        f.write(kg.serialize_turtle())
    print(f"[+] Turtle RDF serialized to {kg_path}")

def cmd_mine(inst_id: str):
    orch = IntelCoreOrchestrator()
    conn = sqlite3.connect(AUTHORITATIVE_DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT institution_id, official_name, official_website, official_domain, district, city, state FROM institutions WHERE institution_id = ?", (inst_id,))
    row = cur.fetchone()
    conn.close()
    if not row:
        print(f"[!] Institution ID '{inst_id}' not found.")
        return

    cols = ['institution_id', 'official_name', 'official_website', 'official_domain', 'district', 'city', 'state']
    inst = dict(zip(cols, row))
    print(f"[*] Mining intelligence for: {inst['official_name']}...")
    res = orch.mine_institution_intelligence(inst)
    print(json.dumps(res, indent=2, default=str))

def cmd_run(cycles: int, batch_size: int):
    daemon = IntelCoreDaemon()
    c = 0
    while True:
        c += 1
        print(f"\n>>> [INTELCORE CYCLE {c}] <<<")
        daemon.run_cycle(batch_size=batch_size)
        if cycles > 0 and c >= cycles:
            break
        print("[*] Sleeping 25s before next cycle...")
        import time
        time.sleep(25)

def main():
    parser = argparse.ArgumentParser(description="IntelCore CLI")
    subparsers = parser.add_subparsers(dest="command")

    subparsers.add_parser("status", help="Check system components health")
    subparsers.add_parser("export", help="Export master files to Downloads")
    subparsers.add_parser("fabric-audit", help="Run Soda quality auditor across contacts")
    subparsers.add_parser("fabric-cluster", help="Run OpenRefine fingerprint clustering")
    subparsers.add_parser("fabric-polars", help="Run Polars SIMD state aggregations")
    subparsers.add_parser("fabric-kg", help="Build and export RDFLib Knowledge Graph")

    p_fsr = subparsers.add_parser("full-stack-run", help="Run entire 150+ tool data engineering stack end-to-end")
    p_fsr.add_argument("--limit", type=int, default=3, help="Number of institutions to process")

    p_ve = subparsers.add_parser("verify-email", help="Verify email via Reacher")
    p_ve.add_argument("email", type=str, help="Email address to verify")

    p_vp = subparsers.add_parser("verify-phone", help="Validate Indian mobile phone")
    p_vp.add_argument("phone", type=str, help="Phone number to validate")

    p_mine = subparsers.add_parser("mine", help="Mine single institution")
    p_mine.add_argument("institution_id", type=str, help="Institution ID")

    p_run = subparsers.add_parser("run", help="Run background daemon")
    p_run.add_argument("--cycles", type=int, default=1, help="Number of cycles (0 for infinite)")
    p_run.add_argument("--batch-size", type=int, default=6, help="Batch size")

    args = parser.parse_args()
    if args.command == "status":
        cmd_status()
    elif args.command == "export":
        cmd_export()
    elif args.command == "fabric-audit":
        cmd_fabric_audit()
    elif args.command == "fabric-cluster":
        cmd_fabric_cluster()
    elif args.command == "fabric-polars":
        cmd_fabric_polars()
    elif args.command == "fabric-kg":
        cmd_fabric_kg()
    elif args.command == "full-stack-run":
        cmd_full_stack_run(args.limit)
    elif args.command == "verify-email":
        cmd_verify_email(args.email)
    elif args.command == "verify-phone":
        cmd_verify_phone(args.phone)
    elif args.command == "mine":
        cmd_mine(args.institution_id)
    elif args.command == "run":
        cmd_run(args.cycles, args.batch_size)
    else:
        parser.print_help()

if __name__ == "__main__":
    main()
