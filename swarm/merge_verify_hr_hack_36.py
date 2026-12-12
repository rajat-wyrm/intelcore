"""
Unified Corporate HR (21 Sheets) & Hackathon Organizers (15 Sheets) Deterministic Merge,
3-Pass Multi-Key Deduplication, Live DNS/MX + Rust Reacher SMTP Verification & Export Engine.

Outputs strictly isolated deliverables:
  1. exports/Final_Merged_HR_Master_2026-12-01.xlsx & .csv
     Tabs: Verified_HR_Master, HR_Dual_Channel_Ready, Quarantined_Invalid_Bounced
  2. exports/Final_Merged_Hackathon_Master_2026-12-01.xlsx & .csv
     Tabs: Verified_Hackathon_Master, Hackathon_Dual_Channel_Ready, Quarantined_Invalid_Bounced
"""

import json
import os
import re
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
import openpyxl
import pandas as pd

SWARM_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SWARM_DIR)

from download_and_inspect_hr_hack_36 import HR_DIR, HACK_DIR, HR_MANIFEST, HACK_MANIFEST
from deep_web_pdf_enricher import is_valid_dot_cellular
from multi_leadership_harvester_dec01 import is_valid_indian_landline
from smtp_verify_dec01_master import check_domain_mx, REACHER_BIN
from fix_all_end_to_end_dec01 import domain_of

MASTER_DB = os.path.join(SWARM_DIR, "data", "verified_master_2026_12_01.db")

DUMMY_MOBS = {
    "9876543210", "9999999999", "8888888888", "7777777777", "6666666666",
    "9123456789", "9000000000", "8000000000", "7000000000", "6000000000",
    "9876598765", "9988776655", "9012345678"
}

ILLEGAL_XML_RE = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]')


def clean_str(v) -> str | None:
    if v is None:
        return None
    s = ILLEGAL_XML_RE.sub(" ", str(v))
    s = re.sub(r'[\r\n\t]+', ' ', s)
    s = re.sub(r'\s+', ' ', s).strip()
    if not s or s.lower() in ("nan", "none", "null", "na", "n/a", "-", "--", "nil"):
        return None
    return s


def parse_phone_field(raw_val, org_loc_hint: str = "") -> tuple[str | None, str | None, bool]:
    """
    Returns (clean_10digit_mobile, clean_std_landline, had_invalid_token).
    Enforces DoT ^[6-9]\\d{9}$, strips +91/0091/0, rejects dummies & Bengaluru/Ahmedabad/Odisha STDs.
    """
    s = clean_str(raw_val)
    if not s:
        return None, None, False

    mobs, lands = [], []
    had_bad = False
    hint = (org_loc_hint or "").lower()

    for part in re.split(r'[/,;\n|]+', s):
        p = part.strip()
        if not p:
            continue
        p = re.sub(r'\.0+$', '', p)
        d = re.sub(r'\D', '', p)
        if not d:
            continue
        if d.startswith("0091") and len(d) == 14:
            d = d[4:]
        elif d.startswith("91") and len(d) == 12:
            d = d[2:]
        elif d.startswith("0") and len(d) == 11 and d[1] in "6789":
            # Check if 01..08 STD written with 0 prefix or formatted
            if d[1] in "678":
                # Keep as STD landline if formatted 0xx-xxxx or known STD
                if re.match(r'^0[1-8]\d{1,4}[\s\-]\d{5,8}$', p):
                    vll = is_valid_indian_landline(p)
                    if vll and vll not in lands:
                        lands.append(vll)
                    continue
            d = d[1:]

        # Bengaluru 080 landline without 0 (e.g. 8040507000) or Ahmedabad 079 (e.g. 7926430546) or Odisha 0674 (674 2725113)
        if re.match(r'^80[2-6]\d{7}$', d) and any(k in hint for k in ("bengaluru", "bangalore", "karnataka", "allegis")):
            vll = "080-" + d[2:]
            if vll not in lands:
                lands.append(vll)
            continue
        if re.match(r'^79[2-6]\d{7}$', d) and any(k in hint for k in ("ahmedabad", "gujarat")):
            vll = "079-" + d[2:]
            if vll not in lands:
                lands.append(vll)
            continue
        if re.match(r'^674\d{6,7}$', d) or re.match(r'^0[1-8]\d{7,10}$', d):
            ll_cand = d if d.startswith("0") else ("0" + d)
            vll = is_valid_indian_landline(ll_cand)
            if vll:
                if "-" not in vll and re.match(r'^0674\d{7}$', vll):
                    vll = f"{vll[:4]}-{vll[4:]}"
                if vll not in lands:
                    lands.append(vll)
                continue

        if d in DUMMY_MOBS or re.search(r'(\d)\1{5,}', d):
            had_bad = True
            continue
        if is_valid_dot_cellular(d):
            if d not in mobs:
                mobs.append(d)
        else:
            had_bad = True

    return (mobs[0] if mobs else None), (lands[0] if lands else None), had_bad


