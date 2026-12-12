import os
import re
import sys
import json
from collections import Counter
from urllib.parse import urlparse
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from intelcore.config import DATA_DIR, EXPORTS_DIR
from intelcore.verification.dns_mx_resolver import DnsMxResolver

SCRATCH_DIR = os.getenv("INTELCORE_SCRATCH_DIR", DATA_DIR)
ARTIFACT_DIR = os.getenv("INTELCORE_ARTIFACT_DIR", DATA_DIR)
DOWNLOADS_DIR = EXPORTS_DIR

CLUSTERS = [
    "HP_ITI",
    "HP_MECH_DIP",
    "RJ_GJ_CHEM_PRINT_DIP",
    "RJ_GJ_BSC_CHEM",
    "HR_ITI",
    "UP_ENG_HONS",
]

COLUMNS = [
    "Cluster_Tag",
    "Official_ID",
    "Institute_Name",
    "State",
    "District",
    "Verified_Course",
    "Contact_Name",
    "Contact_Role",
    "Mobile_Number",
    "Landline_Number",
    "Email_Address",
    "Verification_Source_URL",
    "Audit_Status",
]

BANNED_DOMAINS = {
    "justdial.com", "shiksha.com", "collegedunia.com", "careers360.com",
    "sulekha.com", "indiamart.com", "targetstudy.com", "jagranjosh.com",
    "getmyuni.com", "collegebatch.com", "zollege.in", "collegedekho.com",
    "way2college.com", "sarvgyan.com", "admissionkaro.com", "edufever.com",
}

FAKE_MOBILE_PATTERNS = [
    "1234567", "2345678", "3456789", "4567890", "9876543", "8765432", "0000000", "9999999",
]


def clean_str(val, default="NULL"):
    if val is None:
        return default
    s = str(val).strip()
    if not s or s.lower() in {"none", "nan", "n/a", "na", "-", "--"}:
        return default
    # Remove newlines and pipes that break CSV-compatible markdown tables
    s = re.sub(r"[\r\n\t]+", " ", s)
    s = s.replace("|", "/").strip()
    return s


def sanitize_mobile(val):
    s = clean_str(val, "NULL")
    if s == "NULL":
        return "NULL"
    # Strictly digits only after removing spaces/hyphens; must NOT fabricate +91
    digits = re.sub(r"[\s\-\(\)]", "", s)
    if digits.startswith("+91") and len(digits) == 13:
        digits = digits[3:]
    elif digits.startswith("91") and len(digits) == 12 and digits[2] in "6789":
        digits = digits[2:]
    elif digits.startswith("0") and len(digits) == 11 and digits[1] in "6789":
        digits = digits[1:]
    if not re.match(r"^[6-9]\d{9}$", digits):
        return "NULL"
    for pat in FAKE_MOBILE_PATTERNS:
        if pat in digits:
            return "NULL"
    return digits


def is_banned_url(url):
    try:
        host = urlparse(url).netloc.lower()
        return any(b in host for b in BANNED_DOMAINS)
    except Exception:
        return True


def normalize_name(name):
    s = re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()
    return s


