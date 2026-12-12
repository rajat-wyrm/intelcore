"""
IntelCore Phase M3-Parallel: Missing-Website & Multi-Leadership Discovery for 2026-12-01 Anchor
Targets all ~22,208 institutions in verified_master_2026_12_01.db where Website IS NULL.
Writes exclusively to isolated dec01_discovery_staging.db (zero SQLite lock contention with task-2571).

Stage A (~3,795 institutions): Direct non-free institutional email domain verification.
Stage B (~18,413+ institutions): Aggregator-proof Bing/Yahoo SearXNG discovery (@12 workers).
Immediately extracts Multi-Leadership contacts (Principal, Director, TPO, Registrar, Admission Head) + PDFs.
"""

import os
import re
import sys
import time
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor, as_completed
import httpx
import warnings

warnings.filterwarnings("ignore")

SWARM_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SWARM_DIR)

from deep_web_pdf_enricher import ensure_online
from searxng_domain_discovery_swarm import verify_candidate_site, is_candidate_domain_safe, SEARXNG_URL
from multi_leadership_harvester_dec01 import crawl_multi_leadership, ORDERED_ROLES, is_valid_dot_cellular

MASTER_DB = os.path.join(SWARM_DIR, "data", "verified_master_2026_12_01.db")
STAGING_DB = os.path.join(SWARM_DIR, "data", "dec01_discovery_staging.db")

FREE_MAIL_DOMAINS = {
    "gmail.com", "yahoo.com", "yahoo.co.in", "yahoo.in", "rediffmail.com",
    "hotmail.com", "outlook.com", "live.com", "ymail.com", "aol.com",
    "icloud.com", "protonmail.com", "mail.com", "zoho.com", "gmx.com"
}


