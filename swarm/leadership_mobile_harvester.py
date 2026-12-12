"""
IntelCore High-Precision Leadership Cellular Harvester
Engineered for:
1. Ultra-high accuracy & zero fabrication (only genuine official college domains).
2. Dynamic in-page contact link discovery (auto-detects real CMS paths like contactus.html, governing-body.php).
3. Deep crawling of high-yield paths (Homepage, discovered contact links, /mandatory-disclosure, /administration, /tpo).
4. Strict DoT 10-digit mobile normalization (^[6-9]\\d{9}$, verbatim, strictly NO +91 prefix).
5. Leadership role attribution (Principal, Director, TPO, Registrar, Nodal Officer).
6. Automatic collision rejection (>2 occurrences across institutions).
7. Network-loss circuit breaker (automatically pauses on connection drop, resumes when online).
"""

import os
import re
import sys
import time
import sqlite3
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
import httpx
from bs4 import BeautifulSoup
import pandas as pd
import warnings

# Suppress XML/HTML parser warnings
warnings.filterwarnings("ignore")

SWARM_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(SWARM_DIR, "data", "unified_master.db")
OUTPUT_CSV = os.path.join(os.getenv("INTELCORE_EXPORTS_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exports")), "Final_Sorted_Master_College_Intelligence_85k.csv")
OUTPUT_XLSX = os.path.join(os.getenv("INTELCORE_EXPORTS_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exports")), "Final_Sorted_Master_College_Intelligence_85k.xlsx")

# Strict DoT 10-digit Mobile Pattern with negative lookarounds
MOBILE_RAW_REGEX = re.compile(
    r'(?<!\d)(?:(?:\+91|91|0)[\s\-]?)?'
    r'([6-9]\d{9}|[6-9]\d{4}[\s\-]\d{5}|[6-9]\d{3}[\s\-]\d{3}[\s\-]\d{3}|[6-9]\d{2}[\s\-]\d{3}[\s\-]\d{4}|[6-9]\d{3}[\s\-]\d{4}[\s\-]\d{3}|[6-9]\d{4}[\s\-]\d{2}[\s\-]\d{4}|[6-9]\d{4}[\s\-]\d{6})'
    r'(?!\d)'
)
LANDLINE_REGEX = re.compile(r'(?<!\d)\b(0\d{2,4}[\s\-]?[1-9]\d{5,7})\b(?!\d)')
DUMMY_NUMBERS = {
    "9999999999", "8888888888", "7777777777", "9876543210", "9123456789",
    "9000000000", "8000000000", "7000000000", "6000000000", "9898989898",
    "9876501234", "1234567890"
}

FINANCIAL_EXCLUSIONS = [
    'account', 'a/c', 'bank', 'ifsc', 'branch', 'micr', 'transaction', 'utr', 
    'challan', 'neft', 'rtgs', 'pincode', 'pin code', 'roll no', 'enrollment', 
    'gst', 'gstin', 'pan no', 'fax', 'saving', 'current account', 'credit card', 
    'debit card', 'balance', 'deposit'
]

ROLE_KEYWORDS = {
    "Principal": ["principal", "head of institute", "principal's office", "principal office"],
    "Director": ["director", "director general", "dean", "director office"],
    "TPO": ["tpo", "training & placement", "training and placement", "placement officer", "placement coordinator"],
    "Registrar": ["registrar", "administrative officer", "admin officer"],
    "Nodal Officer": ["nodal officer", "aishe coordinator", "admission officer"]
}

BANNED_DOMAINS = [
    'google.com', 'appliances', 'broadband', 'tourism', 'facebook', 'instagram', 'twitter', 'youtube',
    'shiksha', 'collegedunia', 'careers360', 'indiamart', 'justdial', 'wikipedia', 'clevelandclinic',
    'slang.org', 'merriam', 'cambridge', 'hotel', 'hospital', 'resort', 'travel', 'insurance', 'bank'
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-IN,en-GB,en;q=0.9,hi;q=0.8"
}

# Network Health Monitor
LAST_NETWORK_CHECK = 0
NETWORK_HEALTHY = True

def check_internet() -> bool:
    global LAST_NETWORK_CHECK, NETWORK_HEALTHY
    now = time.time()
    if now - LAST_NETWORK_CHECK < 5 and NETWORK_HEALTHY:
        return True
    try:
        r = httpx.get("https://www.google.com", timeout=3.0)
        if r.status_code == 200:
            NETWORK_HEALTHY = True
            LAST_NETWORK_CHECK = now
            return True
    except Exception:
        pass
    NETWORK_HEALTHY = False
    return False

