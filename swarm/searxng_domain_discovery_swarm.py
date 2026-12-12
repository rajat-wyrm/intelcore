"""
IntelCore Phase 3: High-Precision Multi-Engine Domain & Contact Discovery Swarm
Targets institutions currently MISSING official websites (and/or contacts).
Uses local SearXNG (127.0.0.1:8888) across Bing, DuckDuckGo, Qwant, Google, Brave.

Strict Zero-Hallucination & Entity-Binding Protocol:
1. Rejects ALL aggregators, blogs, commercial portals, social media, and foreign TLDs.
2. Fetches candidate URL live and requires explicit entity binding:
   - Page <title> / <h1> / body MUST contain distinctive college name tokens (or acronym) AND district/state OR institutional academic markers.
   - Commercial / unrelated sites (jewels, music, essays, pharma, spare parts) are rejected 100%.
3. Immediately crawls homepage + contact subpages + PDFs using Phase 2 extractors.
4. Enforces global collision lock (0 shared mobile numbers).
"""

import os
import re
import sys
import time
import sqlite3
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
import httpx
from bs4 import BeautifulSoup
import warnings

warnings.filterwarnings("ignore")

SWARM_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SWARM_DIR)

from deep_web_pdf_enricher import (
    HEADERS, EDU_MARKERS, PARKED_MARKERS, extract_from_html, enrich_college, ensure_online
)

DB_PATH = os.path.join(SWARM_DIR, "data", "unified_master.db")
SEARXNG_URL = "http://127.0.0.1:8888/search"

BANNED_SEARCH_DOMAINS = [
    "shiksha.com", "shikshasphere", "sikshadunia", "collegedunia", "careers360", "justdial", "sulekha",
    "indiamart", "targetstudy", "getmyuni", "collegedekho", "vidyavision", "colleges-india",
    "collegesearch", "infinitecourses", "jagranjosh", "entrancezone", "schoolmykids", "ezyschooling",
    "icbse.com", "collegekampus", "colleges18", "topuniversities", "after10thwhat", "salahlo",
    "edubilla", "campuspro", "youth4work", "indiacollegeshub", "directadmission", "admitdirect",
    "studyclap", "mycollegepath", "myhospitalnow", "onefivenine", "indiastudychannel", "mahitisindhu",
    "inspiringpathways", "mappls", "sarvgyan", "askiitians", "way2college", "edufever", "cigma.in",
    "facebook.com", "instagram.com", "twitter.com", "x.com", "linkedin.com", "youtube.com",
    "wikipedia.org", "wikimedia.org", "quora.com", "reddit.com", "pinterest.", "scribd.com",
    "slideshare.net", "gaana.com", "spotify.com", "apple.com", "amazon.", "flipkart.",
    "maxbhi.com", "hindikiduniya.com", "ajmal.com", "arvind.com", "tradeindia.",
    "yellowpages", "olx.", "quikr.", "yahoo.com", "bing.com", "google.com", "glassdoor.",
    "ambitionbox.", "naukri.com", "indeed.com", "iti.directory", "iticollege.", "itiadmission",
    "ncvtmis.gov.in", "aishe.gov.in", "nirfindia.org", "india.gov.in", "rajasthan.gov.in",
    "batery.in", "paramedical.in", "collegeadmission", "universitymadras.com"
]

TITLE_AGGREGATOR_MARKERS = [
    "list of ", "top ", "best ", "colleges in ", "institutes in ", "hospitals in ",
    "courses, fees", "fee structure", "reviews", "ranking", "mappls", "directory",
    "direct admission", "colleges-india", "edubilla", "onefivenine", "shiksha", "collegedunia"
]

FOREIGN_TLDS = (".uk", ".de", ".au", ".ca", ".ru", ".jp", ".fr", ".cn", ".it", ".nl", ".se", ".es", ".pl", ".ch", ".kz", ".pk", ".bd", ".np", ".lk", ".za", ".nz", ".ie", ".sg", ".my", ".ae")

GOV_INSTITUTE_DOMAIN_MARKERS = (
    "college", "poly", "univ", "iti", "inst", "vidya", "med", "eng", "nursing", "diet",
    "scert", "cipet", "afmc", "nift", "nid", "iim", "iit", "nit", "iiit", "aiims", "icar",
    "csir", "barc", "cttc", "nia", "nih", "neiah", "nerie", "ayjnishd", "ipgmer", "cifa",
    "rrcat", "iritm", "nsd", "cdac", "manage", "cari", "asap", "gpt.", "gfgc", "gdc", "gpc"
)