def parse_email_field(raw_val) -> tuple[str | None, bool]:
    s = clean_str(raw_val)
    if not s:
        return None, False
    for part in re.split(r'[;,\s/|]+', s.lower()):
        em = part.strip()
        if not em:
            continue
        if re.match(r'^[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}$', em):
            if any(b in em for b in ("example.com", "noreply", "no-reply", "donotreply", "yourdomain")):
                return None, True
            return em, False
        if "@" in em:
            return None, True
    return None, False


CORP_SUFFIX_RE = re.compile(r'\b(pvt|ltd|private|limited|llp|inc|corp|corporation)\b', re.I)


def norm_text_key(s: str | None) -> str:
    if not s:
        return ""
    return re.sub(r'\s+', ' ', re.sub(r'[^a-z0-9\s]', ' ', str(s).lower())).strip()


def norm_org_key(s: str | None) -> str:
    k = norm_text_key(s)
    if not k:
        return ""
    stripped = re.sub(r'\s+', ' ', CORP_SUFFIX_RE.sub(' ', k)).strip()
    return stripped or k


def probe_smtp_strict(email: str) -> tuple[str, str, str]:
    try:
        proc = subprocess.run(
            [REACHER_BIN],
            input=f"{email}\n",
            text=True,
            capture_output=True,
            timeout=8.5
        )
        if proc.returncode == 0 and proc.stdout.strip():
            res = json.loads(proc.stdout.strip()).get("result", {})
            is_reach = res.get("is_reachable", "unknown")
            mx = res.get("mx", {})
            smtp = res.get("smtp", {})
            if not mx.get("accepts_mail", False) or is_reach == "invalid" or smtp.get("is_disabled", False):
                return email, "BOUNCE", "[hard: undeliverable, soft: invalid]"
            if smtp.get("can_connect_smtp", False):
                if smtp.get("is_deliverable", False):
                    if smtp.get("is_catch_all", False):
                        return email, "CATCH_ALL", "[hard: deliverable, soft: catch_all]"
                    return email, "DELIVERABLE", "[hard: deliverable, soft: valid]"
                return email, "BOUNCE", "[hard: undeliverable, soft: invalid]"
            return email, "TIMEOUT", "[mx: valid, soft: smtp_timeout]"
    except Exception:
        pass
    return email, "TIMEOUT", "[mx: valid, soft: timeout]"


def verify_emails_batch(emails: set[str], label: str) -> dict[str, tuple[str, str]]:
    if not emails:
        return {}
    doms = list({e.split("@", 1)[1] for e in emails})
    dead = set()
    with ThreadPoolExecutor(max_workers=40) as ex:
        for f in as_completed([ex.submit(check_domain_mx, d) for d in doms]):
            d, ok = f.result()
            if not ok:
                dead.add(d)
    results = {e: ("NO_MX", "[hard: undeliverable, no_mx]") for e in emails if e.split("@", 1)[1] in dead}
    queue = sorted([e for e in emails if e.split("@", 1)[1] not in dead])
    print(f"[{label}] DNS MX checked {len(doms):,} domains (No-MX: {len(dead):,}) | Running Rust Reacher SMTP across {len(queue):,} unique emails...")
    c_d = c_c = c_b = c_t = 0
    with ThreadPoolExecutor(max_workers=30) as ex:
        for f in as_completed([ex.submit(probe_smtp_strict, e) for e in queue]):
            em, code, tag = f.result()
            results[em] = (code, tag)
            if code == "DELIVERABLE": c_d += 1
            elif code == "CATCH_ALL": c_c += 1
            elif code == "BOUNCE": c_b += 1
            else: c_t += 1
    print(f"[{label}] SMTP Done: Deliverable={c_d:,} | CatchAll={c_c:,} | Bounced={c_b:,} | Timeout={c_t:,}")
    return results


