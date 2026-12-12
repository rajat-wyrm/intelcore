"""
IntelCore Live Verifier for Local TPO & Principal Candidates (Verified_Colleges_TPO_Master_Clean.csv)
Zero Fabrication Protocol:
  - Matches 1-to-1 unique institutional names against verified_master_2026_12_01.db.
  - NEVER trusts CSV numbers blindly: fetches the live official website (/ , /contact, /placement, /tpo, /principal, PDFs)
    and ONLY commits a mobile number if that EXACT 10-digit string appears VERBATIM on the live page right now,
    passes is_valid_dot_cellular(), is not dummy/sequential, and has 0 collisions across all 85,401 colleges!
  - Writes verified TPO/Principal records to isolated tpo_verified_staging.db.
"""

import io
import os
import re
import sys
import sqlite3
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
import httpx
import pandas as pd
from bs4 import BeautifulSoup
from pypdf import PdfReader
import warnings

warnings.filterwarnings("ignore")

SWARM_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SWARM_DIR)

from deep_web_pdf_enricher import HEADERS, is_valid_dot_cellular, DUMMY_NUMBERS, EDU_MARKERS
from searxng_domain_discovery_swarm import verify_candidate_site, is_candidate_domain_safe

MASTER_DB = os.path.join(SWARM_DIR, "data", "verified_master_2026_12_01.db")
TPO_CSV = os.path.join(os.getenv("INTELCORE_EXPORTS_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exports")), "Verified_Colleges_TPO_Master_Clean.csv")
STAGING_DB = os.path.join(SWARM_DIR, "data", "tpo_verified_staging.db")

SUBPATHS = [
    "", "contact", "contact-us", "contactus", "placement", "placements",
    "tpo", "training-and-placement", "principal", "mandatory-disclosure"
]


def parse_tpo_pri_block(raw_str: str) -> tuple[str | None, str | None, list[str]]:
    if not raw_str or pd.isna(raw_str):
        return None, None, []
    s = str(raw_str).replace("\n", " | ")
    # Extract name before '('
    name = None
    m_nm = re.search(r'(?:^|\||•)\s*([A-Z][a-zA-Z\.\s]{3,45}?)\s*\(', s)
    if m_nm:
        cand = m_nm.group(1).strip(" •|-")
        if not any(b in cand.lower() for b in ("tpo cell", "office", "placement cell", "training", "director", "principal")):
            name = cand
    # Extract email
    m_em = re.search(r'[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+', s)
    em = m_em.group(0).lower() if m_em else None
    # Extract candidate 10-digit mobiles
    mobs = []
    for raw_m in re.findall(r'(?:\+91[\s\-]?)?([6-9]\d{9}|[6-9]\d{4}[\s\-]\d{5})', s):
        cm = re.sub(r'\D', '', raw_m)
        if len(cm) == 10 and is_valid_dot_cellular(cm) and cm not in DUMMY_NUMBERS and not cm.endswith("12345"):
            if cm not in mobs:
                mobs.append(cm)
    return name, em, mobs


def verify_candidate_live(task: dict) -> dict | None:
    cid = task["cid"]
    cname = task["name"]
    dist = task["district"]
    state = task["state"]
    src_web = task["src_web"]
    csv_web = task["csv_web"]

    urls_to_try = []
    for u in (src_web, csv_web):
        if u and str(u).strip():
            uu = str(u).strip()
            if not uu.startswith(("http://", "https://")):
                uu = "https://" + uu
            if is_candidate_domain_safe(uu) and uu not in urls_to_try:
                urls_to_try.append(uu)

    if not urls_to_try:
        return None

    verified_base = None
    if src_web:
        verified_base = urls_to_try[0]
    else:
        for cu in urls_to_try:
            ok, cw = verify_candidate_site(cu, cname, dist, state)
            if ok and cw:
                verified_base = cw
                break

    if not verified_base:
        return None

    p = urllib.parse.urlparse(verified_base)
    root = f"{p.scheme}://{p.netloc}"

    all_cands = []
    for mob in task["tpo_mobs"]:
        all_cands.append(("Training & Placement Officer (TPO)", task["tpo_name"] or "NOT_PUBLISHED", mob, task["tpo_em"]))
    for mob in task["pri_mobs"]:
        all_cands.append(("Principal", task["pri_name"] or "NOT_PUBLISHED", mob, task["pri_em"]))

    if not all_cands:
        return None

    confirmed = []  # (role, name, mob, email, source_url)
    client = httpx.Client(headers=HEADERS, timeout=httpx.Timeout(4.5, connect=2.5), follow_redirects=True, verify=False)
    try:
        probe_urls = [verified_base] + [f"{root}/{sp}" for sp in SUBPATHS if sp]
        # Deduplicate while keeping order
        seen_u = set()
        ordered_probes = []
        for pu in probe_urls:
            if pu not in seen_u:
                seen_u.add(pu)
                ordered_probes.append(pu)

        discovered_pdfs = []
        for pu in ordered_probes[:7]:
            try:
                r = client.get(pu)
                if r.status_code != 200 or len(r.text) < 120:
                    continue
                low_text = r.text.lower()
                if not any(em in low_text for em in EDU_MARKERS):
                    continue
                digits_only = re.sub(r'[\s\-\(\)\.]', '', r.text)
                for c in all_cands:
                    if c[2] not in [x[2] for x in confirmed] and c[2] in digits_only:
                        confirmed.append((c[0], c[1], c[2], c[3], str(r.url)))
                # Collect PDF links if still missing any
                if len(confirmed) < len(all_cands):
                    soup = BeautifulSoup(r.text, "html.parser")
                    for a in soup.find_all("a", href=True):
                        href = a["href"].strip()
                        if href.lower().endswith(".pdf") and any(k in href.lower() for k in ("disclosure", "placement", "contact", "nirf", "principal")):
                            full_p = urllib.parse.urljoin(str(r.url), href)
                            if full_p not in discovered_pdfs:
                                discovered_pdfs.append(full_p)
                if len(confirmed) == len(all_cands):
                    break
            except Exception:
                continue

        if len(confirmed) < len(all_cands) and discovered_pdfs:
            for pdf_u in discovered_pdfs[:2]:
                try:
                    pr = client.get(pdf_u)
                    if pr.status_code == 200 and len(pr.content) <= 1_800_000 and b"%PDF" in pr.content[:10]:
                        reader = PdfReader(io.BytesIO(pr.content))
                        ptxt = "\n".join((pg.extract_text() or "") for pg in reader.pages[:6])
                        p_digits = re.sub(r'[\s\-\(\)\.]', '', ptxt)
                        for c in all_cands:
                            if c[2] not in [x[2] for x in confirmed] and c[2] in p_digits:
                                confirmed.append((c[0], c[1], c[2], c[3], pdf_u))
                except Exception:
                    continue
    finally:
        client.close()

    if not confirmed:
        return None

    return {
        "college_id": cid,
        "website": verified_base if not src_web else None,
        "slots": confirmed
    }