def ensure_online():
    if not check_internet():
        print("\n[!] Internet disconnection detected! Circuit breaker paused crawler. Waiting for network...")
        while not check_internet():
            time.sleep(5)
        print("[✓] Internet restored! Resuming crawling operations...\n")

def clean_mobile(num_str: str) -> str:
    if not num_str:
        return None
    cleaned = re.sub(r'[\s\-\(\)\.]', '', str(num_str))
    if cleaned.startswith('+91'):
        cleaned = cleaned[3:]
    elif cleaned.startswith('91') and len(cleaned) == 12:
        cleaned = cleaned[2:]
    elif cleaned.startswith('0') and len(cleaned) == 11:
        cleaned = cleaned[1:]
    
    if len(cleaned) == 10 and cleaned[0] in '6789' and cleaned not in DUMMY_NUMBERS:
        return cleaned
    return None

def extract_intel_from_html(html_text: str, source_url: str) -> dict:
    result = {
        "primary_mobile": None,
        "secondary_mobile": None,
        "landline": None,
        "contact_name": None,
        "contact_designation": None,
        "source_url": source_url
    }
    
    soup = BeautifulSoup(html_text, "html.parser")
    
    # Strip non-text elements
    for tag in soup(["script", "style", "noscript", "svg"]):
        tag.decompose()
        
    text = soup.get_text(separator=" ")
    
    # Check landline
    ll_matches = LANDLINE_REGEX.findall(text)
    if ll_matches:
        result["landline"] = ll_matches[0].strip()

    # Priority 1: Structured HTML Tables (Faculty / Staff / Mandatory Disclosure / Contact table)
    for tr in soup.find_all("tr"):
        row_text = tr.get_text(separator=" | ")
        row_low = row_text.lower()
        
        # Discard financial rows
        if any(fe in row_low for fe in FINANCIAL_EXCLUSIONS):
            continue

        for role, kws in ROLE_KEYWORDS.items():
            if any(kw in row_low for kw in kws):
                raw_nums = MOBILE_RAW_REGEX.findall(row_text)
                for rm in raw_nums:
                    cm = clean_mobile(rm)
                    if cm:
                        result["primary_mobile"] = cm
                        result["contact_designation"] = role
                        parts = [p.strip() for p in row_text.split("|") if p.strip()]
                        for p in parts:
                            p_low = p.lower()
                            if any(title in p_low for title in ["dr.", "prof.", "mr.", "mrs.", "shri", "smt"]) and len(p.split()) <= 4:
                                result["contact_name"] = p
                                break
                        return result

    # Priority 2: Contextual Proximity in Text (Window of 120 chars)
    raw_nums = MOBILE_RAW_REGEX.findall(text)
    valid_candidates = []
    for rm in raw_nums:
        cm = clean_mobile(rm)
        if cm and cm not in [c[0] for c in valid_candidates]:
            idx = text.find(rm)
            if idx != -1:
                window = text[max(0, idx - 120) : min(len(text), idx + 120)].lower()
                # Strict Financial/Banking Discard
                if any(fe in window for fe in FINANCIAL_EXCLUSIONS):
                    continue
                valid_candidates.append((cm, window))

    for mob, window in valid_candidates:
        # Check leadership roles first
        for role, kws in ROLE_KEYWORDS.items():
            if any(kw in window for kw in kws):
                result["primary_mobile"] = mob
                result["contact_designation"] = role
                # Name in window
                idx_m = text.find(mob)
                name_match = re.search(r'\b((?:Dr|Prof|Mr|Mrs|Shri|Smt)\.?\s+[A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+){1,3})\b', text[max(0, idx_m - 120) : min(len(text), idx_m + 120)])
                if name_match:
                    result["contact_name"] = name_match.group(1).strip()
                break
        if result["primary_mobile"]:
            break
            
        # Fallback: General Institutional Contact (office, helpline, contact, tel, phone)
        if any(kw in window for kw in ["contact", "helpline", "inquiry", "enquiry", "office", "mobile", "phone", "cell", "call"]):
            result["primary_mobile"] = mob
            result["contact_designation"] = "Office / Contact"
            break

    if result["primary_mobile"] and len(valid_candidates) > 1:
        sec = [c[0] for c in valid_candidates if c[0] != result["primary_mobile"]]
        if sec:
            result["secondary_mobile"] = sec[0]

    return result

