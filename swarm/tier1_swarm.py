"""
IntelCore Priority Tier 1 Swarm Harvester & Verifier
Processes Tier 1 institutions lacking direct mobile numbers.
Strict Zero Fabrication, Strict No +91 (verbatim 10 digits ^[6-9]\d{9}$),
SearXNG Bing/Google discovery for missing websites,
Direct deep crawling (/staff, /faculty, /contacts, /tpo, /administration, /nirf),
Reacher native Rust SMTP handshakes for any newly discovered emails.
"""

import os
import sys
import time
import sqlite3
import pandas as pd
from concurrent.futures import ThreadPoolExecutor, as_completed
import httpx

SWARM_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, SWARM_DIR)

from extractor import crawl_college_website, normalize_mobile
from swarm_runner import is_valid_institutional_url
from intelcore.verification.reacher_engine import ReacherEngine

REACHER = ReacherEngine()
UNIFIED_DB = os.path.join(SWARM_DIR, "data", "unified_master.db")
SEARXNG_URL = "http://127.0.0.1:8888/search"
WORKERS = 24

def query_searxng(query: str, max_results: int = 4) -> list:
    try:
        params = {
            "q": query,
            "engines": "bing,google,qwant",
            "format": "json"
        }
        resp = httpx.get(SEARXNG_URL, params=params, timeout=5.0)
        if resp.status_code == 200:
            return resp.json().get("results", [])[:max_results]
    except Exception:
        pass
    return []

def harvest_tier1_institution(record: dict) -> dict:
    cid = record["college_id"]
    name = record["name"]
    dist = record["district"] or ""
    state = record["state"] or ""
    curr_web = record["website"]

    target_url = curr_web
    # 1. Discover official website if missing
    if not target_url or not is_valid_institutional_url(target_url, name):
        search_res = query_searxng(f"{name} {dist} official website", max_results=3)
        for r in search_res:
            u = r.get("url", "")
            if is_valid_institutional_url(u, name):
                target_url = u
                record["website"] = u
                break

    # 2. Deep crawl verified domain for leadership & 10-digit mobile
    harvested = None
    if target_url:
        try:
            harvested = crawl_college_website(target_url)
        except Exception:
            pass

    # 3. Direct Leadership / TPO Search if mobile not found on home
    if not harvested or not harvested.get("primary_mobile"):
        contact_res = query_searxng(f"{name} {dist} principal contact phone OR mobile", max_results=2)
        for cr in contact_res:
            u = cr.get("url", "")
            if is_valid_institutional_url(u, name):
                try:
                    c_data = crawl_college_website(u)
                    if c_data and c_data.get("primary_mobile"):
                        harvested = c_data
                        break
                except Exception:
                    pass

    # 4. Commit newly harvested fields without altering gold email baseline
    if harvested:
        pm = harvested.get("primary_mobile")
        sm = harvested.get("secondary_mobile")
        cname = harvested.get("contact_name")
        cdesig = harvested.get("contact_designation")
        land = harvested.get("landline")
        source = harvested.get("source_url") or target_url

        if pm:
            record["primary_mobile"] = pm
        if sm:
            record["secondary_mobile"] = sm
        if cname:
            record["contact_person_name"] = cname
        if cdesig:
            record["contact_designation"] = cdesig
        if land and not record.get("landline_number"):
            record["landline_number"] = land
        if source:
            record["verification_source_url"] = source

        # ZERO-MISMATCH STRICT EMAIL LAW:
        # Tier 1 email baseline is 100% frozen from Dataset A.
        # NEVER append external crawl emails to Tier 1 records.
        # Only harvest verified leadership mobile, name, designation, landline, and website.

    return record

def update_unified_batch(records: list):
    if not records:
        return
    conn = sqlite3.connect(UNIFIED_DB)
    cur = conn.cursor()
    for r in records:
        cur.execute("""
            UPDATE unified_colleges
            SET website = ?,
                contact_person_name = ?,
                contact_designation = ?,
                primary_mobile = ?,
                secondary_mobile = ?,
                landline_number = ?,
                verification_source_url = ?
            WHERE college_id = ?
        """, (
            r["website"], r["contact_person_name"], r["contact_designation"],
            r["primary_mobile"], r["secondary_mobile"], r["landline_number"],
            r["verification_source_url"], r["college_id"]
        ))
    conn.commit()
    conn.close()