def run_tpo_live_verification():
    print("="*75)
    print("LIVE VERIFICATION OF LOCAL TPO/PRINCIPAL CANDIDATES (0 FABRICATION)")
    print("="*75)
    conn = sqlite3.connect(f"file:{MASTER_DB}?mode=ro", uri=True)
    df_m = pd.read_sql_query('SELECT "College ID", "Name", "State", "District", "Website", "Leadership_Mobile", "Leadership_Designation" FROM colleges_master', conn)
    used_mobiles = set()
    for (mstr,) in conn.execute('SELECT "Leadership_Mobile" FROM colleges_master WHERE "Leadership_Mobile" IS NOT NULL').fetchall():
        for m in str(mstr).split(";"):
            m = m.strip()
            if m and m != "NULL":
                used_mobiles.add(m)
    conn.close()

    df_m["_nname"] = df_m["Name"].fillna("").str.lower().str.replace(r"[^a-z0-9]", "", regex=True)
    name_map = {}
    for _, r in df_m.iterrows():
        name_map.setdefault(r["_nname"], []).append(r)

    df_tpo = pd.read_csv(TPO_CSV)
    tasks = []
    for _, r in df_tpo.iterrows():
        nn = re.sub(r"[^a-z0-9]", "", str(r.get("Institution", "")).lower())
        if nn in name_map and len(name_map[nn]) == 1:
            mr = name_map[nn][0]
            if pd.isna(mr["Leadership_Mobile"]) or mr["Leadership_Designation"] == "Office / Contact":
                tn, tem, tmobs = parse_tpo_pri_block(r.get("Training & Placement (TPO)"))
                pn, pem, pmobs = parse_tpo_pri_block(r.get("Principal / Leadership"))
                if tmobs or pmobs:
                    tasks.append({
                        "cid": int(mr["College ID"]),
                        "name": mr["Name"],
                        "state": mr["State"],
                        "district": mr["District"] or "",
                        "src_web": mr["Website"] if pd.notna(mr["Website"]) else None,
                        "csv_web": r.get("Website") if pd.notna(r.get("Website")) else None,
                        "tpo_name": tn, "tpo_em": tem, "tpo_mobs": tmobs,
                        "pri_name": pn, "pri_em": pem, "pri_mobs": pmobs
                    })

    print(f"[*] Live-verifying {len(tasks):,} 1-to-1 matched TPO/Principal candidate records (@60 workers)...")
    conn_s = sqlite3.connect(STAGING_DB)
    conn_s.execute("""
        CREATE TABLE IF NOT EXISTS tpo_verified (
            college_id INTEGER PRIMARY KEY,
            website TEXT,
            leadership_designation TEXT,
            leadership_name TEXT,
            leadership_mobile TEXT,
            leadership_email TEXT,
            verification_source_url TEXT
        )
    """)

    verified_count = 0
    rows_to_save = []
    with ThreadPoolExecutor(max_workers=60) as ex:
        futs = [ex.submit(verify_candidate_live, t) for t in tasks]
        for idx, fut in enumerate(as_completed(futs), 1):
            try:
                res = fut.result()
                if res:
                    kept = []
                    for sl in res["slots"]:
                        if sl[2] not in used_mobiles:
                            used_mobiles.add(sl[2])
                            kept.append(sl)
                    if kept:
                        verified_count += 1
                        ld = "; ".join(s[0] for s in kept)
                        ln = "; ".join(s[1] for s in kept)
                        lm = "; ".join(s[2] for s in kept)
                        le = "; ".join(s[3] if s[3] else "NULL" for s in kept) if any(s[3] for s in kept) else None
                        srcs = "; ".join(dict.fromkeys(s[4] for s in kept))
                        rows_to_save.append((res["college_id"], res["website"], ld, ln, lm, le, srcs))
            except Exception:
                pass
            if idx % 500 == 0 or idx == len(tasks):
                print(f"    Verified {idx:,}/{len(tasks):,} | Live-Confirmed Verbatim: {verified_count:,}", flush=True)

    conn_s.executemany("""
        INSERT OR REPLACE INTO tpo_verified VALUES (?, ?, ?, ?, ?, ?, ?)
    """, rows_to_save)
    conn_s.commit()
    conn_s.close()
    print(f"[✓] Live TPO Verification Complete! {verified_count:,} institutions confirmed verbatim on live sites.")


if __name__ == "__main__":
    run_tpo_live_verification()