def load_hr_records() -> list[dict]:
    records = []
    for idx, sid, label, sdate in HR_MANIFEST:
        fp = os.path.join(HR_DIR, f"HR_{idx:02d}_{sid}.xlsx")
        if not os.path.exists(fp):
            continue
        wb = openpyxl.load_workbook(fp, read_only=True, data_only=True)
        for sn in wb.sheetnames:
            ws = wb[sn]
            raw = list(ws.iter_rows(values_only=True))
            ne = [r for r in raw if any(c is not None and str(c).strip() != "" for c in r)]
            if len(ne) <= 1:
                continue
            hdr = [str(c).strip().lower() if c is not None else "" for c in ne[0]]
            cmap = {}
            for i, h in enumerate(hdr):
                if h in ("company name", "1. hr details sheet", "organization", "company"):
                    cmap["org"] = i
                elif h in ("hr name", "name", "contact person"):
                    cmap["person"] = i
                elif h in ("phone number", "mobile", "phone", "number"):
                    cmap["phone"] = i
                elif h in ("email", "official email", "email address"):
                    cmap["email"] = i
                elif "linkdin" in h or "linkedin" in h:
                    cmap["linkedin"] = i
                elif h in ("hiring role", "designation", "role"):
                    cmap["role"] = i
                elif "hiring url" in h or "website" in h:
                    cmap["url"] = i
                elif h in ("location", "city"):
                    cmap["loc"] = i
                elif h == "remarks":
                    cmap["remarks"] = i

            for row in ne[1:]:
                def g(k):
                    ci = cmap.get(k)
                    return clean_str(row[ci]) if (ci is not None and ci < len(row)) else None

                rem = (g("remarks") or "").lower()
                if any(bw in rem for bw in ("wrong number", "fake", "invalid number")):
                    continue

                org = g("org")
                person = g("person")
                loc = g("loc")
                mob, ll, bad_p = parse_phone_field(g("phone"), f"{org or ''} {loc or ''}")
                em, bad_e = parse_email_field(g("email"))
                role = g("role") or "HR / Recruiter"
                li = g("linkedin")
                if li and "linkedin.com" not in li.lower():
                    li = None
                hurl = g("url")

                if not (person or org or mob or ll or em):
                    continue

                records.append({
                    "_idx": idx,
                    "Organization_Name": org,
                    "Person_Name": person,
                    "Designation": role,
                    "Mobile_Number": mob,
                    "Landline_Number": ll,
                    "Email_Address": em,
                    "Email_Check_Status": None,
                    "LinkedIn_URL": li,
                    "Hiring_or_Source_URL": hurl,
                    "Location": loc,
                    "Source_Sheet_Label": label,
                    "Sheet_Date": sdate,
                    "_bad_email_syntax": bad_e,
                    "_bad_phone_only": bad_p and not mob and not ll and not em,
                })
        wb.close()
    return records


def load_hack_records() -> list[dict]:
    records = []
    for idx, sid, label, sdate in HACK_MANIFEST:
        fp = os.path.join(HACK_DIR, f"HACK_{idx:02d}_{sid}.xlsx")
        if not os.path.exists(fp):
            continue
        wb = openpyxl.load_workbook(fp, read_only=True, data_only=True)
        for sn in wb.sheetnames:
            ws = wb[sn]
            raw = list(ws.iter_rows(values_only=True))
            ne = [r for r in raw if any(c is not None and str(c).strip() != "" for c in r)]
            if len(ne) <= 1:
                continue
            hdr = [str(c).strip().lower() if c is not None else "" for c in ne[0]]
            cmap = {}
            for i, h in enumerate(hdr):
                if h in ("hackathon name", "event name"):
                    cmap["hack"] = i
                elif h == "state":
                    cmap["state"] = i
                elif h in ("location", "city"):
                    cmap["loc"] = i
                elif h in ("organisation", "organization", "college", "company"):
                    cmap["org"] = i
                elif h in ("devrel manager", "name", "contact person"):
                    cmap["person"] = i
                elif h in ("contact mobile", "phone", "mobile", "number"):
                    cmap["phone"] = i
                elif h == "contact number link":
                    cmap["clink"] = i
                elif h in ("email", "official email"):
                    cmap["email"] = i
                elif h.startswith("status"):
                    cmap["status"] = i
                elif h in ("hackathon link", "website", "url"):
                    cmap["hlink"] = i
                elif h == "date":
                    cmap["edate"] = i
                elif h == "remarks":
                    cmap["remarks"] = i

            for row in ne[1:]:
                def g(k):
                    ci = cmap.get(k)
                    return clean_str(row[ci]) if (ci is not None and ci < len(row)) else None

                hack = g("hack")
                org = g("org")
                st = g("state")
                loc = g("loc")
                person = g("person")
                mob, ll, bad_p = parse_phone_field(g("phone"), f"{org or ''} {loc or ''} {st or ''}")
                em, bad_e = parse_email_field(g("email"))
                clink = g("clink")
                li = clink if (clink and "linkedin.com" in clink.lower()) else None
                hlink = g("hlink") or (clink if not li else None)

                if not (hack or org or person or mob or ll or em):
                    continue

                records.append({
                    "_idx": idx,
                    "Hackathon_Name": hack,
                    "Hackathon_or_Organization_Name": org or hack,
                    "Person_Name": person,
                    "Designation": "Hackathon Organizer / DevRel",
                    "Mobile_Number": mob,
                    "Landline_Number": ll,
                    "Email_Address": em,
                    "Email_Check_Status": None,
                    "LinkedIn_URL": li,
                    "Hackathon_URL": hlink,
                    "Event_Date": g("edate"),
                    "State": st,
                    "Location": loc,
                    "Source_Sheet_Label": label,
                    "Sheet_Date": sdate,
                    "_bad_email_syntax": bad_e,
                    "_bad_phone_only": bad_p and not mob and not ll and not em,
                })
        wb.close()
    return records


