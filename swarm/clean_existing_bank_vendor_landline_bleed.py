"""
IntelCore Ultra-Strict Forensic Cleanup:
1. Purges any 10-digit mobile sliced from 11-18 digit numbers (e.g. bank accounts 65035016279, +91-92891109966 typos).
2. Purges any mobile whose snippet mentions bank/IFSC/account/challan/NEFT/roll no.
3. Purges web-developer / software agency vendor numbers ('designed by', 'developed by', 'powered by', 'software', 'web solutions').
4. Reclassifies 0+STD BSNL landlines (0863, 0866, 0877, 0883, 0891, 0821, 080, 079, 0612, 0657, 0755, 0731, 0712, 0674, 0651) cleanly to Landline_Number.
5. Cleans state-portal generic footer emails (pd.webportal@karnataka.gov.in, spm.webportal@karnataka.gov.in, @batery.in) & junk Contact_Person_Name tokens.
"""

import re
import sqlite3

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data/unified_master.db")

VENDOR_MARKERS = [
    "designed by", "developed by", "powered by", "maintained by", "created by",
    "designed &#038; developed", "designed &amp; developed", "designed & developed",
    "software developer", "web solution", "web solutions", "web studio", "web design",
    "it solution", "site by", "website by", "webdunia", "orisonweb", "newshine",
    "charviassociates", "lucent info", "lemonade software", "datalogy", "bitss.tech",
    "websoft technologies", "f.s.enterprise", "siddheshwar software"
]

FIN_MARKERS = [
    "ifsc", "account no", "account number", "a/c #", "a/c no", "canara bank",
    "icici bank", "hdfc bank", "state bank", "sbi ", "neft", "rtgs", "utr",
    "challan", "micr", "gstin", "pan no"
]

BSNL_STD_LANDLINE_PATTERNS = [
    (r'^(80[2346]\d{7})$', '080-'),
    (r'^(79[2346]\d{7})$', '079-'),
    (r'^(657[234]\d{6})$', '0657-'),
    (r'^(612[234]\d{6})$', '0612-'),
    (r'^(755[234]\d{6})$', '0755-'),
    (r'^(731[234]\d{6})$', '0731-'),
    (r'^(821[234]\d{6})$', '0821-'),
    (r'^(891[234]\d{6})$', '0891-'),
    (r'^(863[234]\d{6})$', '0863-'),
    (r'^(866[234]\d{6})$', '0866-'),
    (r'^(877[234]\d{6})$', '0877-'),
    (r'^(883[234]\d{6})$', '0883-'),
    (r'^(712[234]\d{6})$', '0712-'),
    (r'^(721[23]\d{6})$', '0721-'),
    (r'^(724[23]\d{6})$', '0724-'),
    (r'^(674[234]\d{6})$', '0674-'),
    (r'^(651[234]\d{6})$', '0651-'),
    (r'^(824[234]\d{6})$', '0824-'),
    (r'^(836[234]\d{6})$', '0836-'),
]


def is_valid_dot_cellular(cleaned: str) -> bool:
    if not cleaned or len(cleaned) != 10 or not cleaned.isdigit():
        return False
    p2 = int(cleaned[:2])
    p3 = int(cleaned[:3])
    if 60 <= p2 <= 69:
        return p3 in (600, 602, 603, 690) or (620 <= p3 <= 639)
    if p2 == 71:
        return False
    return p2 >= 70


HTML_ASSET_NOISE = ["vc_custom_", "image_id", "suckhoedoisong.vn", "fusion_gallery", ".jpg", "upload/20"]

BAD_EMAIL_TOKENS = {
    "pd.webportal@karnataka.gov.in",
    "spm.webportal@karnataka.gov.in",
    "support@batery.in",
}

JUNK_NAMES = {"voter registration my gov", "click here", "dr.", "prof.", "mr.", "ms.", "mrs.", "shri", "smt", "na", "n/a", "none", "null"}