def init_staging():
    conn = sqlite3.connect(STAGING_DB)
    cur = conn.cursor()
    cur.execute("PRAGMA journal_mode=WAL")
    cur.execute("""
        CREATE TABLE IF NOT EXISTS dec01_staged (
            college_id INTEGER PRIMARY KEY,
            website TEXT,
            leadership_designation TEXT,
            leadership_name TEXT,
            leadership_mobile TEXT,
            leadership_landline TEXT,
            leadership_email TEXT,
            verification_source_url TEXT,
            raw_emails TEXT,
            raw_primary_mobile TEXT,
            verbatim_snippet TEXT,
            discovery_method TEXT,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    conn.close()


def extract_staged_payload(record: dict, verified_web: str, method: str, used_mobiles: set) -> dict:
    crawl_rec = dict(record)
    crawl_rec["Website"] = verified_web
    res = crawl_multi_leadership(crawl_rec)

    h_roles = res.get("_harvest_roles") or {}
    h_office = res.get("_harvest_office")
    h_ll = res.get("_harvest_landline")
    h_ems = res.get("_harvest_emails") or []

    valid_slots = []
    sources_used = []
    first_mob = None
    first_snip = None

    for rname, _ in ORDERED_ROLES:
        if rname in h_roles:
            rdata, rsrc = h_roles[rname]
            mob = rdata["mobile"]
            if mob not in used_mobiles and is_valid_dot_cellular(mob):
                used_mobiles.add(mob)
                valid_slots.append((rname, rdata["name"], mob, rdata["email"]))
                if rsrc not in sources_used:
                    sources_used.append(rsrc)
                if not first_mob:
                    first_mob = mob
                    first_snip = rdata["snip"]

    if not valid_slots and h_office and not record.get("Leadership_Mobile"):
        odata, osrc = h_office
        mob = odata["mobile"]
        if mob not in used_mobiles and is_valid_dot_cellular(mob):
            used_mobiles.add(mob)
            valid_slots.append(("Office / Contact", odata["name"], mob, odata["email"]))
            sources_used.append(osrc)
            first_mob = mob
            first_snip = odata["snip"]

    ld = ln = lm = le = src_u = None
    if valid_slots:
        ld = "; ".join(s[0] for s in valid_slots)
        ln = "; ".join(s[1] for s in valid_slots)
        lm = "; ".join(s[2] for s in valid_slots)
        if any(s[3] for s in valid_slots):
            le = "; ".join(s[3] if s[3] else "NULL" for s in valid_slots)
        src_u = "; ".join(sources_used[:3])
        if h_ll and len(valid_slots) > 1:
            h_ll = "; ".join([h_ll] + ["NULL"] * (len(valid_slots) - 1))
    elif h_ll:
        ld = "Office / Contact"
        ln = "NOT_PUBLISHED"
        src_u = verified_web

    return {
        "college_id": record["College ID"],
        "website": verified_web,
        "leadership_designation": ld,
        "leadership_name": ln,
        "leadership_mobile": lm,
        "leadership_landline": h_ll,
        "leadership_email": le,
        "verification_source_url": src_u,
        "raw_emails": ", ".join(h_ems[:4]) if h_ems else None,
        "raw_primary_mobile": first_mob,
        "verbatim_snippet": first_snip,
        "discovery_method": method
    }


def probe_email_domain(record: dict, used_mobiles: set) -> dict | None:
    em_str = (record.get("Verified Emails") or record.get("Emails") or "").lower()
    cand_urls = []
    for e in re.split(r'[;,\s]+', em_str):
        if "@" in e:
            dom = e.split("@", 1)[1].strip()
            if dom and dom not in FREE_MAIL_DOMAINS and "." in dom:
                for pfx in ("https://", "https://www.", "http://"):
                    u = pfx + dom
                    if u not in cand_urls:
                        cand_urls.append(u)
                break
    if not cand_urls:
        return None

    name = record["Name"] or ""
    dist = record["District"] or ""
    state = record["State"] or ""
    verified_web = None
    for cu in cand_urls[:3]:
        if is_candidate_domain_safe(cu):
            ok, cw = verify_candidate_site(cu, name, dist, state)
            if ok and cw:
                verified_web = cw
                break
    if not verified_web:
        return None
    return extract_staged_payload(record, verified_web, "DIRECT_EMAIL_DOMAIN", used_mobiles)


def probe_searxng(record: dict, used_mobiles: set) -> dict | None:
    name = record["Name"] or ""
    dist = record["District"] or ""
    state = record["State"] or ""
    queries = [f'"{name}" {dist} official website', f'{name} {dist} {state} college contact']
    candidates = []

    for q in queries:
        for _ in range(2):
            try:
                r = httpx.get(SEARXNG_URL, params={"q": q, "engines": "bing,duckduckgo,brave,yahoo", "format": "json"}, timeout=8.0)
                if r.status_code == 200:
                    payload = r.json()
                    results = payload.get("results", [])
                    unresp = payload.get("unresponsive_engines", [])
                    if not results and len(unresp) >= 3:
                        time.sleep(15)
                        continue
                    for res in results[:10]:
                        u = res.get("url", "")
                        if is_candidate_domain_safe(u) and u not in candidates:
                            candidates.append(u)
                    break
            except Exception:
                time.sleep(1.0)
        if len(candidates) >= 2:
            break

    verified_web = None
    for cand in candidates[:6]:
        ok, cw = verify_candidate_site(cand, name, dist, state)
        if ok and cw:
            verified_web = cw
            break
    if not verified_web:
        return None
    return extract_staged_payload(record, verified_web, "SEARXNG_SEARCH", used_mobiles)


def save_batch(items: list):
    if not items:
        return
    conn = sqlite3.connect(STAGING_DB, timeout=30.0)
    cur = conn.cursor()
    cur.executemany("""
        INSERT OR REPLACE INTO dec01_staged (
            college_id, website, leadership_designation, leadership_name, leadership_mobile,
            leadership_landline, leadership_email, verification_source_url, raw_emails,
            raw_primary_mobile, verbatim_snippet, discovery_method
        ) VALUES (
            :college_id, :website, :leadership_designation, :leadership_name, :leadership_mobile,
            :leadership_landline, :leadership_email, :verification_source_url, :raw_emails,
            :raw_primary_mobile, :verbatim_snippet, :discovery_method
        )
    """, items)
    conn.commit()
    conn.close()


def run_discovery():
    print("="*75)
    print("PHASE M3-PARALLEL: MISSING-WEBSITE & MULTI-LEADERSHIP DISCOVERY (2026-12-01)")
    print("="*75)
    init_staging()

    conn_m = sqlite3.connect(f"file:{MASTER_DB}?mode=ro", uri=True)
    conn_m.row_factory = sqlite3.Row
    cur_m = conn_m.cursor()
    non_iti_only = "--non-iti" in sys.argv
    iti_filter = "AND COALESCE(\"College Types\", '') != 'ITI'" if non_iti_only else ""
    cur_m.execute(f"""
        SELECT "College ID", "Name", "State", "District", "College Types",
               "Emails", "Verified Emails", "Leadership_Mobile"
        FROM colleges_master
        WHERE ("Website" IS NULL OR trim("Website") = '') {iti_filter}
        ORDER BY CASE WHEN "College Types" = 'ITI' THEN 1 ELSE 0 END ASC, "College ID" ASC
    """)
    missing = [dict(r) for r in cur_m.fetchall()]

    used_mobiles = set()
    for (mstr,) in conn_m.execute('SELECT "Leadership_Mobile" FROM colleges_master WHERE "Leadership_Mobile" IS NOT NULL').fetchall():
        for m in str(mstr).split(";"):
            m = m.strip()
            if m and m != "NULL":
                used_mobiles.add(m)
    conn_m.close()

    conn_s = sqlite3.connect(STAGING_DB)
    already = set()
    for cid, lm in conn_s.execute("SELECT college_id, leadership_mobile FROM dec01_staged").fetchall():
        already.add(cid)
        if lm:
            for m in str(lm).split(";"):
                m = m.strip()
                if m and m != "NULL":
                    used_mobiles.add(m)
    conn_s.close()

    stage_a = []
    for r in missing:
        if r["College ID"] in already:
            continue
        emv = (r.get("Verified Emails") or r.get("Emails") or "").lower()
        if any("@" in e and e.split("@", 1)[1].strip() not in FREE_MAIL_DOMAINS for e in re.split(r'[;,\s]+', emv)):
            stage_a.append(r)

    print(f"[*] Stage A: Probing {len(stage_a):,} missing-website colleges with custom email domains (@40 workers)...")
    tot_w = tot_m = tot_e = 0
    resolved_a = set()

    for i in range(0, len(stage_a), 200):
        ensure_online()
        chunk = stage_a[i : i + 200]
        t0 = time.time()
        batch_out = []
        with ThreadPoolExecutor(max_workers=40) as ex:
            futs = [ex.submit(probe_email_domain, r, used_mobiles) for r in chunk]
            for fut in as_completed(futs):
                try:
                    res = fut.result()
                    if res:
                        batch_out.append(res)
                        resolved_a.add(res["college_id"])
                except Exception:
                    pass
        save_batch(batch_out)
        bw = len(batch_out)
        bm = sum(1 for x in batch_out if x["leadership_mobile"])
        be = sum(1 for x in batch_out if x["raw_emails"])
        tot_w += bw; tot_m += bm; tot_e += be
        print(f"[A] Batch {i//200 + 1}/{(len(stage_a)+199)//200} ({time.time()-t0:.1f}s) | +Web: {bw} | +Mob: {bm} | +Em: {be} || Cumul Web +{tot_w:,}, Mob +{tot_m:,}", flush=True)

    stage_b = [r for r in missing if r["College ID"] not in already and r["College ID"] not in resolved_a]
    print(f"\n[*] Stage B: Running Bing/Yahoo SearXNG Discovery across {len(stage_b):,} unresolved colleges (@12 workers)...")
    nb = (len(stage_b) + 99) // 100
    for b in range(nb):
        if b % 10 == 0:
            ensure_online()
        chunk = stage_b[b * 100 : (b + 1) * 100]
        t0 = time.time()
        batch_out = []
        ex = ThreadPoolExecutor(max_workers=16)
        futs = [ex.submit(probe_searxng, r, used_mobiles) for r in chunk]
        try:
            for fut in as_completed(futs, timeout=90):
                try:
                    res = fut.result(timeout=5)
                    if res:
                        batch_out.append(res)
                except Exception:
                    pass
        except Exception:
            pass
        finally:
            ex.shutdown(wait=False, cancel_futures=True)
        save_batch(batch_out)
        bw = len(batch_out)
        bm = sum(1 for x in batch_out if x["leadership_mobile"])
        be = sum(1 for x in batch_out if x["raw_emails"])
        tot_w += bw; tot_m += bm; tot_e += be
        print(f"[B] Batch {b+1}/{nb} ({time.time()-t0:.1f}s) | +Web: {bw} | +Mob: {bm} | +Em: {be} || Cumul Web +{tot_w:,}, Mob +{tot_m:,}, Em +{tot_e:,}", flush=True)

    print(f"[✓] Discovery Complete! Cumul Websites: +{tot_w:,} | Mobiles: +{tot_m:,} | Emails: +{tot_e:,}")


if __name__ == "__main__":
    run_discovery()