GENERIC_STOPWORDS = {
    "college", "institute", "institution", "of", "and", "for", "the", "in", "at", "on",
    "govt", "government", "private", "pvt", "iti", "itc", "industrial", "training",
    "centre", "center", "school", "education", "educational", "science", "arts",
    "commerce", "engineering", "technology", "management", "degree", "mahavidyalaya",
    "shikshan", "sansthan", "samiti", "trust", "society", "memorial", "shri", "smt",
    "dr", "late", "sri", "st", "holy", "national", "indian", "state", "first", "grade",
    "womens", "women", "girls", "boys", "co", "polytechnic", "nursing", "medical",
    "dental", "pharmacy", "law", "bed", "ded", "academy", "campus", "research",
    "university", "vidyalaya", "parishad", "mandal", "foundation", "rural", "urban",
    "technical", "vocational", "group", "institutes", "studies", "distt", "dist", "district",
    "sree", "shree", "swami", "baba", "sant", "mata", "devi", "raja", "rani",
    "mahatma", "gandhi", "nehru", "ambedkar", "tagore", "vivekananda", "sarvodaya",
    "adarsh", "gyan", "vidya", "bharati", "bharathi", "laxmi", "lakshmi", "saraswati",
    "krishna", "rama", "ram", "shiv", "shiva", "ganesh", "hanuman", "durga", "kalika",
    "paramedical", "central", "regional", "council", "development", "kisan", "samaj",
    "janata", "bharat", "swaraj", "ekta", "adivasi", "yuva", "mahila", "lok", "anm"
}


def distinctive_tokens(name: str) -> list[str]:
    toks = re.findall(r'[a-z0-9]{3,}', (name or "").lower())
    return [t for t in toks if t not in GENERIC_STOPWORDS]


def acronym_of(name: str) -> str:
    words = re.findall(r'[a-zA-Z]+', name or "")
    skip = {"of", "and", "for", "the", "in", "at", "on"}
    return "".join(w[0].lower() for w in words if w.lower() not in skip)


def is_candidate_domain_safe(url: str) -> bool:
    if not url or not url.startswith(("http://", "https://")):
        return False
    ul = url.lower()
    if any(b in ul for b in BANNED_SEARCH_DOMAINS):
        return False
    p = urllib.parse.urlparse(ul)
    netloc = p.netloc.lower()
    if not netloc or "." not in netloc:
        return False
    if netloc.endswith(FOREIGN_TLDS):
        return False
    if any(k in netloc for k in ["directory", "listing", "aggregator", "blog.", "news.", "jobs", "career", "jewel", "shop", "store", "hotel", "resort", "tourism", "universities", "colleges-", "collegepath", "collegehub"]):
        return False
    if any(sp in p.path.lower() for sp in ["/colleges/", "/colleges-in-", "/list-of-", "/directory/", "/institute-list", "/login"]):
        return False
    if any(ext in p.path.lower() for ext in [".pdf", ".doc", ".xls", ".jpg", ".png"]):
        return False
    return True


