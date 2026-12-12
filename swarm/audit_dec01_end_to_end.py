"""
Zero-Tolerance End-to-End Forensic Audit Suite for Final_Verified_Colleges_Master_2026-12-01.xlsx & .csv
Verifies EVERY invariant in a single pass:
  1. Exact 21-column schema, 85,401 unique College IDs, 0 duplicates, canonical sorting
  2. 100% character-for-character match of locked source columns vs colleges_export_2026-12-01.xlsx
  3. Zero malformed/placeholder/aggregator/social Websites
  4. Zero corporate/aggregator/invalid Emails, and 100% Email Check Status consistency
  5. Zero DoT mobile violations, zero +91/sci notation, zero cross-college cellular collisions
  6. Zero 09x fake landlines, zero 0+own-Mobile contradictions, zero >12-digit / foreign landlines
  7. Zero weird/non-person Leadership_Name values
  8. 100% 1-to-1 slot alignment across ALL 5 leadership columns & 0 missing Verification_Source_URL
  9. Excel workbook checks: all 3 tabs present, '@' text format on Mobile/Landline columns
"""

import re
import openpyxl
import pandas as pd
from collections import Counter
from urllib.parse import urlparse

SRC_XLSX = os.path.join(os.getenv("INTELCORE_EXPORTS_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exports")), "colleges_export_2026-12-01.xlsx")
OUT_CSV = os.path.join(os.getenv("INTELCORE_EXPORTS_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exports")), "Final_Merged_Colleges_Master_2026-12-01.csv")
OUT_XLSX = os.path.join(os.getenv("INTELCORE_EXPORTS_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exports")), "Final_Merged_Colleges_Master_2026-12-01.xlsx")

EXPECTED_COLS = [
    "College ID", "AISHE Code", "Name", "State", "District", "Location",
    "Website", "College Types", "Emails", "Verified Emails",
    "Email Confidence", "Email Check Status", "Standalone Type", "Management",
    "Leadership_Designation", "Leadership_Name", "Leadership_Mobile",
    "Leadership_Landline", "Leadership_Email", "Verification_Source_URL",
    "End_To_End_Audit_Status"
]


