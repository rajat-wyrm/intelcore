"""
IntelCore Parallel Discovery Staging Swarm (Runs Simultaneously Alongside Phase 2)
Writes exclusively to discovery_staging.db (zero SQLite lock contention with unified_master.db):
  Stage A: Direct Email-Domain Verification (~2,650 missing-website colleges with custom domains)
  Stage B: Multi-Engine SearXNG Domain + Contact + PDF Discovery (~28,637 missing-website colleges)

Strict Zero-Fabrication & Entity-Binding Protocol enforced via verify_candidate_site() + hardened enrich_college().
"""

import os
import re
import sys
import time
import sqlite3
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
import warnings

warnings.filterwarnings("ignore")

SWARM_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SWARM_DIR)

from deep_web_pdf_enricher import enrich_college, ensure_online
from searxng_domain_discovery_swarm import (
    verify_candidate_site, is_candidate_domain_safe, SEARXNG_URL
)
import httpx

MASTER_DB = os.path.join(SWARM_DIR, "data", "unified_master.db")
STAGING_DB = os.path.join(SWARM_DIR, "data", "discovery_staging.db")

FREE_MAIL_DOMAINS = {
    "gmail.com", "yahoo.com", "yahoo.co.in", "yahoo.in", "rediffmail.com",
    "hotmail.com", "outlook.com", "live.com", "ymail.com", "aol.com",
    "icloud.com", "protonmail.com", "mail.com", "zoho.com", "gmx.com"
}