def export_master_artifacts():
    print("[*] Refreshing Master Deliverables in Downloads...")
    conn = sqlite3.connect(UNIFIED_DB)
    df = pd.read_sql_query("SELECT * FROM unified_colleges ORDER BY college_id ASC", conn)
    conn.close()

    col_map = {
        "college_id": "College ID",
        "aishe_code": "AISHE Code",
        "merge_source_tier": "Merge_Source_Tier",
        "name": "Name",
        "state": "State",
        "district": "District",
        "location": "Location",
        "website": "Website",
        "college_types": "College Types",
        "standalone_type": "Standalone Type",
        "management": "Management",
        "contact_person_name": "Contact_Person_Name",
        "contact_designation": "Contact_Designation",
        "primary_mobile": "Primary_Mobile",
        "secondary_mobile": "Secondary_Mobile",
        "landline_number": "Landline_Number",
        "emails": "Emails",
        "verified_emails": "Verified_Emails",
        "email_confidence": "Email Confidence",
        "email_check_status": "Email Check Status",
        "verification_source_url": "Verification_Source_URL"
    }

    df_out = df[[c for c in col_map.keys() if c in df.columns]].rename(columns=col_map)
    csv_file = os.path.join(os.getenv("INTELCORE_EXPORTS_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exports")), "Final_Sorted_Master_College_Intelligence_85k.csv")
    xlsx_file = os.path.join(os.getenv("INTELCORE_EXPORTS_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exports")), "Final_Sorted_Master_College_Intelligence_85k.xlsx")

    df_out.to_csv(csv_file, index=False)

    with pd.ExcelWriter(xlsx_file, engine="openpyxl") as writer:
        df_out.to_excel(writer, sheet_name="Unified Master Registry", index=False)
        tier1_df = df_out[df_out["Merge_Source_Tier"] == "TIER_1_NOV29_GOLD"]
        tier1_df.to_excel(writer, sheet_name="Tier 1 Gold Outreach", index=False)
        mobile_df = df_out[df_out["Primary_Mobile"].notna()]
        mobile_df.to_excel(writer, sheet_name="Direct Cellular Leads", index=False)

    print(f"[+] Export complete: {len(df_out):,} rows, {len(mobile_df):,} mobile leads.")

def run_tier1_swarm():
    print("[*] Initializing Tier 1 Gold Real-Time Cellular Harvester Swarm...")
    conn = sqlite3.connect(UNIFIED_DB)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute("""
        SELECT * FROM unified_colleges
        WHERE merge_source_tier = 'TIER_1_NOV29_GOLD' AND primary_mobile IS NULL
    """)
    target_rows = [dict(r) for r in cur.fetchall()]
    conn.close()

    total = len(target_rows)
    print(f"[*] Total Tier 1 institutions queued: {total:,}")

    batch_size = 150
    for i in range(0, total, batch_size):
        chunk = target_rows[i : i + batch_size]
        start = time.time()
        print(f"\n[>] Tier 1 Batch {i//batch_size + 1}/{(total+batch_size-1)//batch_size} ({len(chunk)} colleges) across {WORKERS} threads...")

        results = []
        with ThreadPoolExecutor(max_workers=WORKERS) as executor:
            futures = {executor.submit(harvest_tier1_institution, dict(r)): r for r in chunk}
            for fut in as_completed(futures):
                try:
                    res = fut.result()
                    results.append(res)
                except Exception:
                    pass

        update_unified_batch(results)
        mobiles_found = sum(1 for r in results if r.get("primary_mobile"))
        print(f"[+] Batch completed in {time.time()-start:.1f}s. Mobiles discovered: {mobiles_found}")

        # Refresh deliverables every 5 batches
        if (i // batch_size + 1) % 5 == 0:
            export_master_artifacts()

    export_master_artifacts()

if __name__ == "__main__":
    run_tier1_swarm()