def main():
    resolver = DnsMxResolver(timeout=4.0)
    mx_cache = {}
    all_rows = []
    dropped = Counter()

    for tag in CLUSTERS:
        path = os.path.join(SCRATCH_DIR, f"{tag}_verified.json")
        if not os.path.exists(path):
            print(f"[WARN] Missing cluster file: {path}")
            continue
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        print(f"[LOAD] {tag}: {len(data)} raw rows")

        for r in data:
            url = clean_str(r.get("Verification_Source_URL"), "NULL")
            if url == "NULL" or not url.startswith("http") or is_banned_url(url):
                dropped[f"{tag}:banned_or_bad_url"] += 1
                continue

            inst = clean_str(r.get("Institute_Name"), "NULL")
            if inst == "NULL":
                dropped[f"{tag}:missing_name"] += 1
                continue

            mob = sanitize_mobile(r.get("Mobile_Number"))
            land = clean_str(r.get("Landline_Number"), "NULL")
            email = clean_str(r.get("Email_Address"), "NULL").lower() if clean_str(r.get("Email_Address"), "NULL") != "NULL" else "NULL"

            if email != "NULL":
                email = email.replace("mailto:", "").strip()
                if not re.match(r"^[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}$", email):
                    email = "NULL"
                else:
                    dom = email.split("@")[-1]
                    if dom not in mx_cache:
                        mx_cache[dom] = resolver.resolve_mx(dom)
                    ok_mx, _ = mx_cache[dom]
                    if not ok_mx:
                        print(f"[MX_FAIL] Dropping failed email {email} for {inst}")
                        email = "NULL"

            if mob == "NULL" and land == "NULL" and email == "NULL":
                dropped[f"{tag}:no_valid_contact"] += 1
                continue

            row = {
                "Cluster_Tag": tag,
                "Official_ID": clean_str(r.get("Official_ID"), "NOT_LISTED"),
                "Institute_Name": inst,
                "State": clean_str(r.get("State"), "NULL"),
                "District": clean_str(r.get("District"), "NULL"),
                "Verified_Course": clean_str(r.get("Verified_Course"), "NULL"),
                "Contact_Name": clean_str(r.get("Contact_Name"), "NOT_PUBLISHED"),
                "Contact_Role": clean_str(r.get("Contact_Role"), "NOT_PUBLISHED"),
                "Mobile_Number": mob,
                "Landline_Number": land,
                "Email_Address": email,
                "Verification_Source_URL": url,
                "Audit_Status": "MANUAL_AND_DNS_VERIFIED",
            }
            all_rows.append(row)

    # Deduplication across Official_ID and (Cluster_Tag, normalized Institute_Name, District)
    seen_ids = set()
    seen_insts = set()
    deduped = []
    mob_counts = Counter(r["Mobile_Number"] for r in all_rows if r["Mobile_Number"] != "NULL")
    email_counts = Counter(r["Email_Address"] for r in all_rows if r["Email_Address"] != "NULL")

    for r in all_rows:
        oid = r["Official_ID"]
        if oid not in {"NOT_LISTED", "NULL"}:
            id_key = (r["Cluster_Tag"], oid.upper())
            if id_key in seen_ids:
                dropped[f"{r['Cluster_Tag']}:dup_id"] += 1
                continue
            seen_ids.add(id_key)

        inst_key = (r["Cluster_Tag"], normalize_name(r["Institute_Name"]), normalize_name(r["District"]))
        if inst_key in seen_insts:
            dropped[f"{r['Cluster_Tag']}:dup_inst"] += 1
            continue
        seen_insts.add(inst_key)

        deduped.append(r)

    print("\n=== AUDIT SUMMARY ===")
    print(f"Total verified rows: {len(deduped)}")
    print("Dropped breakdown:", dict(dropped))
    shared_mobs = {k: v for k, v in mob_counts.items() if v > 2}
    shared_emails = {k: v for k, v in email_counts.items() if v > 2}
    if shared_mobs:
        print("Shared mobiles (>2 rows):", shared_mobs)
    if shared_emails:
        print("Shared emails (>2 rows):", shared_emails)

    df = pd.DataFrame(deduped, columns=COLUMNS)
    print("\nCounts per Cluster_Tag:")
    print(df["Cluster_Tag"].value_counts())
    print(f"\nRows with Mobile: {(df['Mobile_Number'] != 'NULL').sum()}")
    print(f"Rows with Landline: {(df['Landline_Number'] != 'NULL').sum()}")
    print(f"Rows with Verified Email: {(df['Email_Address'] != 'NULL').sum()}")

    os.makedirs(DOWNLOADS_DIR, exist_ok=True)
    os.makedirs(ARTIFACT_DIR, exist_ok=True)

    for base in [DOWNLOADS_DIR, ARTIFACT_DIR]:
        csv_p = os.path.join(base, "intelcore_institutional_leads_verified_master.csv")
        xlsx_p = os.path.join(base, "intelcore_institutional_leads_verified_master.xlsx")
        df.to_csv(csv_p, index=False)
        df.to_excel(xlsx_p, index=False)

    # Write clean grouped markdown
    md_lines = []
    for tag in CLUSTERS:
        sub = df[df["Cluster_Tag"] == tag]
        if sub.empty:
            continue
        md_lines.append(f"### CLUSTER: `{tag}` ({len(sub)} Verified Records)\n")
        md_lines.append("| " + " | ".join(COLUMNS) + " |")
        md_lines.append("| " + " | ".join([":---"] * len(COLUMNS)) + " |")
        for _, row in sub.iterrows():
            vals = [str(row[c]) for c in COLUMNS]
            md_lines.append("| " + " | ".join(vals) + " |")
        md_lines.append("")

    md_path = os.path.join(ARTIFACT_DIR, "intelcore_institutional_leads_verified_master.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(md_lines))
    print(f"\nSaved deliverables to {DOWNLOADS_DIR} and {ARTIFACT_DIR}")


if __name__ == "__main__":
    main()