def run_cleanup():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    audit_events = []

    # 1. Inspect all primary_mobile + snippets
    cur.execute("SELECT college_id, name, state, district, primary_mobile, landline_number, contact_person_name, verbatim_context_snippet FROM unified_colleges WHERE primary_mobile IS NOT NULL")
    rows = cur.fetchall()

    purge_cids = []
    reclass_ll = []

    for r in rows:
        cid = r["college_id"]
        pm = str(r["primary_mobile"]).strip()
        snip = r["verbatim_context_snippet"] or ""
        snip_low = snip.lower()

        # Check 1: Sliced from >=11 digit number (excluding +91 or leading 0 mobile)
        long_nums = re.findall(r'(?<!\+)\b\d{11,18}\b', snip)
        sliced_long = False
        for ln in long_nums:
            if pm in ln:
                # Allow 11-digit ONLY if it is literally '0' + pm and NOT a BSNL STD landline
                if ln == "0" + pm:
                    continue
                if ln == "91" + pm:
                    continue
                sliced_long = True
                break

        if sliced_long:
            purge_cids.append((cid,))
            audit_events.append((cid, r["name"], r["state"], r["district"], "primary_mobile", pm, "BANK_OR_LONG_NUMBER_SLICE", f"Sliced from >=11 digit string in snippet: {snip[:120]}"))
            continue

        # Check 2: Financial / bank / account keywords in snippet
        if any(fm in snip_low for fm in FIN_MARKERS):
            purge_cids.append((cid,))
            audit_events.append((cid, r["name"], r["state"], r["district"], "primary_mobile", pm, "FINANCIAL_ACCOUNT_LEAK", f"Financial context in snippet: {snip[:120]}"))
            continue

        # Check 3: Web developer / software agency vendor number or CSS/asset timestamps
        if any(vm in snip_low for vm in VENDOR_MARKERS) or any(an in snip_low for an in HTML_ASSET_NOISE):
            purge_cids.append((cid,))
            audit_events.append((cid, r["name"], r["state"], r["district"], "primary_mobile", pm, "VENDOR_OR_ASSET_NOISE", f"Non-contact footer/asset noise: {snip[:120]}"))
            continue

        # Check 4: Non-DoT cellular series (61xx/64xx-68xx/691-699/71xx -> Bihar/Odisha/Jharkhand/Vidarbha STD or noise)
        if not is_valid_dot_cellular(pm):
            # If Bihar/Jharkhand/Odisha/Maharashtra STD landline, move to Landline_Number if valid landline context; else purge
            if r["state"] in ("Bihar", "Jharkhand", "Odisha", "Maharashtra") and ("0" + pm in snip or "tel:" in snip_low or "phone" in snip_low or "ph" in snip_low):
                ll_fmt = "0" + pm
                reclass_ll.append((ll_fmt, cid))
                audit_events.append((cid, r["name"], r["state"], r["district"], "primary_mobile", pm, "RECLASSIFIED_STD_NON_DOT", f"Moved non-DoT STD {pm} to Landline_Number {ll_fmt}"))
            else:
                purge_cids.append((cid,))
                audit_events.append((cid, r["name"], r["state"], r["district"], "primary_mobile", pm, "INVALID_DOT_SERIES", f"Non-cellular DoT prefix {pm[:3]}: {snip[:110]}"))
            continue

        # Check 4: Leading 0 + BSNL STD Landline (e.g. 08632292149 -> 0863-2292149)
        if ("0" + pm in snip) or any(sep in snip_low for sep in ["tel:", "phone", "ph:", "fax", "landline"]):
            matched_ll = False
            for pat, pfx in BSNL_STD_LANDLINE_PATTERNS:
                if re.match(pat, pm):
                    if ("0" + pm in snip) or re.search(pfx.rstrip("-"), snip):
                        ll_fmt = pfx + pm[len(pfx) - 1:]
                        reclass_ll.append((ll_fmt, cid))
                        audit_events.append((cid, r["name"], r["state"], r["district"], "primary_mobile", pm, "RECLASSIFIED_AS_LANDLINE", f"Moved BSNL STD {pm} to {ll_fmt}"))
                        matched_ll = True
                        break
            if matched_ll:
                continue

    if purge_cids:
        cur.executemany("""
            UPDATE unified_colleges
            SET primary_mobile = NULL, secondary_mobile = NULL,
                contact_person_name = NULL, contact_designation = NULL,
                verification_source_url = NULL, verbatim_context_snippet = NULL
            WHERE college_id = ?
        """, purge_cids)

    if reclass_ll:
        cur.executemany("""
            UPDATE unified_colleges
            SET landline_number = COALESCE(landline_number, ?),
                primary_mobile = NULL, verbatim_context_snippet = NULL
            WHERE college_id = ?
        """, reclass_ll)

    # 2. Clean generic portal footer emails & betting domain dgicmnagpur.com
    cur.execute("SELECT college_id, name, state, district, emails, verified_emails FROM unified_colleges WHERE emails LIKE '%webportal@%' OR verified_emails LIKE '%webportal@%' OR emails LIKE '%batery.in%' OR verified_emails LIKE '%batery.in%'")
    em_cleaned = 0
    for r in cur.fetchall():
        cid = r["college_id"]
        def strip_bad(val):
            if not val: return None
            kept = [p.strip() for p in re.split(r'[;,\s]+', val) if p.strip() and p.strip().lower() not in BAD_EMAIL_TOKENS and "batery.in" not in p.lower()]
            return "; ".join(kept) if kept else None
        ne = strip_bad(r["emails"])
        nve = strip_bad(r["verified_emails"])
        cur.execute("UPDATE unified_colleges SET emails = ?, verified_emails = ? WHERE college_id = ?", (ne, nve, cid))
        em_cleaned += 1

    # Purge hijacked dgicmnagpur.com website
    cur.execute("UPDATE unified_colleges SET website = NULL WHERE website LIKE '%dgicmnagpur.com%'")

    # 3. Clean junk Contact_Person_Name
    cur.execute("SELECT college_id, contact_person_name FROM unified_colleges WHERE contact_person_name IS NOT NULL")
    bad_name_cids = []
    for r in cur.fetchall():
        nm = r["contact_person_name"].strip()
        if nm.lower() in JUNK_NAMES or len(nm) < 4 or "voter" in nm.lower() or "my gov" in nm.lower() or "click" in nm.lower():
            bad_name_cids.append((r["college_id"],))
    if bad_name_cids:
        cur.executemany("UPDATE unified_colleges SET contact_person_name = NULL WHERE college_id = ?", bad_name_cids)

    if audit_events:
        cur.executemany("""
            INSERT INTO purged_audit_log (
                college_id, college_name, state, district, field_purged, purged_value, purge_reason, details
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, audit_events)

    conn.commit()
    conn.close()
    print(f"[✓] Strict Cleanup Done! Purged bank/vendor leaks: {len(purge_cids)} | Reclassified STD landlines: {len(reclass_ll)} | Cleaned footer/betting emails: {em_cleaned} | Cleaned junk person names: {len(bad_name_cids)}")


if __name__ == "__main__":
    run_cleanup()