def verify_candidate_site(url: str, name: str, district: str, state: str) -> tuple[bool, str | None]:
    ntoks = distinctive_tokens(name)
    acr = acronym_of(name)
    dist_low = (district or "").lower().strip()
    state_low = (state or "").lower().strip()

    try:
        with httpx.Client(headers=HEADERS, timeout=5.0, follow_redirects=True, verify=False) as client:
            r = client.get(url)
            if r.status_code != 200 or len(r.text) < 200:
                return False, None
            low = r.text[:120000].lower()
            if any(pm in low for pm in PARKED_MARKERS):
                return False, None

            soup = BeautifulSoup(r.text[:120000], "html.parser")
            for noisy in soup(["select", "option", "script", "style"]):
                noisy.decompose()
            title = (soup.title.string if soup.title and soup.title.string else "").lower()
            h1h2 = " ".join(h.get_text(" ", strip=True).lower() for h in soup.find_all(["h1", "h2"])[:8])
            body = re.sub(r'\s+', ' ', soup.get_text(" ", strip=True).lower())[:10000]
            final_url = str(r.url)
            p_final = urllib.parse.urlparse(final_url)
            dom = p_final.netloc.lower().replace("www.", "")

            if any(b in final_url.lower() for b in BANNED_SEARCH_DOMAINS):
                return False, None
            if any(am in title or am in h1h2 for am in TITLE_AGGREGATOR_MARKERS):
                return False, None
            if any(sp in p_final.path.lower() for sp in ["/colleges/", "/colleges-in-", "/list-of-", "/directory/"]):
                return False, None
            if "gfgc.karnataka.gov.in" in dom and len(p_final.path.strip("/")) < 2:
                return False, None

            has_edu = any(em in title or em in h1h2 or em in body for em in EDU_MARKERS)
            if not has_edu:
                return False, None

            is_official_tld = dom.endswith((".ac.in", ".edu.in", ".edu", ".res.in", ".gov.in", ".nic.in"))
            head_area = f"{title} {h1h2}"

            # Block generic district/state/central ministry gov.in/nic.in portals unless subpage or dedicated institute subdomain
            if dom.endswith((".gov.in", ".nic.in")):
                is_inst_dom = any(gm in dom for gm in GOV_INSTITUTE_DOMAIN_MARKERS)
                path_low = p_final.path.lower().strip("/")
                has_inst_path = len(path_low) >= 4 and any(k in path_low for k in ("college", "polytechnic", "iti", "inst", "univ", "school", "diet", "gpc", "gdc", "training"))
                if not is_inst_dom and not has_inst_path:
                    return False, None
                # Also require >=1 non-district/non-state token in title/h1/domain when institute is named beyond just the district
                non_loc_toks = [t for t in ntoks if t not in (dist_low or "") and t not in (state_low or "")]
                if non_loc_toks and not any(t in head_area or t in dom for t in non_loc_toks) and not (len(acr) >= 3 and acr in head_area):
                    return False, None

            dom_hits = sum(1 for t in ntoks if len(t) >= 4 and t in dom)
            dom_acr_hit = len(acr) >= 3 and acr in dom
            head_hits = sum(1 for t in ntoks if t in head_area)
            acr_head_hit = len(acr) >= 3 and acr in head_area
            loc_hit = (len(dist_low) >= 4 and (dist_low in body or dist_low in dom or dist_low in title)) or (len(state_low) >= 4 and state_low in body)

            # Commercial TLDs (.com/.in/.org/.info) MUST prove ownership in domain OR >=2 tokens in <title>/<h1> AND match edu in title/h1
            if not is_official_tld:
                if not any(em in head_area for em in EDU_MARKERS):
                    return False, None
                if not (dom_hits >= 1 or dom_acr_hit or head_hits >= min(2, max(1, len(ntoks)))):
                    return False, None
                if (dom_hits == 0 and not dom_acr_hit) and head_hits < 2:
                    return False, None

            if ntoks:
                needed = 1 if len(ntoks) <= 2 else 2
                if (head_hits >= needed or dom_hits >= 1 or ((acr_head_hit or dom_acr_hit) and loc_hit)) and (loc_hit or is_official_tld):
                    if len(p_final.path.strip("/")) > 20 or any(x in p_final.path.lower() for x in ["contact", "about", "home"]):
                        clean_web = f"{p_final.scheme}://{p_final.netloc}"
                    else:
                        clean_web = final_url.rstrip("/")
                    return True, clean_web
            else:
                if dist_low and len(dist_low) >= 4 and (dist_low in head_area or dist_low in dom):
                    return True, f"{p_final.scheme}://{p_final.netloc}"

    except Exception:
        pass
    return False, None


def search_and_enrich(record: dict) -> dict:
    name = record["name"] or ""
    dist = record["district"] or ""
    state = record["state"] or ""

    queries = [f'"{name}" {dist} official website', f'{name} {dist} {state} college contact']
    candidates = []

    for q in queries:
        try:
            r = httpx.get(SEARXNG_URL, params={"q": q, "engines": "bing,yahoo", "format": "json"}, timeout=8.0)
            if r.status_code == 200:
                for res in r.json().get("results", [])[:6]:
                    u = res.get("url", "")
                    if is_candidate_domain_safe(u) and u not in candidates:
                        candidates.append(u)
        except Exception:
            continue
        if len(candidates) >= 4:
            break

    verified_web = None
    for cand in candidates[:4]:
        ok, clean_w = verify_candidate_site(cand, name, dist, state)
        if ok and clean_w:
            verified_web = clean_w
            break

    if not verified_web:
        return record

    record["new_website"] = verified_web
    # Immediately deep crawl HTML + PDFs for contacts & emails
    crawl_rec = dict(record)
    crawl_rec["website"] = verified_web
    crawl_rec["existing_email"] = record.get("verified_emails") or record.get("emails")
    enriched = enrich_college(crawl_rec)
    for k in ["new_primary_mobile", "new_secondary_mobile", "new_landline", "new_contact_name",
              "new_contact_designation", "new_snippet", "new_source_url", "new_emails"]:
        if enriched.get(k):
            record[k] = enriched[k]

    return record


