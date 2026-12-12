"""
Live-verifies all remaining AISHE official registry websites from unified_master.db
for institutions in verified_master_2026_12_01.db where Website IS NULL,
and extracts multi-leadership contacts immediately for every live-verified domain.
"""

import os
import re
import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed

SWARM_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SWARM_DIR)

from fix_all_end_to_end_dec01 import is_clean_institutional_website
from searxng_domain_discovery_swarm import verify_candidate_site
from discover_dec01_missing_websites import extract_staged_payload, save_batch, init_staging

MASTER_DB = os.path.join(SWARM_DIR, "data", "verified_master_2026_12_01.db")
UNIFIED_DB = os.path.join(SWARM_DIR, "data", "unified_master.db")
STAGING_DB = os.path.join(SWARM_DIR, "data", "dec01_discovery_staging.db")


def run_aishe_bridge():
    print("=" * 75)
    print("AISHE OFFICIAL REGISTRY LIVE WEBSITE BRIDGE")
    print("=" * 75)
    init_staging()

    uconn = sqlite3.connect(f"file:{UNIFIED_DB}?mode=ro", uri=True)
    aishe_webs = {
        r[0]: r[1]
        for r in uconn.execute(
            'SELECT aishe_code, website FROM aishe_official_registry WHERE website IS NOT NULL AND trim(website) != ""'
        ).fetchall()
    }
    uconn.close()

    mconn = sqlite3.connect(f"file:{MASTER_DB}?mode=ro", uri=True)
    mconn.row_factory = sqlite3.Row
    used_mobiles = set()
    for (mstr,) in mconn.execute('SELECT "Leadership_Mobile" FROM colleges_master WHERE "Leadership_Mobile" IS NOT NULL').fetchall():
        for m in str(mstr).split(";"):
            m = m.strip()
            if m and m != "NULL":
                used_mobiles.add(m)

    missing = [
        dict(r)
        for r in mconn.execute("""
            SELECT "College ID", "AISHE Code", "Name", "State", "District", "College Types",
                   "Emails", "Verified Emails", "Leadership_Mobile"
            FROM colleges_master
            WHERE "Website" IS NULL AND "AISHE Code" IS NOT NULL
        """).fetchall()
    ]
    mconn.close()

    conn_s = sqlite3.connect(STAGING_DB)
    already = {r[0] for r in conn_s.execute("SELECT college_id FROM dec01_staged").fetchall()}
    conn_s.close()

    cands = []
    for r in missing:
        if r["College ID"] in already:
            continue
        raw_w = aishe_webs.get(r["AISHE Code"])
        clean_w = is_clean_institutional_website(raw_w)
        if clean_w:
            r["_cand_web"] = clean_w if clean_w.startswith(("http://", "https://")) else "http://" + clean_w
            cands.append(r)

    print(f"[*] Valid syntax AISHE candidates to live-verify: {len(cands):,}")
    if not cands:
        return

    def probe_aishe(rec):
        cw = rec["_cand_web"]
        ok, final_w = verify_candidate_site(cw, rec["Name"] or "", rec["District"] or "", rec["State"] or "")
        if not ok or not final_w:
            alt = cw.replace("http://", "https://") if cw.startswith("http://") else cw
            if alt != cw:
                ok, final_w = verify_candidate_site(alt, rec["Name"] or "", rec["District"] or "", rec["State"] or "")
        if not ok or not final_w:
            return None
        return extract_staged_payload(rec, final_w, "AISHE_REGISTRY_LIVE", used_mobiles)

    verified = []
    with ThreadPoolExecutor(max_workers=40) as ex:
        futs = [ex.submit(probe_aishe, r) for r in cands]
        for fut in as_completed(futs, timeout=180):
            try:
                res = fut.result(timeout=5)
                if res:
                    verified.append(res)
            except Exception:
                pass
    save_batch(verified)
    w_cnt = len(verified)
    m_cnt = sum(1 for x in verified if x["leadership_mobile"])
    e_cnt = sum(1 for x in verified if x["raw_emails"])
    print(f"[✓] AISHE Bridge Staged: +Web: {w_cnt:,} | +Mob: {m_cnt:,} | +Emails: {e_cnt:,}")


if __name__ == "__main__":
    run_aishe_bridge()
