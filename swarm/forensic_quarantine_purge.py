"""
IntelCore Forensic Quarantine & Purge Engine (Phase 1)
Strict implementation of Emergency Forensic Remediation Directive:
1. Domain-to-Institution Mismatch Purge (junk, adult, aggregators, tech portals, generic gov, shared parent university bleed).
2. Phone & Mobile Forensic Purge (strict ^[6-9]\\d{9}$, zero shared numbers (>1), dummy patterns, non-institutional sources).
3. Missing-Source Purge (purge any contact lacking authentic live verification source).
4. Full Audit Logging to purged_audit_log table.
"""

import os
import re
import sqlite3
import urllib.parse
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data/unified_master.db")

# Comprehensive list of non-institutional / junk / aggregator / adult / social / tech domains
BANNED_DOMAIN_PATTERNS = [
    # Explicit adult / spam
    'xvideos', 'xhamster', 'xhaccess', 'porn', 'xxx', 'sex', 'erotic', 'adult',
    # Tech / Social / Search / Entertainment
    'google', 'chatgpt', 'reddit', 'github', 'whatsapp', 'microsoft', 'typingbaba',
    'starsunfolded', 'hotstar', 'r-project', 'aljazeera', 'britishcouncil', 'claude.ai',
    'facebook', 'instagram', 'twitter', 'youtube', 'linkedin', 'wikipedia', 'clevelandclinic',
    'merriam-webster', 'slang.org', 'cambridge.org', 'hotel', 'resort', 'tourism', 'appliances',
    'broadband', 'insurance', 'amazon', 'flipkart', 'telegram', 'bing', 'yahoo', 'msn',
    # Medical / Aggregators / Commercial Portals
    'practo', 'shiksha', 'collegedunia', 'justdial', 'sulekha', 'indiamart', 'careers360',
    'targetstudy', 'jagranjosh', 'getmyuni', 'collegedekho', 'vidyavision', 'infinitecourses',
    'schoolmykids', 'ezyschooling', 'hinduismfacts', 'anm.com', 'gnm.net', 'district.in',
    'guru.com', 'st.com', 'shreeentindia', 'adarshdevelopers', 'chaitanyaholdings',
    'matagroup', 'errorMaintenance', 'yellowpages', 'quikr', 'olx', 'tradeindia',
    # Generic government portals that are NOT individual college websites
    'india.gov.in', 'maharashtra.gov.in', 'mphighereducation.nic.in', 'iti.telangana.gov.in',
    'gfgc.kar.nic.in'
]

BUMMY_STRINGS = {'-', '--', 'na', 'n/a', 'none', 'null', 'nil', 'http://', 'https://', 'www.', 'http://-', 'https://-'}

KNOWN_DUMMIES = {
    '9876543210', '9876501234', '1234567890', '0123456789', '9999999999',
    '8888888888', '7777777777', '6666666666', '9000000000', '8000000000',
    '7000000000', '6000000000', '9898989898', '9123456789'
}

def is_banned_domain(url: str) -> tuple[bool, str]:
    if not url:
        return False, None
    url_low = url.lower().strip()
    if url_low in BUMMY_STRINGS or len(url_low) < 4:
        return True, "JUNK_STRING"
    for b in BANNED_DOMAIN_PATTERNS:
        if b in url_low:
            return True, f"BANNED_DOMAIN_{b.upper()}"
    return False, None

def is_dummy_phone(phone: str) -> tuple[bool, str]:
    if not phone:
        return False, None
    s = str(phone).strip()
    # 1. Format check
    if not re.match(r'^[6-9]\d{9}$', s):
        return True, "INVALID_FORMAT"
    # 2. Known dummies
    if s in KNOWN_DUMMIES:
        return True, "KNOWN_DUMMY"
    # 3. Ends with 4 or more zeros
    if re.search(r'0000$', s):
        return True, "DUMMY_TRAILING_ZEROS"
    # 4. 5 or more consecutive identical digits
    if re.search(r'(\d)\1{4,}', s):
        return True, "DUMMY_REPEATING_DIGITS"
    # 5. Alternating repeating 2-digit patterns (e.g. 9898989898)
    if s[:2] * 5 == s or s[:3] * 3 + s[0] == s:
        return True, "DUMMY_CYCLIC_PATTERN"
    return False, None

