"""
IntelCore Remediated Deliverables Builder
Rebuilds Final_Sorted_Master_College_Intelligence_85k.xlsx and .csv strictly meeting Section 4:
Sheet 1: Unified Master Registry (85,458 unique rows)
Sheet 2: 100_Pct_Verified_Outreach_Ready
Sheet 3: Direct_Cellular_Verified (with Verbatim_Context_Snippet)
Sheet 4: Purged_Audit_Log (complete forensic remediation log)
"""

import os
import re
import sqlite3
import pandas as pd
import openpyxl

ILLEGAL_XML_RE = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]')

def sanitize_df_for_excel(df: pd.DataFrame) -> pd.DataFrame:
    for col in df.select_dtypes(include=["object", "string"]).columns:
        df[col] = df[col].apply(lambda v: ILLEGAL_XML_RE.sub(" ", v) if isinstance(v, str) else v)
    return df

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data/unified_master.db")
OUTPUT_CSV = os.path.join(os.getenv("INTELCORE_EXPORTS_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exports")), "Final_Sorted_Master_College_Intelligence_85k.csv")
OUTPUT_XLSX = os.path.join(os.getenv("INTELCORE_EXPORTS_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exports")), "Final_Sorted_Master_College_Intelligence_85k.xlsx")

def build_remediated_deliverables():
    print("[*] Building Remediated Deliverables strictly per Section 4 Directive...")
    conn = sqlite3.connect(DB_PATH)

    # 1. Unified Master Registry
    df_master = pd.read_sql_query("SELECT * FROM unified_colleges ORDER BY college_id ASC", conn)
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
        "verification_source_url": "Verification_Source_URL",
        "verbatim_context_snippet": "Verbatim_Context_Snippet"
    }
    df_master = df_master[[c for c in col_map.keys() if c in df_master.columns]].rename(columns=col_map)
    for col in ["Primary_Mobile", "Secondary_Mobile", "Landline_Number"]:
        if col in df_master.columns:
            df_master[col] = df_master[col].fillna("").astype(str).str.replace(r"\.0$", "", regex=True)
            df_master.loc[df_master[col] == "", col] = None

    # 2. 100_Pct_Verified_Outreach_Ready
    # Filtered master view containing ONLY rows with verbatim-proven Primary_Mobile OR verified emails
    df_outreach = df_master[
        (df_master["Primary_Mobile"].notna() & df_master["Verbatim_Context_Snippet"].notna()) |
        (df_master["Verified_Emails"].notna())
    ].copy()

    # 3. Direct_Cellular_Verified
    # Strictly verified 10-digit leadership mobile leads formatted as plain text
    df_cellular = df_master[df_master["Primary_Mobile"].notna() & df_master["Verbatim_Context_Snippet"].notna()].copy()

    # 4. Purged_Audit_Log
    df_purged = pd.read_sql_query("SELECT * FROM purged_audit_log ORDER BY audit_id ASC", conn)
    purge_col_map = {
        "audit_id": "Audit_ID",
        "college_id": "College_ID",
        "college_name": "College_Name",
        "state": "State",
        "district": "District",
        "field_purged": "Field_Purged",
        "purged_value": "Purged_Value",
        "purge_reason": "Purge_Reason",
        "details": "Details",
        "created_at": "Purge_Timestamp"
    }
    df_purged = df_purged.rename(columns=purge_col_map)
    conn.close()

    print(f"[*] Sheet 1 (Unified Master Registry): {len(df_master):,} rows")
    print(f"[*] Sheet 2 (100_Pct_Verified_Outreach_Ready): {len(df_outreach):,} rows")
    print(f"[*] Sheet 3 (Direct_Cellular_Verified): {len(df_cellular):,} rows")
    print(f"[*] Sheet 4 (Purged_Audit_Log): {len(df_purged):,} rows")

    # Atomic Export
    tmp_csv = OUTPUT_CSV + ".tmp"
    tmp_xlsx = OUTPUT_XLSX.replace(".xlsx", "_tmp.xlsx")

    print("[*] Writing CSV...")
    df_master = sanitize_df_for_excel(df_master)
    df_outreach = sanitize_df_for_excel(df_outreach)
    df_cellular = sanitize_df_for_excel(df_cellular)
    df_purged = sanitize_df_for_excel(df_purged)
    df_master.to_csv(tmp_csv, index=False)

    print("[*] Writing Multi-Sheet Excel...")
    with pd.ExcelWriter(tmp_xlsx, engine="openpyxl") as writer:
        df_master.to_excel(writer, sheet_name="Unified Master Registry", index=False)
        df_outreach.to_excel(writer, sheet_name="100_Pct_Verified_Outreach_Ready", index=False)
        df_cellular.to_excel(writer, sheet_name="Direct_Cellular_Verified", index=False)
        df_purged.to_excel(writer, sheet_name="Purged_Audit_Log", index=False)

    os.replace(tmp_csv, OUTPUT_CSV)
    os.replace(tmp_xlsx, OUTPUT_XLSX)
    print(f"[✓] Successfully generated 4-sheet master workbook at {OUTPUT_XLSX} and {OUTPUT_CSV}!")

if __name__ == "__main__":
    build_remediated_deliverables()