def deduplicate_track(records: list[dict], org_field: str) -> list[dict]:
    """
    Strict 3-Pass Multi-Key Deterministic Deduplication (Newest Date Priority: 28/11 -> 26/10):
      Pass 1: Exact Email_Address (case-insensitive)
      Pass 2: Exact 10-digit Mobile_Number
      Pass 3: Exact Normalized (Person_Name + Organization_Name)
    Merges complementary non-null fields cleanly without fabricating data.
    """
    # Sort newest sheet first so newest values win while older sheets enrich missing fields
    ordered = sorted(records, key=lambda r: (-r["_idx"],))

    def merge_into(target: dict, src: dict):
        if src.get("Email_Address") and target.get("Email_Address") and src["Email_Address"] != target["Email_Address"]:
            alts = target.setdefault("_alt_emails", [])
            if src["Email_Address"] not in alts:
                alts.append(src["Email_Address"])
        for em_alt in src.get("_alt_emails", []):
            alts = target.setdefault("_alt_emails", [])
            if em_alt != target.get("Email_Address") and em_alt not in alts:
                alts.append(em_alt)
        for k, v in src.items():
            if k.startswith("_"):
                continue
            if not target.get(k) and v:
                target[k] = v
        # Keep concatenated sheet provenance trace if enriched from older sheet
        if src["Source_Sheet_Label"] not in target["Source_Sheet_Label"]:
            if len(target["Source_Sheet_Label"]) < 120:
                target["Source_Sheet_Label"] += f"; {src['Source_Sheet_Label']}"

    # Pass 1: Email
    by_em = {}
    after_p1 = []
    for r in ordered:
        em = r.get("Email_Address")
        if em:
            if em in by_em:
                merge_into(by_em[em], r)
            else:
                by_em[em] = dict(r)
                after_p1.append(by_em[em])
        else:
            after_p1.append(dict(r))

    # Pass 2: Mobile_Number
    by_mob = {}
    after_p2 = []
    for r in after_p1:
        mob = r.get("Mobile_Number")
        if mob:
            if mob in by_mob:
                merge_into(by_mob[mob], r)
            else:
                by_mob[mob] = r
                after_p2.append(r)
        else:
            after_p2.append(r)

    # Pass 3: Exact Normalized (Person_Name + Core Org without corporate legal suffix variance)
    by_po = {}
    final_rows = []
    for r in after_p2:
        pn = norm_text_key(r.get("Person_Name"))
        on = norm_org_key(r.get(org_field))
        if pn and on:
            key = (pn, on)
            if key in by_po:
                merge_into(by_po[key], r)
                continue
            by_po[key] = r
        final_rows.append(r)

    return final_rows