def init_staging_db():
    conn = sqlite3.connect(STAGING_DB)
    cur = conn.cursor()
    cur.execute("PRAGMA journal_mode=WAL")
    cur.execute("""
        CREATE TABLE IF NOT EXISTS staged_discoveries (
            college_id INTEGER PRIMARY KEY,
            website TEXT,
            primary_mobile TEXT,
            secondary_mobile TEXT,
            landline_number TEXT,
            contact_person_name TEXT,
            contact_designation TEXT,
            verification_source_url TEXT,
            verbatim_context_snippet TEXT,
            emails TEXT,
            discovery_method TEXT,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    conn.close()


def probe_direct_email_domain(record: dict) -> dict | None:
    em_str = (record.get("verified_emails") or record.get("emails") or "").lower()
    cand_urls = []
    for e in re.split(r'[;,\s]+', em_str):
        if "@" in e:
            dom = e.split("@", 1)[1].strip()
            if dom and dom not in FREE_MAIL_DOMAINS and "." in dom:
                for scheme_pfx in ("https://", "https://www.", "http://"):
                    u = scheme_pfx + dom
                    if u not in cand_urls:
                        cand_urls.append(u)
                break

    if not cand_urls:
        return None

    name = record["name"] or ""
    dist = record["district"] or ""
    state = record["state"] or ""

    verified_web = None
    for cu in cand_urls[:3]:
        if not is_candidate_domain_safe(cu):
            continue
        ok, clean_w = verify_candidate_site(cu, name, dist, state)
        if ok and clean_w:
            verified_web = clean_w
            break

    if not verified_web:
        return None

    crawl_rec = dict(record)
    crawl_rec["website"] = verified_web
    crawl_rec["existing_email"] = record.get("verified_emails") or record.get("emails")
    enriched = enrich_college(crawl_rec)
    enriched["new_website"] = verified_web
    enriched["discovery_method"] = "DIRECT_EMAIL_DOMAIN"
    return enriched


def probe_searxng_search(record: dict) -> dict | None:
    name = record["name"] or ""
    dist = record["district"] or ""
    state = record["state"] or ""

    queries = [f'"{name}" {dist} official website', f'{name} {dist} {state} college contact']
    candidates = []

    for q in queries:
        for attempt in range(2):
            try:
                r = httpx.get(
                    SEARXNG_URL,
                    params={"q": q, "engines": "bing,yahoo", "format": "json"},
                    timeout=8.0
                )
                if r.status_code == 200:
                    payload = r.json()
                    results = payload.get("results", [])
                    unresp = payload.get("unresponsive_engines", [])
                    if not results and len(unresp) >= 2:
                        time.sleep(20)
                        continue
                    for res in results[:6]:
                        u = res.get("url", "")
                        if is_candidate_domain_safe(u) and u not in candidates:
                            candidates.append(u)
                    break
            except Exception:
                time.sleep(1.0)
        if len(candidates) >= 2:
            break

    verified_web = None
    for cand in candidates[:4]:
        ok, clean_w = verify_candidate_site(cand, name, dist, state)
        if ok and clean_w:
            verified_web = clean_w
            break

    if not verified_web:
        return None

    crawl_rec = dict(record)
    crawl_rec["website"] = verified_web
    crawl_rec["existing_email"] = record.get("verified_emails") or record.get("emails")
    enriched = enrich_college(crawl_rec)
    enriched["new_website"] = verified_web
    enriched["discovery_method"] = "SEARXNG_SEARCH"
    return enriched


def save_staged_batch(results: list, used_mobiles: set, used_secondaries: set) -> tuple[int, int, int, int]:
    bw = bm = be = bl = 0
    to_insert = []
    for res in results:
        if not res or not res.get("new_website"):
            continue
        bw += 1
        pm = res.get("new_primary_mobile")
        sm = res.get("new_secondary_mobile")
        ll = res.get("new_landline")
        ems = res.get("new_emails")
        pname = res.get("new_contact_name")
        pdesig = res.get("new_contact_designation")
        src = res.get("new_source_url")
        snip = res.get("new_snippet")

        if pm:
            if pm in used_mobiles:
                pm = None
                pname = None
                pdesig = None
                src = None
                snip = None
            else:
                used_mobiles.add(pm)
                bm += 1

        if sm:
            if sm in used_secondaries or sm in used_mobiles:
                sm = None
            else:
                used_secondaries.add(sm)

        if ll:
            bl += 1
        if ems:
            be += 1

        to_insert.append((
            res["college_id"], res["new_website"], pm, sm, ll,
            pname, pdesig, src, snip, ems, res.get("discovery_method", "UNKNOWN")
        ))

    if to_insert:
        conn = sqlite3.connect(STAGING_DB, timeout=30.0)
        cur = conn.cursor()
        cur.executemany("""
            INSERT OR REPLACE INTO staged_discoveries (
                college_id, website, primary_mobile, secondary_mobile, landline_number,
                contact_person_name, contact_designation, verification_source_url,
                verbatim_context_snippet, emails, discovery_method
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, to_insert)
        conn.commit()
        conn.close()

    return bw, bm, be, bl


def run_parallel_staging_discovery():
    print("="*70)
    print("PARALLEL DISCOVERY STAGING SWARM (STAGE A EMAIL-DOMAIN + STAGE B SEARXNG)")
    print("="*70)
    init_staging_db()

    # Load read-only snapshot from unified_master.db
    conn_m = sqlite3.connect(f"file:{MASTER_DB}?mode=ro", uri=True)
    conn_m.row_factory = sqlite3.Row
    cur_m = conn_m.cursor()

    cur_m.execute("""
        SELECT college_id, aishe_code, name, state, district, college_types,
               primary_mobile, landline_number, verified_emails, emails
        FROM unified_colleges
        WHERE (website IS NULL OR trim(website) = '')
        ORDER BY CASE WHEN college_types = 'ITI' THEN 1 ELSE 0 END ASC, college_id ASC
    """)
    missing_rows = [dict(r) for r in cur_m.fetchall()]

    cur_m.execute("SELECT primary_mobile FROM unified_colleges WHERE primary_mobile IS NOT NULL")
    used_mobiles = {x[0] for x in cur_m.fetchall()}
    cur_m.execute("SELECT secondary_mobile FROM unified_colleges WHERE secondary_mobile IS NOT NULL")
    used_secondaries = {x[0] for x in cur_m.fetchall()}
    conn_m.close()

    # Load already staged IDs so restarts resume cleanly
    conn_s = sqlite3.connect(STAGING_DB)
    cur_s = conn_s.cursor()
    cur_s.execute("SELECT college_id, primary_mobile, secondary_mobile FROM staged_discoveries")
    already_staged = set()
    for cid, pm, sm in cur_s.fetchall():
        already_staged.add(cid)
        if pm: used_mobiles.add(pm)
        if sm: used_secondaries.add(sm)
    conn_s.close()

    # Stage A: Direct Email-Domain Verification
    stage_a_rows = []
    for r in missing_rows:
        if r["college_id"] in already_staged:
            continue
        em_val = (r.get("verified_emails") or r.get("emails") or "").lower()
        for e in re.split(r'[;,\s]+', em_val):
            if "@" in e and e.split("@", 1)[1].strip() not in FREE_MAIL_DOMAINS:
                stage_a_rows.append(r)
                break

    print(f"\n[*] STAGE A: Probing {len(stage_a_rows):,} missing-website institutions with custom email domains (@40 workers)...")
    tot_w = tot_m = tot_e = tot_l = 0
    resolved_in_a = set()

    batch_sz = 200
    for i in range(0, len(stage_a_rows), batch_sz):
        ensure_online()
        chunk = stage_a_rows[i : i + batch_sz]
        t0 = time.time()
        res_list = []
        with ThreadPoolExecutor(max_workers=40) as ex:
            futs = [ex.submit(probe_direct_email_domain, r) for r in chunk]
            for fut in as_completed(futs):
                try:
                    res = fut.result()
                    if res and res.get("new_website"):
                        res_list.append(res)
                        resolved_in_a.add(res["college_id"])
                except Exception:
                    pass
        bw, bm, be, bl = save_staged_batch(res_list, used_mobiles, used_secondaries)
        tot_w += bw; tot_m += bm; tot_e += be; tot_l += bl
        print(f"[A] Batch {i//batch_sz + 1}/{(len(stage_a_rows)+batch_sz-1)//batch_sz} ({time.time()-t0:.1f}s) | +Web: {bw} | +Mob: {bm} | +LL: {bl} || Cumul Web +{tot_w:,}, Mob +{tot_m:,}", flush=True)

    # Stage B: SearXNG Discovery across remaining unresolved missing-website rows
    stage_b_rows = [r for r in missing_rows if r["college_id"] not in already_staged and r["college_id"] not in resolved_in_a]
    print(f"\n[*] STAGE B: Running Bing/Yahoo SearXNG Discovery across {len(stage_b_rows):,} unresolved institutions (@12 workers)...")

    b_sz = 100
    num_b = (len(stage_b_rows) + b_sz - 1) // b_sz
    for b in range(num_b):
        if b % 10 == 0:
            ensure_online()
        chunk = stage_b_rows[b * b_sz : (b + 1) * b_sz]
        t0 = time.time()
        res_list = []
        with ThreadPoolExecutor(max_workers=12) as ex:
            futs = [ex.submit(probe_searxng_search, r) for r in chunk]
            for fut in as_completed(futs):
                try:
                    res = fut.result()
                    if res and res.get("new_website"):
                        res_list.append(res)
                except Exception:
                    pass
        bw, bm, be, bl = save_staged_batch(res_list, used_mobiles, used_secondaries)
        tot_w += bw; tot_m += bm; tot_e += be; tot_l += bl
        print(f"[B] Batch {b+1}/{num_b} ({time.time()-t0:.1f}s) | +Web: {bw} | +Mob: {bm} | +Email: {be} | +LL: {bl} || Cumul Web +{tot_w:,}, Mob +{tot_m:,}, Email +{tot_e:,}", flush=True)

    print(f"\n[✓] Parallel Discovery Staging Complete! Total Web +{tot_w:,}, Mob +{tot_m:,}, Email +{tot_e:,}, LL +{tot_l:,}")


if __name__ == "__main__":
    run_parallel_staging_discovery()