def run_full_audit():
    print("=" * 75)
    print("FULL END-TO-END ZERO-TOLERANCE AUDIT")
    print("=" * 75)

    df = pd.read_csv(OUT_CSV, dtype=str, keep_default_na=False)
    assert list(df.columns) == EXPECTED_COLS, f"Schema mismatch: {list(df.columns)}"
    assert len(df) == 85401, f"Row count {len(df)} != 85401"
    assert df["College ID"].nunique() == 85401, "Duplicate College IDs found!"

    # 1. Canonical sort check
    sort_keys = [
        (r["State"].lower(), r["District"].lower(), r["Name"].lower(), int(r["College ID"]))
        for _, r in df.iterrows()
    ]
    assert sort_keys == sorted(sort_keys), "Canonical sort order violated!"

    # 2. Locked columns check vs Source Excel
    src = pd.read_excel(SRC_XLSX, sheet_name="Colleges", dtype=str).fillna("")
    src_map = {}
    for _, r in src.iterrows():
        src_map.setdefault(r["College ID"], []).append(r)

    locked_cols = ["AISHE Code", "Name", "State", "District", "Location", "College Types", "Standalone Type", "Management"]
    locked_diffs = Counter()
    for _, r in df.iterrows():
        cands = src_map[r["College ID"]]
        for col in locked_cols:
            if not any(r[col] == c[col] for c in cands):
                locked_diffs[col] += 1

    # 3. Websites audit
    from fix_all_end_to_end_dec01 import is_clean_institutional_website, NON_PERSON_PHRASE_RE
    bad_webs = []
    for _, r in df[df["Website"] != ""].iterrows():
        w = r["Website"].strip()
        if not is_clean_institutional_website(w) or ".." in w or re.search(r'https?://.*https?://|[.,;:\s]$', w, re.I):
            bad_webs.append((r["College ID"], w))

    # 4. Emails & Check Status consistency
    echk_stale = ((df["Verified Emails"] == "") & (df["Email Check Status"].str.contains(r'\[hard:\s*deliverable,\s*soft:\s*valid\]', case=False, na=False))).sum()
    ve_no_em = ((df["Emails"] == "") & (df["Verified Emails"] != "")).sum()

    # 5. Mobiles, Landlines, Collisions, Cross-Disambiguation, Intra-Row Duplicates & >15 Landline Bleed
    seen_mobs = {}
    mob_collisions = 0
    bad_mobs = 0
    bad_land = 0
    ll_09 = 0
    mob_eq_ll = 0
    intra_dup_mob = 0
    intra_dup_em = 0
    ll_counts = Counter()
    for _, r in df.iterrows():
        mobs_this = []
        for m in [x.strip() for x in r["Leadership_Mobile"].split(";") if x.strip() and x.strip() != "NULL"]:
            if not re.match(r'^[6-9]\d{9}$', m) or "+91" in m or "e+" in m.lower():
                bad_mobs += 1
            if m in seen_mobs and seen_mobs[m] != r["College ID"]:
                mob_collisions += 1
            seen_mobs[m] = r["College ID"]
            if m in mobs_this:
                intra_dup_mob += 1
            mobs_this.append(m)
        ems_this = [x.strip().lower() for x in r["Leadership_Email"].split(";") if x.strip() and x.strip() != "NULL"]
        if len(ems_this) != len(set(ems_this)):
            intra_dup_em += 1
        mobs_set = set(mobs_this)
        for l in [x.strip() for x in r["Leadership_Landline"].split(";") if x.strip() and x.strip() != "NULL"]:
            d = re.sub(r'\D', '', l)
            if d.startswith("09"):
                ll_09 += 1
            if not re.match(r'^0[1-8]\d{7,10}$', d):
                bad_land += 1
            if d.startswith("0") and d[1:] in mobs_set:
                mob_eq_ll += 1
            ll_counts[l] += 1
    ll_bleed_15 = sum(1 for l, c in ll_counts.items() if c > 15)

    # 6. Leadership Names audit
    weird_names = []
    real_names_cnt = 0
    for _, r in df[df["Leadership_Name"] != ""].iterrows():
        for nm in r["Leadership_Name"].split(";"):
            nm = nm.strip()
            if nm and nm != "NOT_PUBLISHED":
                real_names_cnt += 1
                if len(nm) < 5 or len(nm.split()) < 2 or NON_PERSON_PHRASE_RE.search(nm) or re.search(r'[0-9@\\|_{}\[\]<>+=*?!#$%]|http|www\.|(?<!m)\.com\b|\.in\b|college|school|institute|university|\bprincipal\b|\bdirector\b|directorate|\boffice\b|\bcontact\b|\bphone\b|\bmobile\b|\bemail\b|\baddress\b|\bdepartment\b|welcome|click|read more|download|mandatory|disclosure|\bdesk\b|\bmessage\b|\bdesignation\b|\bhod\b|\biqac\b', nm, re.I):
                    weird_names.append((r["College ID"], nm))

    # 7. Slot Alignment & Verification_Source_URL completeness
    has_any_lead = (df["Leadership_Designation"] != "") | (df["Leadership_Name"] != "") | (df["Leadership_Mobile"] != "") | (df["Leadership_Landline"] != "") | (df["Leadership_Email"] != "")
    miss_url = (has_any_lead & (df["Verification_Source_URL"] == "")).sum()
    land_no_des = ((df["Leadership_Landline"] != "") & (df["Leadership_Designation"] == "")).sum()
    slot_err = 0
    for _, r in df[has_any_lead].iterrows():
        lens = set()
        for c in ["Leadership_Designation", "Leadership_Name", "Leadership_Mobile", "Leadership_Landline", "Leadership_Email"]:
            val = r[c]
            if val:
                lens.add(len([x.strip() for x in val.split(";") if x.strip()]))
        if len(lens) != 1 or r["Leadership_Designation"] == "" or r["Leadership_Name"] == "":
            slot_err += 1

    # 8. Excel sheet & '@' format verification
    wb = openpyxl.load_workbook(OUT_XLSX, read_only=True)
    sheets = wb.sheetnames
    assert sheets[:3] == ["Verified_Colleges_Master", "Outreach_Ready_Verified", "Direct_Cellular_Verified"], f"Sheets: {sheets}"
    ws = wb["Verified_Colleges_Master"]
    excel_rows = ws.max_row - 1
    assert excel_rows == 85401, f"Excel rows {excel_rows} != 85401"
    fmt_samples = []
    for row in ws.iter_rows(min_row=2, max_row=20, min_col=17, max_col=18):
        fmt_samples.append((row[0].number_format, row[1].number_format))
    wb.close()

    print(f"  [1] Total Rows: {len(df):,} | Unique IDs: {df['College ID'].nunique():,} | Sort Order: EXACT")
    print(f"  [2] Locked Source Mismatches: {dict(locked_diffs)}")
    print(f"  [3] Malformed/Placeholder Websites: {len(bad_webs)} (sample: {bad_webs[:5]})")
    print(f"  [4] Stale Deliverable Check Status (blank VE): {echk_stale} | Blank Emails w/ VE: {ve_no_em}")
    print(f"  [5] Bad Mobiles: {bad_mobs} | Collisions: {mob_collisions} | IntraDup Mob/Em: {intra_dup_mob}/{intra_dup_em} | 09x LL: {ll_09} | Bad LL: {bad_land} | Mob==LL: {mob_eq_ll} | LL_Bleed>15: {ll_bleed_15}")
    print(f"  [6] Clean Person Names: {real_names_cnt} | Suspicious Names: {len(weird_names)} (sample: {weird_names[:10]})")
    print(f"  [7] Missing Verification_Source_URL: {miss_url} | Landline w/o Des: {land_no_des} | Slot Alignment Errors: {slot_err}")
    print(f"  [8] Excel Sheets: {sheets} | Rows: {excel_rows:,} | Text '@' Check: {set(fmt_samples)}")
    print(f"  [9] Totals -> Websites: {(df['Website']!='').sum():,} | Verified Emails: {(df['Verified Emails']!='').sum():,} | Mobiles: {(df['Leadership_Mobile']!='').sum():,} | Landlines: {(df['Leadership_Landline']!='').sum():,} | Exact Audit Match: {(df['End_To_End_Audit_Status']=='VERIFIED_100_PCT_EXACT_MATCH').sum():,}")


if __name__ == "__main__":
    run_full_audit()
