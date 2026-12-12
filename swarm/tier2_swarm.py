"""
IntelCore Priority Tier 2 Swarm Booster
Processes Tier 2 institutions lacking direct cellular numbers.
Harvests verified leadership mobile (^[6-9]\d{9}$ verbatim, NO +91),
Landlines, Decision-Maker Names & Designations, and live websites.
Verifies any net-new emails via Reacher native Rust live SMTP socket on port 25.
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

def query_searxng(query: str, max_results: int = 3) -> list:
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

def boost_tier2_institution(record: dict) -> dict:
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

    # 4. Commit newly harvested fields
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

        # If any net-new emails exist, verify via Reacher and append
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

    return record

def update_tier2_batch(records: list):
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
                verified_emails = ?,
                verification_source_url = ?
            WHERE college_id = ?
        """, (
            r["website"], r["contact_person_name"], r["contact_designation"],
            r["primary_mobile"], r["secondary_mobile"], r["landline_number"],
            r["verified_emails"], r["verification_source_url"], r["college_id"]
        ))
    conn.commit()
    conn.close()

def run_tier2_swarm():
    print("[*] Initializing Tier 2 Master Real-Time Cellular Harvester Swarm...")
    conn = sqlite3.connect(UNIFIED_DB)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute("""
        SELECT * FROM unified_colleges
        WHERE merge_source_tier = 'TIER_2_85K_MASTER_ENRICHED' AND primary_mobile IS NULL
    """)
    target_rows = [dict(r) for r in cur.fetchall()]
    conn.close()

    total = len(target_rows)
    print(f"[*] Total Tier 2 institutions queued: {total:,}")

    batch_size = 150
    for i in range(0, total, batch_size):
        chunk = target_rows[i : i + batch_size]
        start = time.time()
        print(f"\n[>] Tier 2 Batch {i//batch_size + 1}/{(total+batch_size-1)//batch_size} ({len(chunk)} colleges) across {WORKERS} threads...")

        results = []
        with ThreadPoolExecutor(max_workers=WORKERS) as executor:
            futures = {executor.submit(boost_tier2_institution, dict(r)): r for r in chunk}
            for fut in as_completed(futures):
                try:
                    res = fut.result()
                    results.append(res)
                except Exception:
                    pass

        update_tier2_batch(results)
        mobiles_found = sum(1 for r in results if r.get("primary_mobile"))
        print(f"[+] Tier 2 Batch completed in {time.time()-start:.1f}s. Mobiles discovered: {mobiles_found}")

if __name__ == "__main__":
    run_tier2_swarm()
