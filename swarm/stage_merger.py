"""
Unified Master Staging Merger
Performs deterministic zero-mismatch merge between:
- Dataset A: exports/colleges_export_2026-11-29 (1).xlsx (37,382 rows, Gold-Standard Email Truth)
- Dataset B: data/swarm_master_progress.db (85,436 rows)

Produces unified table with exact 21 columns in:
data/unified_master.db
"""

import os
import sqlite3
import pandas as pd

FILE_A = os.path.join(os.getenv("INTELCORE_EXPORTS_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exports")), "colleges_export_2026-11-29 (1).xlsx")
DB_B = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data/swarm_master_progress.db")
UNIFIED_DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data/unified_master.db")

def clean(v):
    if v is None or pd.isna(v):
        return None
    s = str(v).strip()
    return s if s else None

def execute_merge():
    print("[*] Loading Dataset A (colleges_export_2026-11-29 (1).xlsx)...")
    df_a = pd.read_excel(FILE_A, sheet_name="Colleges", engine="openpyxl")
    print(f"Loaded Dataset A: {len(df_a):,} rows.")

    print("[*] Loading Dataset B from SQLite Vault...")
    conn_b = sqlite3.connect(DB_B)
    df_b = pd.read_sql_query("SELECT * FROM enriched_colleges", conn_b)
    conn_b.close()
    print(f"Loaded Dataset B: {len(df_b):,} rows.")

    # Create mapping dictionaries for fast deterministic lookup
    # Dataset B records indexed by college_id
    b_records = {}
    for r in df_b.to_dict(orient="records"):
        b_records[r["college_id"]] = r

    # Dataset A records indexed by College ID
    a_records = {}
    for r in df_a.to_dict(orient="records"):
        a_records[r["College ID"]] = r

    all_college_ids = sorted(list(set(a_records.keys()).union(set(b_records.keys()))))
    print(f"[*] Total unique College IDs across both sets: {len(all_college_ids):,}")

    merged_rows = []
    tier_1_count = 0
    tier_2_count = 0

    for cid in all_college_ids:
        in_a = cid in a_records
        in_b = cid in b_records

        if in_a:
            rec_a = a_records[cid]
            rec_b = b_records.get(cid, {})

            # Dataset A strictly wins as gold-standard email authority
            # Preserve enriched fields from B (phone, contact name/desig, landline, source_url)
            row = {
                "college_id": cid,
                "aishe_code": clean(rec_a.get("AISHE Code")) or clean(rec_b.get("aishe_code")),
                "merge_source_tier": "TIER_1_NOV29_GOLD",
                "name": clean(rec_a.get("Name")) or clean(rec_b.get("name")),
                "state": clean(rec_a.get("State")) or clean(rec_b.get("state")),
                "district": clean(rec_a.get("District")) or clean(rec_b.get("district")),
                "location": clean(rec_a.get("Location")) or clean(rec_b.get("location")),
                "website": clean(rec_a.get("Website")) or clean(rec_b.get("website")),
                "college_types": clean(rec_a.get("College Types")) or clean(rec_b.get("college_types")),
                "standalone_type": clean(rec_a.get("Standalone Type")) or clean(rec_b.get("standalone_type")),
                "management": clean(rec_a.get("Management")) or clean(rec_b.get("management")),
                "contact_person_name": clean(rec_b.get("contact_person_name")),
                "contact_designation": clean(rec_b.get("contact_designation")),
                "primary_mobile": clean(rec_b.get("primary_mobile")),
                "secondary_mobile": clean(rec_b.get("secondary_mobile")),
                "landline_number": clean(rec_b.get("landline_number")),
                "emails": clean(rec_a.get("Emails")),
                "verified_emails": clean(rec_a.get("Verified Emails")),
                "email_confidence": clean(rec_a.get("Email Confidence")) or "[high]",
                "email_check_status": clean(rec_a.get("Email Check Status")),
                "verification_source_url": clean(rec_b.get("verification_source_url")),
            }
            tier_1_count += 1
        else:
            # Exclusively in Dataset B (Tier 2)
            rec_b = b_records[cid]
            row = {
                "college_id": cid,
                "aishe_code": clean(rec_b.get("aishe_code")),
                "merge_source_tier": "TIER_2_85K_MASTER_ENRICHED",
                "name": clean(rec_b.get("name")),
                "state": clean(rec_b.get("state")),
                "district": clean(rec_b.get("district")),
                "location": clean(rec_b.get("location")),
                "website": clean(rec_b.get("website")),
                "college_types": clean(rec_b.get("college_types")),
                "standalone_type": clean(rec_b.get("standalone_type")),
                "management": clean(rec_b.get("management")),
                "contact_person_name": clean(rec_b.get("contact_person_name")),
                "contact_designation": clean(rec_b.get("contact_designation")),
                "primary_mobile": clean(rec_b.get("primary_mobile")),
                "secondary_mobile": clean(rec_b.get("secondary_mobile")),
                "landline_number": clean(rec_b.get("landline_number")),
                "emails": clean(rec_b.get("verified_emails")),
                "verified_emails": clean(rec_b.get("verified_emails")),
                "email_confidence": "[high]" if rec_b.get("verified_emails") else None,
                "email_check_status": clean(rec_b.get("email_check_status")),
                "verification_source_url": clean(rec_b.get("verification_source_url")),
            }
            tier_2_count += 1

        merged_rows.append(row)

    print(f"[+] Merged rows: {len(merged_rows):,} (Tier 1 Gold: {tier_1_count:,}, Tier 2 Master: {tier_2_count:,})")

    # Save to SQLite unified staging database
    if os.path.exists(UNIFIED_DB):
        os.remove(UNIFIED_DB)

    conn_u = sqlite3.connect(UNIFIED_DB)
    cur = conn_u.cursor()
    cur.execute("""
        CREATE TABLE unified_colleges (
            college_id INTEGER PRIMARY KEY,
            aishe_code TEXT,
            merge_source_tier TEXT,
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
            emails TEXT,
            verified_emails TEXT,
            email_confidence TEXT,
            email_check_status TEXT,
            verification_source_url TEXT,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cur.execute("CREATE INDEX idx_u_pm ON unified_colleges(primary_mobile)")
    cur.execute("CREATE INDEX idx_u_tier ON unified_colleges(merge_source_tier)")

    print("[*] Inserting unified records into SQLite staging table...")
    df_merged = pd.DataFrame(merged_rows)
    df_merged.to_sql("unified_colleges", conn_u, if_exists="append", index=False)
    conn_u.commit()
    conn_u.close()
    print("[+] Unified master staging database successfully initialized.")

if __name__ == "__main__":
    execute_merge()