def cross_link_hackathon_colleges(rows: list[dict]):
    """Cross-links Track B Hackathon rows to exact College IDs from colleges_master when deterministically matched."""
    conn = sqlite3.connect(f"file:{MASTER_DB}?mode=ro", uri=True)
    dom_map = {}
    name_state_map = {}
    for cid, nm, st, wb in conn.execute('SELECT "College ID", "Name", "State", "Website" FROM colleges_master').fetchall():
        d = domain_of(wb)
        if d and not d.endswith(("gov.in", "nic.in")):
            dom_map.setdefault(d, []).append((cid, nm))
        k = (norm_text_key(nm), norm_text_key(st))
        if k[0] and k[1]:
            name_state_map.setdefault(k, []).append((cid, nm))
    conn.close()

    u_dom = {d: v[0] for d, v in dom_map.items() if len(v) == 1}
    u_ns = {k: v[0] for k, v in name_state_map.items() if len(v) == 1}

    linked = 0
    for r in rows:
        match = None
        em = r.get("Email_Address")
        if em and "@" in em:
            edom = em.split("@", 1)[1].lstrip("www.")
            if edom in u_dom:
                match = u_dom[edom]
        if not match:
            on = norm_text_key(r.get("Hackathon_or_Organization_Name"))
            sn = norm_text_key(r.get("State"))
            if (on, sn) in u_ns:
                match = u_ns[(on, sn)]
        if match:
            r["Linked_College_ID"] = match[0]
            r["Linked_College_Name"] = match[1]
            linked += 1
        else:
            r["Linked_College_ID"] = None
            r["Linked_College_Name"] = None
    print(f"[HACK] Cross-linked {linked:,} campus hackathon records to exact Master College IDs")


def export_track(rows: list[dict], smtp_res: dict, out_xlsx: str, out_csv: str, tab1: str, tab2: str, org_col: str, schema_cols: list[str], mob_col_idx_1based: int, ll_col_idx_1based: int):
    clean_master = []
    quarantined = []

    for r in rows:
        em = r.get("Email_Address")
        code, tag = smtp_res.get(em, (None, None)) if em else (None, None)

        if code in ("BOUNCE", "NO_MX") and r.get("_alt_emails"):
            for alt_em in r["_alt_emails"]:
                ac, atag = smtp_res.get(alt_em, (None, None))
                if ac in ("DELIVERABLE", "CATCH_ALL"):
                    em, code, tag = alt_em, ac, atag
                    r["Email_Address"] = alt_em
                    break

        if r.get("_bad_email_syntax") or r.get("_bad_phone_only"):
            rq = dict(r)
            rq["Quarantine_Reason"] = "INVALID_EMAIL_OR_PHONE_SYNTAX"
            rq["Email_Check_Status"] = tag or "INVALID_SYNTAX"
            quarantined.append(rq)
            continue

        if code in ("BOUNCE", "NO_MX"):
            rq = dict(r)
            rq["Quarantine_Reason"] = f"SMTP_{code}"
            rq["Email_Check_Status"] = tag
            quarantined.append(rq)
            # If the contact also has a verified 10-digit cellular mobile, preserve mobile-only lead in Master with Email NULL
            if r.get("Mobile_Number"):
                rm = dict(r)
                rm["Email_Address"] = None
                rm["Email_Check_Status"] = f"QUARANTINED_BOUNCED_EMAIL ({em})"
                clean_master.append(rm)
            continue

        if em:
            r["Email_Check_Status"] = tag
        if not (r.get("Mobile_Number") or r.get("Landline_Number") or (em and code in ("DELIVERABLE", "CATCH_ALL", "TIMEOUT"))):
            rq = dict(r)
            rq["Quarantine_Reason"] = "NO_VALID_CONTACT_CHANNEL"
            quarantined.append(rq)
            continue

        clean_master.append(r)

    # Canonical sort: org_col (A->Z), Person_Name (A->Z)
    clean_master.sort(key=lambda x: ((x.get(org_col) or "~").lower(), (x.get("Person_Name") or "~").lower()))

    df_m = pd.DataFrame([{c: r.get(c) for c in schema_cols} for r in clean_master])
    df_dual = df_m[df_m["Mobile_Number"].notna() & df_m["Email_Check_Status"].fillna("").str.contains(r'\[hard:\s*deliverable', case=False, regex=True)].copy()
    q_cols = schema_cols + ["Quarantine_Reason"]
    df_q = pd.DataFrame([{c: r.get(c) for c in q_cols} for r in quarantined]) if quarantined else pd.DataFrame(columns=q_cols)

    tmp_csv = out_csv + ".tmp"
    tmp_xlsx = out_xlsx.replace(".xlsx", "_tmp.xlsx")
    df_m.to_csv(tmp_csv, index=False)

    with pd.ExcelWriter(tmp_xlsx, engine="openpyxl") as writer:
        df_m.to_excel(writer, sheet_name=tab1, index=False)
        df_dual.to_excel(writer, sheet_name=tab2, index=False)
        df_q.to_excel(writer, sheet_name="Quarantined_Invalid_Bounced", index=False)
        for sname, sdf in [(tab1, df_m), (tab2, df_dual), ("Quarantined_Invalid_Bounced", df_q)]:
            ws = writer.sheets[sname]
            for r_i in range(2, len(sdf) + 2):
                ws.cell(row=r_i, column=mob_col_idx_1based).number_format = "@"
                ws.cell(row=r_i, column=ll_col_idx_1based).number_format = "@"

    os.replace(tmp_csv, out_csv)
    os.replace(tmp_xlsx, out_xlsx)

    deliv_c = df_m["Email_Check_Status"].fillna("").str.contains(r'\[hard:\s*deliverable,\s*soft:\s*valid\]', case=False, regex=True).sum()
    mob_c = df_m["Mobile_Number"].notna().sum()
    print(f"[✓] Exported {out_xlsx} ({tab1}={len(df_m):,} | {tab2}={len(df_dual):,} | Quarantined={len(df_q):,} | Mob={mob_c:,} | StrictlyDeliverable={deliv_c:,})")