def crawl_college(record: dict) -> dict:
    website = record.get("website")
    if not website:
        return record
    
    if any(b in website.lower() for b in BANNED_DOMAINS):
        return record

    if not website.startswith("http"):
        website = "http://" + website

    parsed = urllib.parse.urlparse(website)
    base = f"{parsed.scheme}://{parsed.netloc}"
    base_netloc = parsed.netloc.lower()

    client = httpx.Client(headers=HEADERS, timeout=4.0, follow_redirects=True, verify=False)
    
    discovered_contact_links = []
    
    # 1. Probe Base Domain
    try:
        r = client.get(base)
        if r.status_code == 200 and len(r.text) > 150:
            intel = extract_intel_from_html(r.text, str(r.url))
            if intel.get("primary_mobile"):
                record["primary_mobile"] = intel["primary_mobile"]
                record["secondary_mobile"] = intel["secondary_mobile"]
                record["landline_number"] = intel["landline"] or record.get("landline_number")
                record["contact_person_name"] = intel["contact_name"]
                record["contact_designation"] = intel["contact_designation"]
                record["verification_source_url"] = intel["source_url"]
                client.close()
                return record
            
            # Dynamic Anchor Discovery: Extract real subpages from homepage navigation
            soup = BeautifulSoup(r.text, "html.parser")
            for a in soup.find_all("a", href=True):
                href = a.get("href", "").strip()
                text = a.get_text().strip().lower()
                href_low = href.lower()
                if any(k in href_low or k in text for k in [
                    "contact", "principal", "director", "leadership", "office",
                    "faculty", "reach", "governing", "administration", "disclosure",
                    "tpo", "placement", "about"
                ]):
                    full_url = urllib.parse.urljoin(str(r.url), href)
                    parsed_sub = urllib.parse.urlparse(full_url)
                    if parsed_sub.netloc.lower() == base_netloc and not full_url.endswith(('.jpg', '.jpeg', '.png', '.pdf', '.docx', '.zip')):
                        if full_url not in discovered_contact_links and full_url != str(r.url):
                            discovered_contact_links.append(full_url)
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.NetworkError):
        # Check if entire internet went down
        ensure_online()
        client.close()
        return record
    except Exception:
        pass

    # 2. Probe Discovered Real Subpages first (up to top 5)
    candidates_to_probe = discovered_contact_links[:5]
    
    # Fallback static paths if no dynamic links found
    if not candidates_to_probe:
        candidates_to_probe = [
            urllib.parse.urljoin(base, p) for p in [
                "/contact", "/contact-us", "/contactus.html", "/contact.php", 
                "/mandatory-disclosure", "/administration", "/tpo", "/iqac"
            ]
        ]

    for probe_url in candidates_to_probe:
        try:
            r = client.get(probe_url)
            if r.status_code == 200 and len(r.text) > 150:
                intel = extract_intel_from_html(r.text, str(r.url))
                if intel.get("primary_mobile"):
                    record["primary_mobile"] = intel["primary_mobile"]
                    record["secondary_mobile"] = intel["secondary_mobile"]
                    record["landline_number"] = intel["landline"] or record.get("landline_number")
                    record["contact_person_name"] = intel["contact_name"]
                    record["contact_designation"] = intel["contact_designation"]
                    record["verification_source_url"] = intel["source_url"]
                    client.close()
                    return record
        except Exception:
            continue

    client.close()
    return record

def update_db(records: list):
    if not records:
        return
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    # Global collision filter
    cur.execute("SELECT primary_mobile, count(*) FROM unified_colleges WHERE primary_mobile IS NOT NULL GROUP BY primary_mobile HAVING count(*) > 2")
    collided = {r[0] for r in cur.fetchall()}

    for r in records:
        pm = r.get("primary_mobile")
        if pm and pm in collided:
            pm = None

        cur.execute("""
            UPDATE unified_colleges
            SET contact_person_name = COALESCE(?, contact_person_name),
                contact_designation = COALESCE(?, contact_designation),
                primary_mobile = COALESCE(?, primary_mobile),
                secondary_mobile = COALESCE(?, secondary_mobile),
                landline_number = COALESCE(?, landline_number),
                verification_source_url = COALESCE(?, verification_source_url),
                updated_at = CURRENT_TIMESTAMP
            WHERE college_id = ?
        """, (
            r.get("contact_person_name"),
            r.get("contact_designation"),
            pm,
            r.get("secondary_mobile"),
            r.get("landline_number"),
            r.get("verification_source_url"),
            r.get("college_id")
        ))
    conn.commit()
    conn.close()

