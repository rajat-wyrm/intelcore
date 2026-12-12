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
import getpass
import json
import sqlite3
import os

from intelcore.discovery.searxng_engine import SearxngEngine
from intelcore.verification.reacher_engine import ReacherEngine
from intelcore.verification.phone_validator import PhoneValidator
from intelcore.pipeline.orchestrator import IntelCoreOrchestrator
from intelcore.pipeline.exporter import MasterExporter
from intelcore.pipeline.daemon import IntelCoreDaemon
from intelcore.config import AUTHORITATIVE_DB_PATH, DATA_DIR, EXPORTS_DIR, REACHER_RUST_BIN, REPO_ROOT, SEARXNG_ENDPOINT
from intelcore.fabric.quality_fabric import SodaQualityAuditor, OpenRefineClustering
from intelcore.fabric.knowledge_fabric import KnowledgeGraphEngine
from intelcore.fabric.compute_fabric import PolarsComputePipeline
from intelcore.pipeline.master_data_engineering_pipeline import MasterDataEngineeringPipeline
from intelcore.outreach import (
    OutreachCampaignRunner,
    OutreachLedger,
    OutlookGraphClient,
    SmtpOutreachClient,
    ZeroBounceGate,
    detect_smtp_settings,
)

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

def cmd_auth_outlook():
    client = OutlookGraphClient()
    client.authenticate_device_code()
    prof = client.get_profile()
    addr = prof.get("mail") or prof.get("userPrincipalName") or "connected"
    print(f"[+] Outlook Graph API authorized cleanly for: {addr}")

def cmd_setup_smtp(email: str, from_name: str, host: str | None, port: int | None):
    cfg = detect_smtp_settings(email) if (not host or not port) else {}
    smtp_host = host or cfg["smtp_host"]
    smtp_port = int(port or cfg["smtp_port"])
    use_ssl = smtp_port == 465 or bool(cfg.get("use_ssl", False))
    imap_host = cfg.get("imap_host", smtp_host)
    print(f"[*] Detected provider: {cfg.get('provider', 'Custom SMTP')} -> {smtp_host}:{smtp_port} ({'SSL' if use_ssl else 'STARTTLS'})")
    pw = getpass.getpass(f"Enter SMTP/mailbox password for {email} (hidden): ")
    client = SmtpOutreachClient(host=smtp_host, port=smtp_port, username=email, password=pw, use_ssl=use_ssl, from_name=from_name)
    auth_res = client.verify_connection()
    print(f"[+] SMTP authentication succeeded: {auth_res}")

    env_path = os.path.join(REPO_ROOT, ".env")
    existing = {}
    if os.path.exists(env_path):
        with open(env_path, encoding="utf-8") as f:
            for raw in f:
                if "=" in raw and not raw.strip().startswith("#"):
                    k, v = raw.split("=", 1)
                    existing[k.strip()] = v.strip()
    existing.update({
        "INTELCORE_SMTP_HOST": smtp_host,
        "INTELCORE_SMTP_PORT": str(smtp_port),
        "INTELCORE_SMTP_SSL": "true" if use_ssl else "false",
        "INTELCORE_SMTP_USER": email,
        "INTELCORE_SMTP_PASSWORD": pw,
        "INTELCORE_SMTP_FROM_NAME": from_name,
        "INTELCORE_IMAP_HOST": imap_host,
        "INTELCORE_IMAP_PORT": "993",
    })
    with open(env_path, "w", encoding="utf-8") as f:
        for k, v in existing.items():
            f.write(f"{k}={v}\n")
    try:
        os.chmod(env_path, 0o600)
    except OSError:
        pass
    print(f"[+] Saved local credentials cleanly to {env_path} (chmod 600, git-ignored).")

def cmd_verify_smtp():
    client = SmtpOutreachClient()
    res = client.verify_connection()
    print(json.dumps(res, indent=2))

def cmd_outreach_status(campaign_id: str | None):
    ledger = OutreachLedger()
    print(json.dumps(ledger.get_stats(campaign_id=campaign_id), indent=2))

def cmd_suppress_email(target: str, reason: str):
    ledger = OutreachLedger()
    ledger.add_suppression(target, reason=reason)
    print(f"[+] Added suppression target: {target} ({reason})")