def run_forensic_purge():
    print("[*] Starting Phase 1 Emergency Forensic Quarantine & Purge...")
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    # Pre-audit counts
    cur.execute("SELECT COUNT(*) FROM unified_colleges")
    total_colleges = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM unified_colleges WHERE website IS NOT NULL AND trim(website) != ''")
    init_web = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM unified_colleges WHERE primary_mobile IS NOT NULL")
    init_mob = cur.fetchone()[0]
    print(f"[*] Pre-Purge Universe: {total_colleges:,} colleges | Websites: {init_web:,} | Mobiles: {init_mob:,}")

    audit_records = []

    # -------------------------------------------------------------
    # Step 1: Identify ALL Shared Phone Numbers across >1 College ID
    # -------------------------------------------------------------
    print("\n[1/5] Auditing Shared Phone Collisions across entire universe (Threshold > 1)...")
    cur.execute("""
        SELECT primary_mobile, count(*) as cnt
        FROM unified_colleges
        WHERE primary_mobile IS NOT NULL
        GROUP BY primary_mobile
        HAVING cnt > 1
    """)
    shared_primaries = {r["primary_mobile"]: r["cnt"] for r in cur.fetchall()}
    print(f"Found {len(shared_primaries):,} distinct primary mobiles shared across multiple colleges.")

    cur.execute("""
        SELECT secondary_mobile, count(*) as cnt
        FROM unified_colleges
        WHERE secondary_mobile IS NOT NULL
        GROUP BY secondary_mobile
        HAVING cnt > 1
    """)
    shared_secondaries = {r["secondary_mobile"]: r["cnt"] for r in cur.fetchall()}
    print(f"Found {len(shared_secondaries):,} distinct secondary mobiles shared across multiple colleges.")

    # -------------------------------------------------------------
    # Step 2: Identify High-Frequency Shared Websites (>3 occurrences)
    # (e.g. parent university portals mistakenly assigned to affiliated colleges)
    # -------------------------------------------------------------
    print("\n[2/5] Auditing Shared Parent University / Umbrella Websites...")
    cur.execute("""
        SELECT website, count(*) as cnt
        FROM unified_colleges
        WHERE website IS NOT NULL AND trim(website) != ''
        GROUP BY website
        HAVING cnt > 3
    """)
    shared_websites = {r["website"]: r["cnt"] for r in cur.fetchall()}
    print(f"Found {len(shared_websites):,} distinct websites appearing across >3 colleges.")

    # -------------------------------------------------------------
    # Step 3: Iterate through all institutions and execute forensic checks
    # -------------------------------------------------------------
    print("\n[3/5] Inspecting all 85,458 institutions for forensic violations...")
    cur.execute("SELECT * FROM unified_colleges")
    all_rows = cur.fetchall()

    purged_mobiles_count = 0
    purged_websites_count = 0
    purged_contacts_count = 0

    updates_to_run = []

    for row in all_rows:
        cid = row["college_id"]
        cname = row["name"]
        cstate = row["state"]
        cdist = row["district"]
        ctype = row["college_types"]
        web = row["website"]
        pm = row["primary_mobile"]
        sm = row["secondary_mobile"]
        ll = row["landline_number"]
        pname = row["contact_person_name"]
        pdesig = row["contact_designation"]
        src = row["verification_source_url"]

        needs_update = False
        new_web = web
        new_pm = pm
        new_sm = sm
        new_ll = ll
        new_pname = pname
        new_pdesig = pdesig
        new_src = src

        # A. Website Audit
        if web:
            is_banned, ban_reason = is_banned_domain(web)
            if is_banned:
                audit_records.append((cid, cname, cstate, cdist, "website", web, ban_reason, f"Website matched banned pattern: {ban_reason}"))
                new_web = None
                needs_update = True
                purged_websites_count += 1
            elif web in shared_websites and shared_websites[web] > 5:
                # Parent university bleed: if an affiliated college points to e.g. www.mcu.ac.in, sinhgad.edu, paruluniversity.ac.in
                # Keep only if the college name matches the domain netloc token
                parsed = urllib.parse.urlparse(web if web.startswith('http') else 'http://' + web)
                domain_token = parsed.netloc.lower().replace('www.', '').split('.')[0]
                cname_low = cname.lower()
                if domain_token not in cname_low and len(domain_token) > 3:
                    audit_records.append((cid, cname, cstate, cdist, "website", web, "SHARED_UNIVERSITY_BLEED", f"Affiliated college using shared university portal: {web} ({shared_websites[web]} occurrences)"))
                    new_web = None
                    needs_update = True
                    purged_websites_count += 1

        # B. Primary Mobile Audit
        if pm:
            # 1. Shared collision
            if pm in shared_primaries:
                audit_records.append((cid, cname, cstate, cdist, "primary_mobile", pm, "SHARED_NUMBER_COLLISION", f"Number shared across {shared_primaries[pm]} institutions"))
                new_pm = None
                needs_update = True
                purged_mobiles_count += 1
            # 2. Dummy / invalid pattern
            else:
                is_dum, dum_reason = is_dummy_phone(pm)
                if is_dum:
                    audit_records.append((cid, cname, cstate, cdist, "primary_mobile", pm, dum_reason, f"Mobile failed strict phone pattern: {dum_reason}"))
                    new_pm = None
                    needs_update = True
                    purged_mobiles_count += 1
            # 3. Source check
            if new_pm and (not src or not src.strip()):
                audit_records.append((cid, cname, cstate, cdist, "primary_mobile", pm, "UNVERIFIED_SOURCE", "Primary mobile lacks live Verification_Source_URL"))
                new_pm = None
                needs_update = True
                purged_mobiles_count += 1
            elif new_pm and src:
                src_banned, src_reason = is_banned_domain(src)
                if src_banned:
                    audit_records.append((cid, cname, cstate, cdist, "primary_mobile", pm, "NON_INSTITUTIONAL_SOURCE", f"Extracted from banned source URL: {src} ({src_reason})"))
                    new_pm = None
                    needs_update = True
                    purged_mobiles_count += 1

        # C. Secondary Mobile Audit
        if sm:
            if sm in shared_secondaries:
                audit_records.append((cid, cname, cstate, cdist, "secondary_mobile", sm, "SHARED_NUMBER_COLLISION", f"Number shared across {shared_secondaries[sm]} institutions"))
                new_sm = None
                needs_update = True
            else:
                is_dum, dum_reason = is_dummy_phone(sm)
                if is_dum:
                    audit_records.append((cid, cname, cstate, cdist, "secondary_mobile", sm, dum_reason, f"Secondary mobile failed strict phone pattern: {dum_reason}"))
                    new_sm = None
                    needs_update = True

        # D. Contact Authority / Source Consistency Audit
        if not new_pm and not new_sm and not new_ll:
            if new_pname or new_pdesig or new_src:
                audit_records.append((cid, cname, cstate, cdist, "contact_authority", f"{pname} ({pdesig})", "ORPHANED_CONTACT", "Contact person / designation stripped as primary mobile was purged"))
                new_pname = None
                new_pdesig = None
                new_src = None
                needs_update = True
                purged_contacts_count += 1

        if needs_update:
            updates_to_run.append((new_web, new_pm, new_sm, new_ll, new_pname, new_pdesig, new_src, cid))

    # -------------------------------------------------------------
    # Step 4: Batch Commit Updates and Audit Logs
    # -------------------------------------------------------------
    print(f"\n[4/5] Committing forensic updates ({len(updates_to_run):,} rows modified)...")
    cur.executemany("""
        UPDATE unified_colleges
        SET website = ?,
            primary_mobile = ?,
            secondary_mobile = ?,
            landline_number = ?,
            contact_person_name = ?,
            contact_designation = ?,
            verification_source_url = ?,
            updated_at = CURRENT_TIMESTAMP
        WHERE college_id = ?
    """, updates_to_run)

    print(f"Logging {len(audit_records):,} audit events to purged_audit_log...")
    cur.executemany("""
        INSERT INTO purged_audit_log (
            college_id, college_name, state, district, field_purged, purged_value, purge_reason, details
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, audit_records)

    conn.commit()

    # Post-purge metrics
    cur.execute("SELECT COUNT(*) FROM unified_colleges WHERE website IS NOT NULL AND trim(website) != ''")
    post_web = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM unified_colleges WHERE primary_mobile IS NOT NULL")
    post_mob = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM unified_colleges WHERE secondary_mobile IS NOT NULL")
    post_smob = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM unified_colleges WHERE primary_mobile IS NOT NULL AND emails IS NOT NULL")
    post_both = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM purged_audit_log")
    total_audit_events = cur.fetchone()[0]

    print("\n" + "="*60)
    print("PHASE 1 FORENSIC PURGE COMPLETE SUMMARY:")
    print(f"- Total Institutions Audited: {total_colleges:,}")
    print(f"- Websites Purged (Junk / Adult / Banned / University Bleed): {init_web - post_web:,}")
    print(f"- Surviving Verified Websites: {post_web:,}")
    print(f"- Primary Mobiles Purged (Collisions / Dummies / Banned Sources): {init_mob - post_mob:,}")
    print(f"- Surviving 100% Unique 1-to-1 Primary Mobiles: {post_mob:,}")
    print(f"- Surviving Secondary Mobiles: {post_smob:,}")
    print(f"- Dual Outreach Ready (Mobile + Email): {post_both:,}")
    print(f"- Total Recorded Audit Events in purged_audit_log: {total_audit_events:,}")
    print("="*60)

    conn.close()

if __name__ == "__main__":
    run_forensic_purge()