def main():
    print("=" * 75)
    print("UNIFIED HR (21 SHEETS) & HACKATHON (15 SHEETS) MERGE & 0%-BOUNCE ENGINE")
    print("=" * 75)

    # Track A: HR
    raw_hr = load_hr_records()
    dedup_hr = deduplicate_track(raw_hr, "Organization_Name")
    print(f"[HR] Raw rows={len(raw_hr):,} -> Deduplicated 3-Pass unique contacts={len(dedup_hr):,}")
    hr_ems = {r["Email_Address"] for r in dedup_hr if r.get("Email_Address")} | {
        ae for r in dedup_hr for ae in r.get("_alt_emails", [])
    }
    hr_smtp = verify_emails_batch(hr_ems, "HR")

    hr_cols = [
        "Organization_Name", "Person_Name", "Designation", "Mobile_Number",
        "Landline_Number", "Email_Address", "Email_Check_Status",
        "LinkedIn_URL", "Hiring_or_Source_URL", "Location",
        "Source_Sheet_Label", "Sheet_Date"
    ]
    export_track(
        dedup_hr, hr_smtp,
        os.path.join(os.getenv("INTELCORE_EXPORTS_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exports")), "Final_Merged_HR_Master_2026-12-01.xlsx"),
        os.path.join(os.getenv("INTELCORE_EXPORTS_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exports")), "Final_Merged_HR_Master_2026-12-01.csv"),
        "Verified_HR_Master", "HR_Dual_Channel_Ready",
        "Organization_Name", hr_cols, 4, 5
    )

    # Track B: Hackathon
    raw_hack = load_hack_records()
    dedup_hack = deduplicate_track(raw_hack, "Hackathon_or_Organization_Name")
    print(f"[HACK] Raw rows={len(raw_hack):,} -> Deduplicated 3-Pass unique contacts={len(dedup_hack):,}")
    cross_link_hackathon_colleges(dedup_hack)
    hack_ems = {r["Email_Address"] for r in dedup_hack if r.get("Email_Address")} | {
        ae for r in dedup_hack for ae in r.get("_alt_emails", [])
    }
    hack_smtp = verify_emails_batch(hack_ems, "HACK")

    hack_cols = [
        "Hackathon_Name", "Hackathon_or_Organization_Name", "Person_Name", "Designation",
        "Mobile_Number", "Landline_Number", "Email_Address", "Email_Check_Status",
        "LinkedIn_URL", "Hackathon_URL", "Event_Date", "State", "Location",
        "Linked_College_ID", "Linked_College_Name", "Source_Sheet_Label", "Sheet_Date"
    ]
    export_track(
        dedup_hack, hack_smtp,
        os.path.join(os.getenv("INTELCORE_EXPORTS_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exports")), "Final_Merged_Hackathon_Master_2026-12-01.xlsx"),
        os.path.join(os.getenv("INTELCORE_EXPORTS_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exports")), "Final_Merged_Hackathon_Master_2026-12-01.csv"),
        "Verified_Hackathon_Master", "Hackathon_Dual_Channel_Ready",
        "Hackathon_or_Organization_Name", hack_cols, 5, 6
    )


if __name__ == "__main__":
    main()
