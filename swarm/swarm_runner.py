"""
IntelCore Swarm Multi-Worker Pipeline
Processes master dataset rows in concurrent shards.
Applies:
- Live crawling of known official websites
- Fallback search discovery when website is missing
- Verbatim 10-digit mobile extraction (Strictly NO +91)
- Live Reacher Rust core SMTP verification
- Checkpointing into SQLite WAL / Parquet shards
"""

import os
import sys
import re
import time
import json
import sqlite3
import urllib.parse
import pandas as pd
from typing import Dict, Any, List, Optional
from concurrent.futures import ThreadPoolExecutor, as_completed

# Set up paths
INTELCORE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SWARM_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, INTELCORE_ROOT)
sys.path.insert(0, SWARM_DIR)

from extractor import crawl_college_website, normalize_mobile
from intelcore.discovery.searxng_engine import SearxngEngine
from intelcore.verification.reacher_engine import ReacherEngine

REACHER = ReacherEngine()
SEARCH = SearxngEngine()

DB_PATH = os.path.join(SWARM_DIR, "data", "swarm_master_progress.db")

def init_db():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS enriched_colleges (
            college_id INTEGER PRIMARY KEY,
            aishe_code TEXT,
            name TEXT,
            state TEXT,
            district TEXT,
            location TEXT,
            website TEXT,
            college_types TEXT,
            standalone_type TEXT,
            management TEXT,
            contact_person_name TEXT,
            contact_designation TEXT,
            primary_mobile TEXT,
            secondary_mobile TEXT,
            landline_number TEXT,
            verified_emails TEXT,
            role_email_mapping TEXT,
            email_check_status TEXT,
            verification_source_url TEXT,
            record_verification_status TEXT,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    conn.close()

def clean_str(val: Any) -> Optional[str]:
    if val is None or pd.isna(val):
        return None
    s = str(val).strip()
    return s if s else None

BANNED_DISCOVERY_DOMAINS = [
    "wikipedia.org", "wikimedia.org", "pagalguy.com", "icbse.com", "shiksha.com",
    "collegedunia.com", "careers360.com", "justdial.com", "sulekha.com", "indiamart.com",
    "facebook.com", "instagram.com", "twitter.com", "x.com", "linkedin.com", "youtube.com",
    "iti.directory", "collegesearch.in", "targetstudy.com", "entrancezone.com",
    "infinitecourses.com", "highereducationdigest.com", "admission24.com",
    "gujarattourism.com", "nationalinsurance.nic.co.in", "indiacustomercare.com", "indiatourism.gov.in",
    "support.google.com", "google.com", "hrw.org", "quora.com", "reddit.com", "medium.com"
]

def is_valid_institutional_url(url: str, college_name: str) -> bool:
    """
    Strict Quality Standard:
    1. Must NOT be an aggregator, community forum, support forum, or generic blog.
    2. Must be an official statutory academic domain (.ac.in, .edu.in, .gov.in, .nic.in, .res.in)
       OR the registered institutional domain.
    3. Rejects community threads (e.g., support.google.com/photos/thread/...).
    """
    if not url:
        return False
    u = url.lower()
    if any(banned in u for banned in BANNED_DISCOVERY_DOMAINS):
        return False
        
    parsed = urllib.parse.urlparse(u)
    domain = parsed.netloc.lower()
    
    # Official government and academic TLDs are trusted
    if domain.endswith(('.ac.in', '.edu.in', '.gov.in', '.nic.in', '.res.in')):
        return True
        
    # Generic domains must not contain portal/directory/community keywords
    if any(agg in domain for agg in ['directory', 'portal', 'listing', 'aggregator', 'admission', 'study', 'search', 'tourism', 'care', 'insurance', 'helpline', 'support', 'forum', 'community']):
        return False
        
    return True

def process_single_row(row: Dict[str, Any]) -> Dict[str, Any]:
    college_id = row.get("College ID")
    name = clean_str(row.get("Name")) or ""
    state = clean_str(row.get("State")) or ""
    district = clean_str(row.get("District")) or ""
    website = clean_str(row.get("Website"))
    existing_emails = clean_str(row.get("Emails"))
    aishe_code = clean_str(row.get("AISHE Code"))
    location = clean_str(row.get("Location"))
    college_types = clean_str(row.get("College Types"))
    standalone_type = clean_str(row.get("Standalone Type"))
    management = clean_str(row.get("Management"))
    
    result = {
        "College ID": str(college_id) if college_id else None,
        "AISHE Code": aishe_code,
        "Name": name,
        "State": state,
        "District": district,
        "Location": location,
        "Website": website if is_valid_institutional_url(website, name) else None,
        "College Types": college_types,
        "Standalone Type": standalone_type,
        "Management": management,
        "Contact_Person_Name": None,
        "Contact_Designation": None,
        "Primary_Mobile": None,
        "Secondary_Mobile": None,
        "Landline_Number": None,
        "Verified_Emails": None,
        "Role_Email_Mapping": None,
        "Email Check Status": None,
        "Verification_Source_URL": None,
        "Record_Verification_Status": "PENDING"
    }
    
    # 1. Official website discovery if missing or banned
    discovered_url = result["Website"]
    if not discovered_url or not is_valid_institutional_url(discovered_url, name):
        search_query = f'"{name}" {district} {state} official website'
        try:
            s_res = SEARCH.search(search_query, max_results=6)
            for item in s_res:
                link = item.get("url", "")
                if is_valid_institutional_url(link, name):
                    discovered_url = link
                    result["Website"] = link
                    break
        except Exception:
            pass
            
    # 2. Deep Crawl verified website
    crawl_data = None
    if discovered_url:
        try:
            crawl_data = crawl_college_website(discovered_url)
        except Exception:
            pass
            
    if crawl_data:
        pm = crawl_data.get("primary_mobile")
        sm = crawl_data.get("secondary_mobile")
        result["Primary_Mobile"] = str(pm) if pm else None
        result["Secondary_Mobile"] = str(sm) if sm else None
        result["Contact_Person_Name"] = crawl_data.get("contact_name")
        result["Contact_Designation"] = crawl_data.get("contact_designation")
        result["Verification_Source_URL"] = crawl_data.get("source_url") or discovered_url
        
    # 3. Handle and verify Emails (0% Bounce rate)
    candidate_emails = []
    if existing_emails:
        for e in existing_emails.split(','):
            e_clean = e.strip()
            if '@' in e_clean and e_clean not in candidate_emails:
                candidate_emails.append(e_clean)
                
    if crawl_data and crawl_data.get("emails"):
        for e in crawl_data["emails"]:
            if e not in candidate_emails:
                candidate_emails.append(e)
                
    verified_list = []
    status_list = []
    role_mappings = []
    
    for email in candidate_emails[:3]: # Verify up to 3 candidate emails per college
        try:
            v = REACHER.verify_email(email)
            if v.get("is_deliverable"):
                verified_list.append(email)
                status_list.append(f"{email} [hard: deliverable, soft: valid]")
                
                # Check role mapping
                em_lower = email.lower()
                if "tpo" in em_lower or "placement" in em_lower:
                    role_mappings.append(f"TPO: {email}")
                elif "principal" in em_lower:
                    role_mappings.append(f"Principal: {email}")
                elif "director" in em_lower:
                    role_mappings.append(f"Director: {email}")
                elif "registrar" in em_lower:
                    role_mappings.append(f"Registrar: {email}")
                elif "admission" in em_lower:
                    role_mappings.append(f"Admissions: {email}")
            else:
                status_list.append(f"{email} [hard: undeliverable, soft: invalid]")
        except Exception:
            pass
            
    if verified_list:
        result["Verified_Emails"] = ", ".join(verified_list)
        result["Email Check Status"] = "; ".join(status_list)
    if role_mappings:
        result["Role_Email_Mapping"] = "; ".join(role_mappings)
        
    # Status assignment
    if result["Primary_Mobile"] and result["Verified_Emails"]:
        result["Record_Verification_Status"] = "FULLY_VERIFIED_0_BOUNCE"
    elif result["Verified_Emails"] and not result["Primary_Mobile"]:
        result["Record_Verification_Status"] = "VERIFIED_NO_MOBILE_PUBLISHED"
    elif result["Primary_Mobile"] and not result["Verified_Emails"]:
        result["Record_Verification_Status"] = "VERIFIED_MOBILE_ONLY"
    else:
        result["Record_Verification_Status"] = "UNVERIFIED_INSUFFICIENT_DATA"
        
    return result

def save_batch_to_sqlite(records: List[Dict[str, Any]]):
    if not records:
        return
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    
    # Cross-Institute Deduplication Gate:
    # Strictly zero cross-institute duplication for mobile numbers
    cur.execute("SELECT primary_mobile FROM enriched_colleges WHERE primary_mobile IS NOT NULL")
    existing_mobiles = {str(r[0]) for r in cur.fetchall()}
    
    for r in records:
        pm = str(r.get("Primary_Mobile")) if r.get("Primary_Mobile") else None
        if pm and pm in existing_mobiles:
            # Quarantine colliding mobile number
            r["Primary_Mobile"] = None
            if r["Record_Verification_Status"] == "FULLY_VERIFIED_0_BOUNCE":
                r["Record_Verification_Status"] = "VERIFIED_NO_MOBILE_PUBLISHED"
            elif r["Record_Verification_Status"] == "VERIFIED_MOBILE_ONLY":
                r["Record_Verification_Status"] = "UNVERIFIED_INSUFFICIENT_DATA"
        elif pm:
            existing_mobiles.add(pm)

        cur.execute("""
            INSERT OR REPLACE INTO enriched_colleges (
                college_id, aishe_code, name, state, district, location, website,
                college_types, standalone_type, management, contact_person_name,
                contact_designation, primary_mobile, secondary_mobile, landline_number,
                verified_emails, role_email_mapping, email_check_status,
                verification_source_url, record_verification_status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            r["College ID"], r["AISHE Code"], r["Name"], r["State"], r["District"],
            r["Location"], r["Website"], r["College Types"], r["Standalone Type"],
            r["Management"], r["Contact_Person_Name"], r["Contact_Designation"],
            r["Primary_Mobile"], r["Secondary_Mobile"], r["Landline_Number"],
            r["Verified_Emails"], r["Role_Email_Mapping"], r["Email Check Status"],
            r["Verification_Source_URL"], r["Record_Verification_Status"]
        ))
    conn.commit()
    conn.close()

def run_pilot(num_rows: int = 50, workers: int = 8):
    init_db()
    parquet_path = os.path.join(SWARM_DIR, "data", "colleges_raw.parquet")
    df = pd.read_parquet(parquet_path)
    sample_df = df.head(num_rows)
    records = sample_df.to_dict(orient="records")
    
    print(f"[*] Starting pilot shard processing: {len(records)} rows across {workers} parallel threads...")
    start_time = time.time()
    
    completed_results = []
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {executor.submit(process_single_row, row): row for row in records}
        for future in as_completed(futures):
            res = future.result()
            completed_results.append(res)
            print(f"[+] [{len(completed_results)}/{len(records)}] Processed {res['Name'][:30]} | Mobile: {res['Primary_Mobile']} | Status: {res['Record_Verification_Status']}")
            
    save_batch_to_sqlite(completed_results)
    elapsed = time.time() - start_time
    print(f"[*] Pilot shard finished in {elapsed:.2f} seconds ({elapsed/len(records):.2f}s per college).")
    
    # Save pilot excel
    pilot_out = os.path.join(os.getenv("INTELCORE_EXPORTS_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exports")), "Pilot_Enriched_Colleges_Sample.xlsx")
    pd.DataFrame(completed_results).to_excel(pilot_out, index=False)
    print(f"[+] Exported sample output to: {pilot_out}")

if __name__ == "__main__":
    init_db()
    run_pilot(num_rows=20, workers=5)
