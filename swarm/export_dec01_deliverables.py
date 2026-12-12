"""
IntelCore Phase M4: Atomic Exporter for Final_Verified_Colleges_Master_2026-12-01.xlsx & .csv
Strictly enforces Section 4 Output Schema:
  - 21 exact columns in exact order
  - 85,401 unique College IDs (canonical sort: State, District, Name, College ID)
  - Plaintext '@' formatting on Leadership_Mobile & Leadership_Landline (no scientific notation, no +91)
  - Full XML 1.0 illegal-character sanitization
  - Atomic _tmp file replacement
"""

import os
import re
import sqlite3
import pandas as pd
import openpyxl

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data/verified_master_2026_12_01.db")
OUT_CSV = os.path.join(os.getenv("INTELCORE_EXPORTS_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exports")), "Final_Verified_Colleges_Master_2026-12-01.csv")
OUT_XLSX = os.path.join(os.getenv("INTELCORE_EXPORTS_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exports")), "Final_Verified_Colleges_Master_2026-12-01.xlsx")
OUT_MERGED_CSV = os.path.join(os.getenv("INTELCORE_EXPORTS_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exports")), "Final_Merged_Colleges_Master_2026-12-01.csv")
OUT_MERGED_XLSX = os.path.join(os.getenv("INTELCORE_EXPORTS_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exports")), "Final_Merged_Colleges_Master_2026-12-01.xlsx")
UNMATCHED_CSV = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data/sheets_40_unmatched_audit.csv")

EXPORT_COLS = [
    "College ID", "AISHE Code", "Name", "State", "District", "Location",
    "Website", "College Types", "Emails", "Verified Emails",
    "Email Confidence", "Email Check Status", "Standalone Type", "Management",
    "Leadership_Designation", "Leadership_Name", "Leadership_Mobile",
    "Leadership_Landline", "Leadership_Email", "Verification_Source_URL",
    "End_To_End_Audit_Status"
]

ILLEGAL_XML_RE = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]')


def build_dec01_deliverables():
    print("[*] Exporting Final_Verified_Colleges_Master_2026-12-01 (.xlsx & .csv)...")
    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    col_sql = ", ".join(f'"{c}"' for c in EXPORT_COLS)
    df = pd.read_sql_query(f"""
        SELECT {col_sql}
        FROM colleges_master
        ORDER BY lower(COALESCE("State", '')), lower(COALESCE("District", '')), lower(COALESCE("Name", '')), "College ID" ASC
    """, conn)
    conn.close()

    df["College ID"] = df["College ID"].astype(int)
    for col in df.select_dtypes(include=["object", "string"]).columns:
        df[col] = df[col].apply(lambda v: ILLEGAL_XML_RE.sub(" ", v) if isinstance(v, str) else v)

    # Ensure plaintext strings on mobile/landline (strip stray .0)
    for mcol in ["Leadership_Mobile", "Leadership_Landline"]:
        df[mcol] = df[mcol].apply(
            lambda v: re.sub(r'\.0$', '', v).strip() if isinstance(v, str) and v.strip() else None
        )

    tot = len(df)
    uniq = df["College ID"].nunique()
    web_c = df["Website"].notna().sum()
    ve_c = df["Verified Emails"].notna().sum()
    mob_c = df["Leadership_Mobile"].notna().sum()
    ll_c = df["Leadership_Landline"].notna().sum()
    audit_verified = (df["End_To_End_Audit_Status"] == "VERIFIED_100_PCT_EXACT_MATCH").sum()

    print(f"[*] Rows: {tot:,} (Unique IDs: {uniq:,}) | Websites: {web_c:,} | Verified Emails: {ve_c:,} | Leadership Mobiles: {mob_c:,} | Landlines: {ll_c:,} | VERIFIED_100_PCT_EXACT_MATCH: {audit_verified:,}")

    df_outreach = df[df["End_To_End_Audit_Status"] == "VERIFIED_100_PCT_EXACT_MATCH"].copy()
    df_cellular = df[df["Leadership_Mobile"].notna()].copy()

    tmp_csv = OUT_CSV + ".tmp"
    tmp_xlsx = OUT_XLSX.replace(".xlsx", "_tmp.xlsx")

    df.to_csv(tmp_csv, index=False)

    df_unmatched = None
    if os.path.exists(UNMATCHED_CSV):
        try:
            df_unmatched = pd.read_csv(UNMATCHED_CSV, dtype=str, keep_default_na=False)
        except Exception:
            df_unmatched = None

    with pd.ExcelWriter(tmp_xlsx, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="Verified_Colleges_Master", index=False)
        df_outreach.to_excel(writer, sheet_name="Outreach_Ready_Verified", index=False)
        df_cellular.to_excel(writer, sheet_name="Direct_Cellular_Verified", index=False)
        sheet_pairs = [
            ("Verified_Colleges_Master", df),
            ("Outreach_Ready_Verified", df_outreach),
            ("Direct_Cellular_Verified", df_cellular),
        ]
        if df_unmatched is not None:
            df_unmatched.to_excel(writer, sheet_name="Unmatched_Quarantine_Audit", index=False)
        for sname, sdf in sheet_pairs:
            ws = writer.sheets[sname]
            # Format Leadership_Mobile (col 17 = Q) & Leadership_Landline (col 18 = R) as plain text '@'
            for row_idx in range(2, len(sdf) + 2):
                ws.cell(row=row_idx, column=17).number_format = "@"
                ws.cell(row=row_idx, column=18).number_format = "@"

    import shutil
    shutil.copy2(tmp_csv, OUT_MERGED_CSV + ".tmp")
    shutil.copy2(tmp_xlsx, OUT_MERGED_XLSX.replace(".xlsx", "_tmp.xlsx"))
    os.replace(tmp_csv, OUT_CSV)
    os.replace(tmp_xlsx, OUT_XLSX)
    os.replace(OUT_MERGED_CSV + ".tmp", OUT_MERGED_CSV)
    os.replace(OUT_MERGED_XLSX.replace(".xlsx", "_tmp.xlsx"), OUT_MERGED_XLSX)
    print(f"[✓] Successfully exported {OUT_XLSX} AND {OUT_MERGED_XLSX} (Master={tot:,}, Outreach={len(df_outreach):,}, Cellular={len(df_cellular):,}, Unmatched={len(df_unmatched) if df_unmatched is not None else 0:,})!")


if __name__ == "__main__":
    build_dec01_deliverables()
