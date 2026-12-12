"""
IntelCore Deep Second-Pass Booster Daemon
Focuses specifically on institutions where primary_mobile is currently NULL.
Executes:
1. Direct Targeted Bing/Google/Qwant queries via local SearXNG (`127.0.0.1:8888`)
2. Deep official site harvesting (/staff, /faculty, /administration, /tpo, /nirf)
3. Direct DoT 10-digit mobile verification (NO +91)
4. Native Reacher Rust SMTP handshakes for any newly discovered emails
5. Live continuous write-back to SQLite WAL progress database
"""

import os
import sys
import time
import json
import sqlite3
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
import httpx

SWARM_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, SWARM_DIR)

from extractor import crawl_college_website, normalize_mobile, extract_contacts_from_html, get_human_headers
from swarm_runner import DB_PATH, is_valid_institutional_url
from intelcore.verification.reacher_engine import ReacherEngine

REACHER = ReacherEngine()
SEARXNG_URL = "http://127.0.0.1:8888/search"
WORKERS = 16

def query_searxng_bing(query: str, max_results: int = 4) -> list:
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

def boost_institution(record: dict) -> dict:
    cid = record["college_id"]
    name = record["name"]
    dist = record["district"] or ""
    state = record["state"] or ""
    curr_web = record["website"]
    
    # 1. If website is missing, discover authoritative domain via SearXNG Bing
    target_url = curr_web
    if not target_url or not is_valid_institutional_url(target_url, name):
        search_res = query_searxng_bing(f"{name} {dist} official website", max_results=3)
        for r in search_res:
            u = r.get("url", "")
            if is_valid_institutional_url(u, name):
                target_url = u
                record["website"] = u
                break
                
    # 2. Deep Targeted Contact Queries if no mobile
    harvested = None
    if target_url:
        try:
            harvested = crawl_college_website(target_url)
        except Exception:
            pass
            
    # 3. Direct Leadership Search if still no mobile
    if not harvested or not harvested.get("primary_mobile"):
        contact_res = query_searxng_bing(f"{name} {dist} principal contact phone OR mobile", max_results=2)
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
                    
    # 4. Commit newly discovered fields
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
            
        # Reacher verify newly discovered emails
        new_emails = harvested.get("emails", [])
        existing = record.get("verified_emails") or ""
        curr_emails = [e.strip() for e in existing.split(",") if e.strip()]
        
        for em in new_emails[:2]:
            if em not in curr_emails:
                try:
                    v = REACHER.verify_email(em)
                    if v.get("is_deliverable"):
                        curr_emails.append(em)
                except Exception:
                    pass
        if curr_emails:
            record["verified_emails"] = ", ".join(curr_emails)
            
        # Status
        if record.get("primary_mobile") and record.get("verified_emails"):
            record["record_verification_status"] = "FULLY_VERIFIED_0_BOUNCE"
        elif record.get("primary_mobile"):
            record["record_verification_status"] = "VERIFIED_MOBILE_ONLY"
            
    return record

def update_db_batch(records: list):
    if not records:
        return
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    for r in records:
        cur.execute("""
            UPDATE enriched_colleges
            SET website = ?,
                contact_person_name = ?,
                contact_designation = ?,
                primary_mobile = ?,
                secondary_mobile = ?,
                landline_number = ?,
                verified_emails = ?,
                verification_source_url = ?,
                record_verification_status = ?
            WHERE college_id = ?
        """, (
            r["website"], r["contact_person_name"], r["contact_designation"],
            r["primary_mobile"], r["secondary_mobile"], r["landline_number"],
            r["verified_emails"], r["verification_source_url"],
            r["record_verification_status"], r["college_id"]
        ))
    conn.commit()
    conn.close()

def run_deep_booster():
    print("[*] Starting Deep Second-Pass Booster across colleges missing mobile numbers...")
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute("""
        SELECT college_id, aishe_code, name, state, district, location, website,
               college_types, standalone_type, management, contact_person_name,
               contact_designation, primary_mobile, secondary_mobile, landline_number,
               verified_emails, role_email_mapping, email_check_status,
               verification_source_url, record_verification_status
        FROM enriched_colleges
        WHERE primary_mobile IS NULL
        ORDER BY RANDOM()
    """)
    target_rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    
    total = len(target_rows)
    print(f"[*] Total target institutions queued for booster: {total:,}")
    
    batch_size = 100
    for i in range(0, total, batch_size):
        chunk = target_rows[i : i + batch_size]
        print(f"\n[>] Boosting Batch {i//batch_size + 1}/{(total+batch_size-1)//batch_size} ({len(chunk)} institutions)...")
        start = time.time()
        
        boosted = []
        with ThreadPoolExecutor(max_workers=WORKERS) as executor:
            futures = {executor.submit(boost_institution, dict(r)): r for r in chunk}
            for fut in as_completed(futures):
                try:
                    res = fut.result()
                    boosted.append(res)
                except Exception:
                    pass
                    
        update_db_batch(boosted)
        mobiles_found = sum(1 for r in boosted if r.get("primary_mobile"))
        print(f"[+] Batch completed in {time.time()-start:.1f}s. Newly discovered mobiles in batch: {mobiles_found}")

if __name__ == "__main__":
    run_deep_booster()
