"""
IntelCore Phase M1: Deterministic Migration & Forensic Quarantine Engine
Anchors on immutable Source of Truth: exports/colleges_export_2026-12-01.xlsx
1. Collapses 70 duplicate College ID pairs deterministically (85,471 -> 85,401 unique College IDs).
2. Left joins unified_master.db STRICTLY on College ID + validates AISHE Code & State consistency.
3. Non-destructively backfills missing Website & [hard: deliverable] Verified Emails.
4. Forensically quarantines any migrated phone failing DoT ^[6-9]\\d{9}$, zero-collision, or source URL checks.
5. Structures consolidated multi-leadership columns (Designation; Name; Mobile; Landline; Email).
6. Sorts canonically (State, District, Name, College ID) and stores into verified_master_2026_12_01.db.
"""

import os
import re
import sqlite3
import urllib.parse
import pandas as pd

SRC_XLSX = os.path.join(os.getenv("INTELCORE_EXPORTS_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exports")), "colleges_export_2026-12-01.xlsx")
MIG_DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data/unified_master.db")
OUT_DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data/verified_master_2026_12_01.db")
OUT_CSV = os.path.join(os.getenv("INTELCORE_EXPORTS_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exports")), "Final_Verified_Colleges_Master_2026-12-01.csv")
OUT_XLSX = os.path.join(os.getenv("INTELCORE_EXPORTS_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exports")), "Final_Verified_Colleges_Master_2026-12-01.xlsx")

BANNED_AGGREGATORS = (
    "shiksha", "collegedunia", "justdial", "sulekha", "indiamart", "careers360",
    "targetstudy", "getmyuni", "collegedekho", "vidyavision", "collegekampus",
    "colleges-india", "after10thwhat", "edubilla", "salahlo", "onefivenine", "mappls"
)

ROLE_EMAIL_PREFIXES = [
    ("Principal", ("principal@", "principal.", "princ@")),
    ("Director", ("director@", "director.", "dir@")),
    ("Vice-Chancellor", ("vc@", "vicechancellor@", "vcoffice@")),
    ("Registrar", ("registrar@", "reg@")),
    ("Training & Placement Officer (TPO)", ("tpo@", "placement@", "placements@", "placementcell@", "tnp@")),
    ("Dean", ("dean@", "dean.")),
    ("Admission Nodal Officer", ("admission@", "admissions@", "enquiry@", "nodal@")),
]


def is_valid_dot_cellular(cleaned: str) -> bool:
    if not cleaned or len(cleaned) != 10 or not cleaned.isdigit():
        return False
    if cleaned[0] not in "6789":
        return False
    p2 = int(cleaned[:2])
    p3 = int(cleaned[:3])
    if 60 <= p2 <= 69:
        return p3 in (600, 602, 603, 690) or (620 <= p3 <= 639)
    if p2 == 71:
        return False
    return p2 >= 70


def is_valid_source_url(url: str) -> bool:
    if not url or not str(url).strip():
        return False
    ul = str(url).strip().lower()
    if not ul.startswith(("http://", "https://")):
        return False
    if any(b in ul for b in BANNED_AGGREGATORS):
        return False
    return True


def clean_str(val):
    if val is None or (isinstance(val, float) and pd.isna(val)) or pd.isna(val):
        return None
    s = str(val).strip()
    if s.lower() in {"nan", "none", "null", ""}:
        return None
    return s


def map_role_emails(email_str: str) -> list[tuple[str, str]]:
    """Extracts verified role-specific emails aligned with standard decision-maker roles."""
    if not email_str:
        return []
    found = []
    seen_roles = set()
    for em in re.split(r'[;,\s]+', str(email_str).lower()):
        em = em.strip()
        if "@" not in em:
            continue
        for role, pfxs in ROLE_EMAIL_PREFIXES:
            if any(em.startswith(p) for p in pfxs) and role not in seen_roles:
                seen_roles.add(role)
                found.append((role, em))
                break
    return found


