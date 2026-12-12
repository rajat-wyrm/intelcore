"""
IntelCore Deep Institutional Contact & Landline Enricher
Enriches surviving colleges with verified websites:
1. Extracts genuine leadership cellular numbers (^[6-9]\\d{9}$) with verbatim context snippets.
2. Extracts authentic STD landlines into landline_number.
3. Enforces strict zero-fabrication and zero-collision rules.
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
import warnings

warnings.filterwarnings("ignore")

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data/unified_master.db")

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

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-IN,en-GB,en;q=0.9,hi;q=0.8"
}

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

def extract_contacts(html_text: str, source_url: str) -> dict:
    res = {
        "primary_mobile": None,
        "secondary_mobile": None,
        "landline": None,
        "contact_name": None,
        "contact_designation": None,
        "snippet": None,
        "source_url": source_url
    }
    
    soup = BeautifulSoup(html_text, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg"]):
        tag.decompose()
        
    text = soup.get_text(separator=" ")
    
    # Check landline
    ll_matches = LANDLINE_REGEX.findall(text)
    if ll_matches:
        res["landline"] = ll_matches[0].strip()

    # Search mobile
    raw_nums = MOBILE_RAW_REGEX.findall(text)
    valid_candidates = []
    for rm in raw_nums:
        cm = clean_mobile(rm)
        if cm and cm not in [c[0] for c in valid_candidates]:
            idx = text.find(rm)
            if idx != -1:
                window = text[max(0, idx - 120) : min(len(text), idx + 120)].lower()
                if any(fe in window for fe in FINANCIAL_EXCLUSIONS):
                    continue
                # Extract clean snippet
                raw_snip = text[max(0, idx - 80) : min(len(text), idx + 80)]
                clean_snip = re.sub(r'\s+', ' ', raw_snip).strip()
                valid_candidates.append((cm, window, clean_snip))

    for mob, window, snip in valid_candidates:
        # Check leadership role
        for role, kws in ROLE_KEYWORDS.items():
            if any(kw in window for kw in kws):
                res["primary_mobile"] = mob
                res["contact_designation"] = role
                res["snippet"] = snip
                # Name check
                idx_m = text.find(mob)
                name_match = re.search(r'\b((?:Dr|Prof|Mr|Mrs|Shri|Smt)\.?\s+[A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+){1,3})\b', text[max(0, idx_m - 120) : min(len(text), idx_m + 120)])
                if name_match:
                    res["contact_name"] = name_match.group(1).strip()
                break
        if res["primary_mobile"]:
            break
            
        if any(kw in window for kw in ["contact", "helpline", "inquiry", "enquiry", "office", "mobile", "phone", "cell", "call"]):
            res["primary_mobile"] = mob
            res["contact_designation"] = "Office / Contact"
            res["snippet"] = snip
            break

    if res["primary_mobile"] and len(valid_candidates) > 1:
        sec = [c[0] for c in valid_candidates if c[0] != res["primary_mobile"]]
        if sec:
            res["secondary_mobile"] = sec[0]

    return res

def enrich_college(record: dict) -> dict:
    website = record.get("website")
    if not website:
        return record

    if not website.startswith("http"):
        website = "http://" + website

    parsed = urllib.parse.urlparse(website)
    base = f"{parsed.scheme}://{parsed.netloc}"
    base_netloc = parsed.netloc.lower()

    client = httpx.Client(headers=HEADERS, timeout=3.5, follow_redirects=True, verify=False)
    discovered_contact_links = []

    try:
        r = client.get(base)
        if r.status_code == 200 and len(r.text) > 150:
            intel = extract_contacts(r.text, str(r.url))
            if intel.get("primary_mobile") and not record.get("primary_mobile"):
                record["primary_mobile"] = intel["primary_mobile"]
                record["secondary_mobile"] = intel["secondary_mobile"]
                record["contact_person_name"] = intel["contact_name"]
                record["contact_designation"] = intel["contact_designation"]
                record["verbatim_context_snippet"] = intel["snippet"]
                record["verification_source_url"] = intel["source_url"]
            if intel.get("landline") and not record.get("landline_number"):
                record["landline_number"] = intel["landline"]

            if record.get("primary_mobile") and record.get("landline_number"):
                client.close()
                return record

            # Discover links
            soup = BeautifulSoup(r.text, "html.parser")
            for a in soup.find_all("a", href=True):
                href = a.get("href", "").strip()
                text = a.get_text().strip().lower()
                href_low = href.lower()
                if any(k in href_low or k in text for k in ["contact", "principal", "faculty", "staff", "reach", "governing", "administration", "tpo", "placement"]):
                    full_url = urllib.parse.urljoin(str(r.url), href)
                    if urllib.parse.urlparse(full_url).netloc.lower() == base_netloc and not full_url.endswith(('.jpg', '.png', '.pdf', '.zip')):
                        if full_url not in discovered_contact_links and full_url != str(r.url):
                            discovered_contact_links.append(full_url)
    except Exception:
        pass

    for probe_url in discovered_contact_links[:4]:
        try:
            r = client.get(probe_url)
            if r.status_code == 200 and len(r.text) > 150:
                intel = extract_contacts(r.text, str(r.url))
                if intel.get("primary_mobile") and not record.get("primary_mobile"):
                    record["primary_mobile"] = intel["primary_mobile"]
                    record["secondary_mobile"] = intel["secondary_mobile"]
                    record["contact_person_name"] = intel["contact_name"]
                    record["contact_designation"] = intel["contact_designation"]
                    record["verbatim_context_snippet"] = intel["snippet"]
                    record["verification_source_url"] = intel["source_url"]
                if intel.get("landline") and not record.get("landline_number"):
                    record["landline_number"] = intel["landline"]

                if record.get("primary_mobile") and record.get("landline_number"):
                    break
        except Exception:
            continue

    client.close()
    return record

def run_enricher(batch_size: int = 200, workers: int = 25):
    print("[*] Launching IntelCore Deep Institutional Contact & Landline Enricher...")
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    # Target: colleges with verified website lacking mobile or landline
    cur.execute("""
        SELECT college_id, name, state, district, website, primary_mobile, secondary_mobile, landline_number, contact_person_name, contact_designation, verification_source_url, verbatim_context_snippet
        FROM unified_colleges
        WHERE website IS NOT NULL 
          AND trim(website) != ''
          AND (primary_mobile IS NULL OR landline_number IS NULL)
        ORDER BY college_id ASC
    """)
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()

    total = len(rows)
    print(f"[*] Target colleges needing contact enrichment: {total:,}")

    num_batches = (total + batch_size - 1) // batch_size
    mobs_found = 0
    lls_found = 0

    for b in range(num_batches):
        batch = rows[b * batch_size : (b + 1) * batch_size]
        start_time = time.time()
        print(f"\n[>] Enricher Batch {b + 1}/{num_batches} ({len(batch)} colleges)...")

        results = []
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {executor.submit(enrich_college, r): r for r in batch}
            for fut in as_completed(futures):
                try:
                    res = fut.result()
                    results.append(res)
                except Exception:
                    pass

        # Update DB
        conn_b = sqlite3.connect(DB_PATH)
        cur_b = conn_b.cursor()

        # Existing mobiles to prevent collisions
        cur_b.execute("SELECT primary_mobile FROM unified_colleges WHERE primary_mobile IS NOT NULL")
        existing_mobiles = {r[0] for r in cur_b.fetchall()}

        b_mobs = 0
        b_lls = 0

        for r in results:
            cid = r["college_id"]
            pm = r.get("primary_mobile")
            sm = r.get("secondary_mobile")
            ll = r.get("landline_number")
            pname = r.get("contact_person_name")
            pdesig = r.get("contact_designation")
            src = r.get("verification_source_url")
            snip = r.get("verbatim_context_snippet")

            # Collision check
            if pm and pm in existing_mobiles:
                pm = None
                pname = None
                pdesig = None
                src = None
                snip = None

            if pm:
                existing_mobiles.add(pm)
                b_mobs += 1

            if ll:
                b_lls += 1

            cur_b.execute("""
                UPDATE unified_colleges
                SET primary_mobile = COALESCE(?, primary_mobile),
                    secondary_mobile = COALESCE(?, secondary_mobile),
                    landline_number = COALESCE(?, landline_number),
                    contact_person_name = COALESCE(?, contact_person_name),
                    contact_designation = COALESCE(?, contact_designation),
                    verification_source_url = COALESCE(?, verification_source_url),
                    verbatim_context_snippet = COALESCE(?, verbatim_context_snippet),
                    updated_at = CURRENT_TIMESTAMP
                WHERE college_id = ?
            """, (pm, sm, ll, pname, pdesig, src, snip, cid))

        conn_b.commit()
        conn_b.close()

        mobs_found += b_mobs
        lls_found += b_lls
        elapsed = time.time() - start_time
        print(f"[+] Batch {b + 1} completed in {elapsed:.1f}s | New Mobiles: {b_mobs} | New Landlines: {b_lls} | Total New Mobiles: {mobs_found:,} | Total New Landlines: {lls_found:,}")

        if (b + 1) % 10 == 0:
            try:
                from rebuild_remediated_deliverables import build_remediated_deliverables
                build_remediated_deliverables()
            except Exception as e:
                print(f"[!] Export error: {e}")

if __name__ == "__main__":
    run_enricher()