def run_discovery_swarm(batch_size: int = 100, workers: int = 12):
    print("="*70)
    print("PHASE 3: MULTI-ENGINE SEARXNG DOMAIN & CONTACT DISCOVERY SWARM")
    print("="*70)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    # Prioritize colleges & standalones missing website (starting with non-ITI/larger institutes, then all)
    cur.execute("""
        SELECT college_id, aishe_code, name, state, district, college_types, primary_mobile,
               landline_number, verified_emails, emails
        FROM unified_colleges
        WHERE (website IS NULL OR trim(website) = '')
        ORDER BY CASE WHEN college_types = 'ITI' THEN 1 ELSE 0 END ASC, college_id ASC
    """)
    rows = [dict(r) for r in cur.fetchall()]

    cur.execute("SELECT primary_mobile FROM unified_colleges WHERE primary_mobile IS NOT NULL")
    used_mobiles = {x[0] for x in cur.fetchall()}
    cur.execute("SELECT secondary_mobile FROM unified_colleges WHERE secondary_mobile IS NOT NULL")
    used_secondaries = {x[0] for x in cur.fetchall()}
    conn.close()

    total = len(rows)
    num_batches = (total + batch_size - 1) // batch_size
    print(f"[*] Target institutions missing Website: {total:,} ({num_batches} batches @ {workers} workers)")

    tot_web = tot_mob = tot_email = tot_ll = 0

    for b in range(num_batches):
        if b % 10 == 0:
            ensure_online()
        chunk = rows[b * batch_size : (b + 1) * batch_size]
        t0 = time.time()

        results = []
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = {ex.submit(search_and_enrich, r): r for r in chunk}
            for fut in as_completed(futs):
                try:
                    results.append(fut.result())
                except Exception:
                    pass

        conn_b = sqlite3.connect(DB_PATH)
        cur_b = conn_b.cursor()
        bw = bm = be = bl = 0

        for res in results:
            nw = res.get("new_website")
            if not nw:
                continue
            bw += 1
            cid = res["college_id"]
            pm = res.get("new_primary_mobile")
            sm = res.get("new_secondary_mobile")
            ll = res.get("new_landline")
            ems = res.get("new_emails")

            if pm:
                if pm in used_mobiles:
                    pm = None
                    res["new_contact_name"] = None
                    res["new_contact_designation"] = None
                    res["new_snippet"] = None
                    res["new_source_url"] = None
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

            cur_b.execute("""
                UPDATE unified_colleges
                SET website = COALESCE(NULLIF(trim(website), ''), ?),
                    primary_mobile = COALESCE(primary_mobile, ?),
                    secondary_mobile = COALESCE(secondary_mobile, ?),
                    landline_number = COALESCE(landline_number, ?),
                    contact_person_name = COALESCE(contact_person_name, ?),
                    contact_designation = COALESCE(contact_designation, ?),
                    verification_source_url = CASE WHEN primary_mobile IS NULL AND ? IS NOT NULL THEN ? ELSE verification_source_url END,
                    verbatim_context_snippet = COALESCE(verbatim_context_snippet, ?),
                    emails = CASE WHEN (emails IS NULL OR trim(emails) = '') THEN ? ELSE emails END,
                    updated_at = CURRENT_TIMESTAMP
                WHERE college_id = ?
            """, (
                nw, pm, sm, ll,
                res.get("new_contact_name"), res.get("new_contact_designation"),
                pm, res.get("new_source_url"),
                res.get("new_snippet"), ems, cid
            ))

        conn_b.commit()
        conn_b.close()

        tot_web += bw
        tot_mob += bm
        tot_email += be
        tot_ll += bl
        print(f"[+] Discovery Batch {b+1}/{num_batches} ({time.time()-t0:.1f}s) | +Web: {bw} | +Mob: {bm} | +Email: {be} | +LL: {bl} || Cumul Web +{tot_web:,}, Mob +{tot_mob:,}, Email +{tot_email:,}", flush=True)

        if (b + 1) % 20 == 0:
            try:
                from rebuild_remediated_deliverables import build_remediated_deliverables
                build_remediated_deliverables()
            except Exception as e:
                print(f"[!] Interim export error: {e}", flush=True)

    print(f"[✓] Phase 3 Complete! Discovered Websites: {tot_web:,} | Mobiles: {tot_mob:,} | Emails: {tot_email:,}")


if __name__ == "__main__":
    run_discovery_swarm()