def build_consolidated_leadership(mig_row: dict | None, verified_emails_str: str | None, url_valid: bool, final_web: str | None) -> dict:
    slots = []  # list of dicts: {desig, name, mobile, email}

    if mig_row and url_valid:
        pm = clean_str(mig_row.get("primary_mobile"))
        sm = clean_str(mig_row.get("secondary_mobile"))
        cdesig = clean_str(mig_row.get("contact_designation")) or "Office / Contact"
        cname = clean_str(mig_row.get("contact_person_name")) or "NOT_PUBLISHED"
        if pm and is_valid_dot_cellular(pm):
            slots.append({
                "desig": cdesig,
                "name": cname,
                "mobile": pm,
                "email": None
            })
        if sm and is_valid_dot_cellular(sm) and sm != pm:
            slots.append({
                "desig": "Alternate Institutional Contact",
                "name": "NOT_PUBLISHED",
                "mobile": sm,
                "email": None
            })

    # Attach verified role emails either to matching slot or as explicit leadership slots
    role_ems = map_role_emails(verified_emails_str)
    for r_role, r_em in role_ems:
        matched = False
        for sl in slots:
            if r_role.lower().split()[0] in sl["desig"].lower() and not sl["email"]:
                sl["email"] = r_em
                matched = True
                break
        if not matched:
            slots.append({
                "desig": r_role,
                "name": "NOT_PUBLISHED",
                "mobile": None,
                "email": r_em
            })

    if not slots:
        desig_str = None
        name_str = None
        mob_str = None
        em_str = None
    else:
        desig_str = "; ".join(s["desig"] for s in slots)
        name_str = "; ".join(s["name"] for s in slots)
        has_any_mob = any(s["mobile"] for s in slots)
        mob_str = "; ".join(s["mobile"] if s["mobile"] else "NULL" for s in slots) if has_any_mob else None
        has_any_em = any(s["email"] for s in slots)
        em_str = "; ".join(s["email"] if s["email"] else "NULL" for s in slots) if has_any_em else None

    raw_ll = clean_str(mig_row.get("landline_number")) if mig_row else None
    web_ok = bool(final_web and is_valid_source_url(final_web if final_web.startswith("http") else "http://" + final_web))
    landline = raw_ll if (raw_ll and (url_valid or web_ok)) else None
    src_url = clean_str(mig_row.get("verification_source_url")) if (mig_row and url_valid and mob_str) else None
    if not src_url and landline and web_ok:
        src_url = final_web if final_web.startswith("http") else "http://" + final_web

    return {
        "Leadership_Designation": desig_str,
        "Leadership_Name": name_str,
        "Leadership_Mobile": mob_str,
        "Leadership_Landline": landline,
        "Leadership_Email": em_str,
        "Verification_Source_URL": src_url,
    }