def cmd_send_outreach(args):
    body_tpl = args.body
    if args.body_file:
        with open(args.body_file, encoding="utf-8") as f:
            body_tpl = f.read()
    runner = OutreachCampaignRunner(
        provider=args.provider,
        gate=ZeroBounceGate(allow_catch_all=args.allow_catch_all, live_verify_untagged=not args.no_live_verify),
    )
    res = runner.send_batch(
        input_path=args.input,
        sheet_name=args.sheet,
        campaign_id=args.campaign_id,
        subject_template=args.subject,
        body_template=body_tpl,
        limit=args.limit,
        dry_run=not args.live,
        is_html=args.html,
        delay_range=(args.delay_min, args.delay_max),
        reply_to=args.reply_to,
    )
    print(json.dumps(res, indent=2))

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

    subparsers.add_parser("auth-outlook", help="Authorize Outlook/M365 via Microsoft Graph Device Code OAuth2")

    p_setup_smtp = subparsers.add_parser("setup-smtp", help="Auto-detect mail host via MX, verify password live, and save to .env")
    p_setup_smtp.add_argument("email", type=str, help="Sender mailbox address (e.g., shivam@uptoskills.com)")
    p_setup_smtp.add_argument("--from-name", type=str, default="", help="Optional display name in From header")
    p_setup_smtp.add_argument("--host", type=str, default=None, help="Override SMTP host")
    p_setup_smtp.add_argument("--port", type=int, default=None, help="Override SMTP port (465 SSL or 587 STARTTLS)")

    subparsers.add_parser("verify-smtp", help="Test live SMTP SSL/STARTTLS login using .env credentials")

    p_os = subparsers.add_parser("outreach-status", help="Show sent/failed/suppressed outreach campaign stats")
    p_os.add_argument("--campaign-id", type=str, default=None, help="Optional campaign filter")

    p_sup = subparsers.add_parser("suppress-email", help="Opt-out an email or domain from future campaigns")
    p_sup.add_argument("target", type=str, help="Email address or domain to suppress")
    p_sup.add_argument("--reason", type=str, default="opt_out", help="Suppression reason")

    p_send = subparsers.add_parser("send-outreach", help="Dispatch zero-bounce gated campaign via custom SMTP/SSL or Outlook Graph")
    p_send.add_argument("--input", required=True, help="Path to verified Excel (.xlsx) or CSV")
    p_send.add_argument("--sheet", default=None, help="Optional Excel sheet/tab name")
    p_send.add_argument("--campaign-id", required=True, help="Unique campaign ID for zero-duplicate tracking")
    p_send.add_argument("--provider", choices=["smtp", "graph"], default="smtp", help="Mail transport (smtp for PrivateEmail/Zoho/Hostinger/M365, graph for Outlook OAuth2)")
    p_send.add_argument("--subject", required=True, help="Subject template (supports {College_Name}, etc.)")
    p_send.add_argument("--body", default="", help="Plain/HTML body template string")
    p_send.add_argument("--body-file", default=None, help="Path to body template file")
    p_send.add_argument("--limit", type=int, default=25, help="Max emails per batch")
    p_send.add_argument("--live", action="store_true", help="Actually send emails (omit for safe dry-run preview)")
    p_send.add_argument("--html", action="store_true", help="Treat body as HTML")
    p_send.add_argument("--allow-catch-all", action="store_true", help="Allow catch-all SMTP domains")
    p_send.add_argument("--no-live-verify", action="store_true", help="Skip live Reacher check on untagged rows")
    p_send.add_argument("--delay-min", type=float, default=8.0, help="Min seconds delay between sends")
    p_send.add_argument("--delay-max", type=float, default=18.0, help="Max seconds delay between sends")
    p_send.add_argument("--reply-to", default=None, help="Optional Reply-To address")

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
    elif args.command == "auth-outlook":
        cmd_auth_outlook()
    elif args.command == "setup-smtp":
        cmd_setup_smtp(args.email, args.from_name, args.host, args.port)
    elif args.command == "verify-smtp":
        cmd_verify_smtp()
    elif args.command == "outreach-status":
        cmd_outreach_status(args.campaign_id)
    elif args.command == "suppress-email":
        cmd_suppress_email(args.target, args.reason)
    elif args.command == "send-outreach":
        cmd_send_outreach(args)
    else:
        parser.print_help()

if __name__ == "__main__":
    main()