def export_all():
    print("[*] Generating Final Deliverables...")
    conn = sqlite3.connect(DB_PATH)
    
    # Pre-export collision purge
    cur = conn.cursor()
    cur.execute("SELECT primary_mobile FROM unified_colleges WHERE primary_mobile IS NOT NULL GROUP BY primary_mobile HAVING count(*) > 2")
    collided = [r[0] for r in cur.fetchall()]
    if collided:
        for p in collided:
            cur.execute("UPDATE unified_colleges SET primary_mobile = NULL, contact_person_name = NULL, contact_designation = NULL WHERE primary_mobile = ?", (p,))
        conn.commit()
        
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
    for col in ["Primary_Mobile", "Secondary_Mobile", "Landline_Number"]:
        if col in df_out.columns:
            df_out[col] = df_out[col].fillna("").astype(str).str.replace(r"\.0$", "", regex=True)
            df_out.loc[df_out[col] == "", col] = None
            
    tmp_csv = OUTPUT_CSV + ".tmp"
    tmp_xlsx = OUTPUT_XLSX.replace(".xlsx", "_tmp.xlsx")
    df_out.to_csv(tmp_csv, index=False)
    with pd.ExcelWriter(tmp_xlsx, engine="openpyxl") as writer:
        df_out.to_excel(writer, sheet_name="Unified Master Registry", index=False)
        df_out[df_out["Merge_Source_Tier"] == "TIER_1_NOV29_GOLD"].to_excel(writer, sheet_name="Tier 1 Gold Outreach", index=False)
        df_out[df_out["Primary_Mobile"].notna()].to_excel(writer, sheet_name="Direct Cellular Leads", index=False)
    os.replace(tmp_csv, OUTPUT_CSV)
    os.replace(tmp_xlsx, OUTPUT_XLSX)
    print(f"[✓] Successfully atomic exported to {OUTPUT_XLSX} and {OUTPUT_CSV}")

def run_harvester(batch_size: int = 100, workers: int = 20):
    print("[*] Launching IntelCore Leadership Cellular Harvester (Wing A Forward)...")
    ensure_online()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute("""
        SELECT * FROM unified_colleges
        WHERE website IS NOT NULL 
          AND trim(website) != ''
          AND primary_mobile IS NULL
        ORDER BY merge_source_tier ASC, college_id ASC
    """)
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()

    total = len(rows)
    print(f"[*] Total target colleges with verified websites needing cellular leads: {total:,}")

    num_batches = (total + batch_size - 1) // batch_size
    total_found = 0

    for b in range(num_batches):
        batch = rows[b * batch_size : (b + 1) * batch_size]
        
        # Check SQLite to avoid re-crawling any ID processed by Wing B in the meantime
        conn_check = sqlite3.connect(DB_PATH)
        cur_check = conn_check.cursor()
        cids = [r["college_id"] for r in batch]
        placeholders = ",".join("?" * len(cids))
        cur_check.execute(f"SELECT college_id FROM unified_colleges WHERE college_id IN ({placeholders}) AND primary_mobile IS NOT NULL", cids)
        already_done = {r[0] for r in cur_check.fetchall()}
        conn_check.close()

        filtered_batch = [r for r in batch if r["college_id"] not in already_done]
        if not filtered_batch:
            continue

        start_time = time.time()
        print(f"\n[>] Wing A Harvester Batch {b + 1}/{num_batches} ({len(filtered_batch)} colleges)...")

        results = []
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {executor.submit(crawl_college, r): r for r in filtered_batch}
            for fut in as_completed(futures):
                try:
                    res = fut.result()
                    if res.get("primary_mobile"):
                        results.append(res)
                except Exception:
                    pass

        batch_found = len(results)
        total_found += batch_found
        if results:
            update_db(results)

        elapsed = time.time() - start_time
        print(f"[+] Wing A Batch completed in {elapsed:.1f}s | Cellular Leads Discovered: {batch_found} | Cumulative: {total_found:,}")

        if (b + 1) % 5 == 0:
            export_all()

if __name__ == "__main__":
    run_harvester()