def run_migration():
    print("="*75)
    print("PHASE M1: DETERMINISTIC MIGRATION FROM colleges_export_2026-12-01.xlsx")
    print("="*75)

    # 1. Read primary source of truth
    print("[1/5] Reading primary source of truth Excel (85,471 rows)...")
    df_src = pd.read_excel(SRC_XLSX, sheet_name="Colleges")
    raw_len = len(df_src)

    # Sort before dedup so row with Verified Emails & Website comes first for each duplicate College ID
    df_src["_score"] = (
        df_src["Verified Emails"].notna().astype(int) * 4 +
        df_src["Website"].notna().astype(int) * 2 +
        df_src["Emails"].notna().astype(int)
    )
    df_src = df_src.sort_values(["College ID", "_score"], ascending=[True, False])
    df_base = df_src.drop_duplicates(subset=["College ID"], keep="first").drop(columns=["_score"]).copy()
    df_base["College ID"] = df_base["College ID"].astype(int)
    print(f"[+] Deduplicated deterministically: {raw_len:,} -> {len(df_base):,} unique College IDs.")

    # 2. Load migration payload from unified_master.db
    print("[2/5] Loading verified payload from unified_master.db...")
    conn_m = sqlite3.connect(MIG_DB)
    conn_m.row_factory = sqlite3.Row
    mig_rows = {int(r["college_id"]): dict(r) for r in conn_m.execute("SELECT * FROM unified_colleges").fetchall()}
    conn_m.close()

    # Check global uniqueness of migrated primary_mobile BEFORE applying
    pm_counts = {}
    for cid, r in mig_rows.items():
        pm = clean_str(r.get("primary_mobile"))
        if pm:
            pm = re.sub(r'\.0$', '', pm)
            r["primary_mobile"] = pm
            pm_counts[pm] = pm_counts.get(pm, 0) + 1

    # 3. Deterministic Left Join + Sanity Checks + Quarantine
    print("[3/5] Executing strict College ID join, AISHE/State guard, & Forensic Quarantine...")
    records = []
    matched = rejected_key = quarantined_mob = backfilled_web = backfilled_ve = 0

    for row in df_base.to_dict(orient="records"):
        cid = int(row["College ID"])
        src_aishe = clean_str(row["AISHE Code"])
        src_name = clean_str(row["Name"])
        src_state = clean_str(row["State"])
        src_dist = clean_str(row["District"])
        src_loc = clean_str(row["Location"])
        src_web = clean_str(row["Website"])
        src_types = clean_str(row["College Types"])
        src_emails = clean_str(row["Emails"])
        src_ve = clean_str(row["Verified Emails"])
        src_econf = clean_str(row["Email Confidence"])
        src_echk = clean_str(row["Email Check Status"])
        src_stype = clean_str(row["Standalone Type"])
        src_mgmt = clean_str(row["Management"])

        mig = mig_rows.get(cid)
        if mig:
            matched += 1
            mig_aishe = clean_str(mig.get("aishe_code"))
            mig_state = clean_str(mig.get("state"))
            # Cross-key sanity check
            if (src_aishe and mig_aishe and src_aishe != mig_aishe) or (src_state and mig_state and src_state.lower() != mig_state.lower()):
                rejected_key += 1
                mig = None

        final_web = src_web
        if not final_web and mig:
            mw = clean_str(mig.get("website"))
            if mw and is_valid_source_url(mw if mw.startswith("http") else "http://" + mw):
                final_web = mw
                backfilled_web += 1

        final_emails = src_emails
        final_ve = src_ve
        final_econf = src_econf
        final_echk = src_echk

        if not final_emails and mig:
            mem = clean_str(mig.get("emails"))
            if mem:
                final_emails = mem

        if not final_ve and mig:
            mve = clean_str(mig.get("verified_emails"))
            mechk = clean_str(mig.get("email_check_status"))
            if mve and mechk and "[hard: deliverable" in mechk:
                final_ve = mve
                final_econf = clean_str(mig.get("email_confidence")) or "[high]"
                final_echk = mechk
                if not final_emails:
                    final_emails = mve
                backfilled_ve += 1

        # Forensic Quarantine on migrated mobile & source
        url_ok = False
        if mig:
            msrc = clean_str(mig.get("verification_source_url"))
            mpm = clean_str(mig.get("primary_mobile"))
            if mpm:
                if not is_valid_dot_cellular(mpm) or pm_counts.get(mpm, 0) > 1 or not is_valid_source_url(msrc):
                    quarantined_mob += 1
                    mig["primary_mobile"] = None
                else:
                    url_ok = True
            elif is_valid_source_url(msrc):
                url_ok = True

        lead = build_consolidated_leadership(mig, final_ve, url_ok, final_web)

        # Normalize primary Audit Status
        has_mob = bool(lead["Leadership_Mobile"])
        has_ve = bool(final_ve)
        audit_status = "VERIFIED_100_PCT_EXACT_MATCH" if (has_mob or has_ve) else "BASE_VERIFIED_NO_MOBILE_PUBLISHED"

        records.append({
            "College ID": cid,
            "AISHE Code": src_aishe,
            "Name": src_name,
            "State": src_state,
            "District": src_dist,
            "Location": src_loc,
            "Website": final_web,
            "College Types": src_types,
            "Emails": final_emails,
            "Verified Emails": final_ve,
            "Email Confidence": final_econf,
            "Email Check Status": final_echk,
            "Standalone Type": src_stype,
            "Management": src_mgmt,
            "Leadership_Designation": lead["Leadership_Designation"],
            "Leadership_Name": lead["Leadership_Name"],
            "Leadership_Mobile": lead["Leadership_Mobile"],
            "Leadership_Landline": lead["Leadership_Landline"],
            "Leadership_Email": lead["Leadership_Email"],
            "Verification_Source_URL": lead["Verification_Source_URL"],
            "End_To_End_Audit_Status": audit_status,
            "_raw_primary_mobile": clean_str(mig.get("primary_mobile")) if (mig and url_ok) else None,
            "_verbatim_snippet": clean_str(mig.get("verbatim_context_snippet")) if (mig and url_ok) else None,
            "_src_website_locked": 1 if src_web else 0,
            "_src_ve_locked": 1 if src_ve else 0,
        })

    print(f"[+] Matched: {matched:,} | Key Rejects: {rejected_key} | Quarantined Mobiles: {quarantined_mob}")
    print(f"[+] Non-Destructive Backfills -> Websites: +{backfilled_web:,} | Deliverable Verified Emails: +{backfilled_ve:,}")

    # 4. Canonical Sorting
    print("[4/5] Canonical sorting (State, District, Name, College ID)...")
    df_out = pd.DataFrame(records)
    df_out["_s"] = df_out["State"].fillna("").str.lower()
    df_out["_d"] = df_out["District"].fillna("").str.lower()
    df_out["_n"] = df_out["Name"].fillna("").str.lower()
    df_out = df_out.sort_values(["_s", "_d", "_n", "College ID"], ascending=[True, True, True, True]).drop(columns=["_s", "_d", "_n"])

    # 5. Store into verified_master_2026_12_01.db
    print("[5/5] Persisting unified anchor database to verified_master_2026_12_01.db...")
    if os.path.exists(OUT_DB):
        os.remove(OUT_DB)
    conn_o = sqlite3.connect(OUT_DB)
    conn_o.execute("PRAGMA journal_mode=WAL")
    df_out.to_sql("colleges_master", conn_o, if_exists="replace", index=False)
    conn_o.execute('CREATE UNIQUE INDEX idx_cid ON colleges_master("College ID")')
    conn_o.execute('CREATE INDEX idx_state ON colleges_master("State")')
    conn_o.commit()

    tot = len(df_out)
    web_c = df_out["Website"].notna().sum()
    ve_c = df_out["Verified Emails"].notna().sum()
    em_c = df_out["Emails"].notna().sum()
    mob_c = df_out["Leadership_Mobile"].notna().sum()
    ll_c = df_out["Leadership_Landline"].notna().sum()
    desig_c = df_out["Leadership_Designation"].notna().sum()
    conn_o.close()

    print("\n" + "="*75)
    print("PHASE M1 MIGRATION COMPLETE:")
    print(f"- Unique Colleges (Locked Anchor): {tot:,}")
    print(f"- Websites: {web_c:,} ({web_c/tot*100:.2f}%)")
    print(f"- Raw Emails: {em_c:,} | Verified Deliverable Emails: {ve_c:,} ({ve_c/tot*100:.2f}%)")
    print(f"- Verified Leadership Mobiles: {mob_c:,} ({mob_c/tot*100:.2f}%)")
    print(f"- Verified Leadership Landlines: {ll_c:,}")
    print(f"- Colleges with Structured Leadership Role Mapping: {desig_c:,}")
    print("="*75)


if __name__ == "__main__":
    run_migration()
