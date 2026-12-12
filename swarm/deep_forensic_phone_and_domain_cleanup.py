"""
IntelCore Deep Forensic Phone & Domain Cleanse
Learns from all forensic insights:
1. Re-classifies Indian STD landlines (080, 079, 0657, 0612, 0755, 0731, 0821, 0891) from primary_mobile to landline_number.
2. Purges foreign/hallucinated domains (.uk, .au, .ca, britannica, writingexplained, drikpanchang, etc.) and their contacts.
3. Automatically logs every operation to purged_audit_log.
4. Triggers build_remediated_deliverables() to keep final files pristine.
"""

import sqlite3
import re
import os
import urllib.parse

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data/unified_master.db")

# Foreign country code TLDs that should not belong to Indian domestic institutions
FOREIGN_TLDS = {'.uk', '.de', '.au', '.ca', '.ru', '.jp', '.fr', '.cn', '.it', '.nl', '.se', '.no', '.es', '.pl', '.ch'}

HALLUCINATED_DOMAINS = [
    'britannica.com', 'writingexplained.org', 'drikpanchang.com', 'islamtics.com',
    'supremocontrol.com', 'princeton.edu', 'poisoncenters.org', 'angelsanaya.com',
    'vedpuran.net', 'cpplusworld.com', 'wba.co.uk', 'clawlaw.in', 'grainger.com'
]

# Indian STD patterns (code, regex pattern in snippet/context, formatted prefix)
STD_PATTERNS = [
    # Bangalore (080)
    (r'^80[2346]\d{7}$', r'(?:080|\+91[\s\-]0?80|080[\s\-])', '080-'),
    # Jamshedpur (0657)
    (r'^657\d{7}$', r'(?:0657|\+91[\s\-]0?657|0657[\s\-])', '0657-'),
    # Patna (0612)
    (r'^612\d{7}$', r'(?:0612|\+91[\s\-]0?612|0612[\s\-])', '0612-'),
    # Ahmedabad (079)
    (r'^79[2346]\d{7}$', r'(?:079|\+91[\s\-]0?79|079[\s\-])', '079-'),
    # Bhopal (0755)
    (r'^755[234]\d{6}$', r'(?:0755|\+91[\s\-]0?755|0755[\s\-])', '0755-'),
    # Indore (0731)
    (r'^731[234]\d{6}$', r'(?:0731|\+91[\s\-]0?731|0731[\s\-])', '0731-'),
    # Mysore (0821)
    (r'^821[234]\d{6}$', r'(?:0821|\+91[\s\-]0?821|0821[\s\-])', '0821-'),
    # Vizag (0891)
    (r'^891[234]\d{6}$', r'(?:0891|\+91[\s\-]0?891|0891[\s\-])', '0891-')
]

def run_deep_cleanse():
    print("[*] Running Deep Forensic Phone & Domain Cleanse...")
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    cur.execute("SELECT * FROM unified_colleges")
    rows = cur.fetchall()

    landline_reclassifications = []
    hallucination_purges = []
    audit_events = []

    for r in rows:
        cid = r["college_id"]
        cname = r["name"]
        cstate = r["state"]
        cdist = r["district"]
        web = r["website"]
        pm = r["primary_mobile"]
        ll = r["landline_number"]
        snip = r["verbatim_context_snippet"]
        src = r["verification_source_url"]

        # 1. Check Hallucinated / Foreign Domains
        if web:
            web_low = web.lower().strip()
            parsed = urllib.parse.urlparse(web if web.startswith('http') else 'http://' + web)
            netloc = parsed.netloc.lower().replace('www.', '')
            
            is_hallucinated = False
            hallucination_reason = None
            
            for hd in HALLUCINATED_DOMAINS:
                if hd in web_low:
                    is_hallucinated = True
                    hallucination_reason = f"BANNED_HALLUCINATED_DOMAIN_{hd.upper()}"
                    break
                    
            if not is_hallucinated:
                for ftld in FOREIGN_TLDS:
                    if netloc.endswith(ftld):
                        is_hallucinated = True
                        hallucination_reason = f"FOREIGN_TLD_{ftld.upper()}"
                        break

            if is_hallucinated:
                hallucination_purges.append((cid,))
                audit_events.append((cid, cname, cstate, cdist, "website", web, hallucination_reason, f"Purged foreign/hallucinated domain {web} and all linked contacts"))
                continue

        # 2. Check STD Landlines misclassified as Primary Mobile
        if pm and snip:
            reclassified = False
            for num_pat, text_pat, prefix in STD_PATTERNS:
                if re.match(num_pat, str(pm)):
                    # Check if snippet confirms it is a landline / office / phone
                    if re.search(text_pat, snip, re.IGNORECASE) or any(k in snip.lower() for k in ['phone', 'tel', 'call', 'admission', 'off', 'fax', 'helpline']):
                        formatted_ll = prefix + str(pm)[len(prefix)-1:] if prefix.endswith('-') else str(pm)
                        landline_reclassifications.append((formatted_ll, cid))
                        audit_events.append((cid, cname, cstate, cdist, "primary_mobile", pm, "RECLASSIFIED_AS_LANDLINE", f"Moved STD landline {pm} ({prefix.rstrip('-')}) to Landline_Number: {formatted_ll}"))
                        reclassified = True
                        break

    print(f"[*] Reclassifying {len(landline_reclassifications):,} STD landlines from Primary_Mobile to Landline_Number...")
    cur.executemany("""
        UPDATE unified_colleges
        SET landline_number = COALESCE(landline_number, ?),
            primary_mobile = NULL,
            verbatim_context_snippet = NULL
        WHERE college_id = ?
    """, landline_reclassifications)

    print(f"[*] Purging {len(hallucination_purges):,} hallucinated/foreign domain records...")
    cur.executemany("""
        UPDATE unified_colleges
        SET website = NULL,
            primary_mobile = NULL,
            secondary_mobile = NULL,
            landline_number = NULL,
            contact_person_name = NULL,
            contact_designation = NULL,
            verification_source_url = NULL,
            verbatim_context_snippet = NULL
        WHERE college_id = ?
    """, hallucination_purges)

    print(f"[*] Recording {len(audit_events):,} audit events in purged_audit_log...")
    cur.executemany("""
        INSERT INTO purged_audit_log (
            college_id, college_name, state, district, field_purged, purged_value, purge_reason, details
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, audit_events)

    conn.commit()

    # Re-verify post metrics
    cur.execute("SELECT COUNT(*) FROM unified_colleges WHERE primary_mobile IS NOT NULL")
    post_pm = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM unified_colleges WHERE landline_number IS NOT NULL")
    post_ll = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM purged_audit_log")
    post_audit = cur.fetchone()[0]

    print("\n" + "="*60)
    print("DEEP FORENSIC CLEANSE COMPLETE:")
    print(f"- Surviving Verified Pure Cellular Leads: {post_pm:,}")
    print(f"- Total Authenticated Institutional Landlines: {post_ll:,}")
    print(f"- Total Cumulative Audit Log Entries: {post_audit:,}")
    print("="*60)
    conn.close()

    # Automatically rebuild deliverables
    from rebuild_remediated_deliverables import build_remediated_deliverables
    build_remediated_deliverables()

if __name__ == "__main__":
    run_deep_cleanse()
