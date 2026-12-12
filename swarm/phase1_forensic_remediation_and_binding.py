"""
IntelCore Phase 1 Forensic Remediation, Entity-Binding Verification & AISHE Restoration Engine
Executes:
1. Restore valid Karnataka gfgc.kar.nic.in/<slug>/ & unmerged clean AISHE websites (blocking aishe.gov.in, facebook, google, etc.).
2. Repair malformed URLs (,org -> .org, ww. -> www., uppercase WWW., etc.).
3. Deep Email Forensic Cleanse: strip ISP/aggregator/calendar/placeholder emails & unaffiliated council/directorate bleed (>5 shared occurrences not matching college name).
4. Live HTTP Entity-Binding Audit across ALL non-AISHE / non-edu/ac.in domains & all primary_mobile verification_source_urls:
   Purges commercial brands (gaana, apple, spotify, maxbhi, ajmal, arvind, viswajewels, amrapalijewels, hindikiduniya, etc.), parked domains, and unrelated sites along with their tainted contacts.
5. Expanded Indian STD Landline Disambiguation & Collision Lock (0 shared numbers).
6. Atomic audit logging to purged_audit_log.
"""

import os
import re
import sqlite3
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
import httpx
from bs4 import BeautifulSoup
import warnings

warnings.filterwarnings("ignore")

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data/unified_master.db")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-IN,en-GB,en;q=0.9,hi;q=0.8"
}

BANNED_EMAIL_SUBSTRINGS = [
    "airtel.com", "press@google.com", "@group.calendar.google.com", "noreply", "no-reply",
    "shiksha.com", "collegedunia", "careers360", "justdial", "sulekha", "indiamart",
    "collegekampus", "targetstudy", "getmyuni", "collegedekho", "vidyavision",
    "wixpress.com", "sentry.io", "example.com", "yourdomain", "yourschoolemail",
    "test@test", "admin@test", "godaddy.com", "hostinger", "namecheap", "wordpress.com",
    "cloudflare", "email@email", "info@domain", "contact@domain", "name@domain",
    "donotreply", "mailer-daemon", "webmaster@wix", "privacy@"
]

EXPLICIT_BAD_DOMAINS = [
    "gaana.com", "spotify.com", "apple.com", "maxbhi.com", "ajmal.com", "amrapalijewels.com",
    "anupam.com", "anupamrasayan.com", "hindikiduniya.com", "arthbyemcure.com", "arvind.com",
    "tirupatibalaji.ap.gov.in", "viswajewels.com", "poisoncenters.org", "cgiedinburgh.gov.in",
    "youtube.com", "facebook.com", "instagram.com", "twitter.com", "x.com", "linkedin.com",
    "wikipedia.org", "wikimedia.org", "amazon.", "flipkart.", "justdial.", "shiksha.",
    "collegedunia.", "careers360.", "sulekha.", "indiamart.", "collegekampus.",
    "aishe.gov.in", "highereducation.mp.gov.in", "gujhealth.gov.in", "assamnursingcouncil.com",
    "google.com", "bing.com", "yahoo.com", "quora.com", "reddit.com", "pinterest.",
    "scribd.com", "slideshare.net", "archive.org", "github.com", "medium.com"
]

PARKED_MARKERS = [
    "domain is for sale", "buy this domain", "this domain has expired", "godaddy",
    "hugedomains", "sedoparking", "dan.com", "afternic", "parked free", "domain parking",
    "airtel broadband", "account suspended", "cgi-sys/suspendedpage", "default web site page",
    "index of /", "apache2 ubuntu default page", "welcome to nginx"
]

EDU_MARKERS = [
    "college", "institute", "institution", "university", "iti", "industrial training",
    "polytechnic", "principal", "director", "admission", "department", "faculty",
    "ncvt", "aishe", "aicte", "naac", "ugc", "education", "educational", "student",
    "campus", "course", "courses", "academ", "syllabus", "exam", "mahavidyalaya",
    "vidyalaya", "shikshan", "sansthan", "nursing", "medical", "pharmacy", "engineering",
    "research", "laboratory", "hospital", "trust", "society", "school", "degree",
    "registrar", "placement", "iqac", "nirf", "affiliation", "affiliated", "library"
]

COMMERCIAL_NOISE_MARKERS = [
    "jewel", "perfume", "attar", "fragrance", "spare parts", "oneplus", "iphone",
    "playlist", "lyrics", "spotify", "buy now", "add to cart", "shopping cart",
    "checkout", "textile", "apparel", "darshan", "temple", "poison control",
    "consulate general", "essay in hindi", "nibandh"
]

GENERIC_NAME_STOPWORDS = {
    "college", "institute", "institution", "of", "and", "for", "the", "in", "at", "on",
    "govt", "government", "private", "pvt", "iti", "itc", "industrial", "training",
    "centre", "center", "school", "education", "educational", "science", "arts",
    "commerce", "engineering", "technology", "management", "degree", "mahavidyalaya",
    "shikshan", "sansthan", "samiti", "trust", "society", "memorial", "shri", "smt",
    "dr", "late", "sri", "st", "holy", "national", "indian", "state", "first", "grade",
    "womens", "women", "girls", "boys", "co", "polytechnic", "nursing", "medical",
    "dental", "pharmacy", "law", "bed", "ded", "academy", "campus", "research",
    "university", "vidyalaya", "parishad", "mandal", "foundation", "rural", "urban",
    "technical", "vocational", "group", "institutes", "studies", "distt", "dist", "district"
}

STD_LANDLINE_PATTERNS = [
    (r'^11[246]\d{7}$', r'(?:011|\+91[\s\-]?0?11|011[\s\-])', '011-'),
    (r'^22[246]\d{7}$', r'(?:022|\+91[\s\-]?0?22|022[\s\-])', '022-'),
    (r'^33[246]\d{7}$', r'(?:033|\+91[\s\-]?0?33|033[\s\-])', '033-'),
    (r'^44[246]\d{7}$', r'(?:044|\+91[\s\-]?0?44|044[\s\-])', '044-'),
    (r'^40[246]\d{7}$', r'(?:040|\+91[\s\-]?0?40|040[\s\-])', '040-'),
    (r'^20[246]\d{7}$', r'(?:020|\+91[\s\-]?0?20|020[\s\-])', '020-'),
    (r'^80[2346]\d{7}$', r'(?:080|\+91[\s\-]?0?80|080[\s\-])', '080-'),
    (r'^79[2346]\d{7}$', r'(?:079|\+91[\s\-]?0?79|079[\s\-])', '079-'),
    (r'^657\d{7}$', r'(?:0657|\+91[\s\-]?0?657|0657[\s\-])', '0657-'),
    (r'^612\d{7}$', r'(?:0612|\+91[\s\-]?0?612|0612[\s\-])', '0612-'),
    (r'^755[234]\d{6}$', r'(?:0755|\+91[\s\-]?0?755|0755[\s\-])', '0755-'),
    (r'^731[234]\d{6}$', r'(?:0731|\+91[\s\-]?0?731|0731[\s\-])', '0731-'),
    (r'^821[234]\d{6}$', r'(?:0821|\+91[\s\-]?0?821|0821[\s\-])', '0821-'),
    (r'^891[234]\d{6}$', r'(?:0891|\+91[\s\-]?0?891|0891[\s\-])', '0891-'),
    (r'^712[234]\d{6}$', r'(?:0712|\+91[\s\-]?0?712|0712[\s\-])', '0712-'),
    (r'^674[234]\d{6}$', r'(?:0674|\+91[\s\-]?0?674|0674[\s\-])', '0674-'),
    (r'^651[234]\d{6}$', r'(?:0651|\+91[\s\-]?0?651|0651[\s\-])', '0651-'),
    (r'^761[234]\d{6}$', r'(?:0761|\+91[\s\-]?0?761|0761[\s\-])', '0761-'),
    (r'^751[234]\d{6}$', r'(?:0751|\+91[\s\-]?0?751|0751[\s\-])', '0751-'),
    (r'^771[234]\d{6}$', r'(?:0771|\+91[\s\-]?0?771|0771[\s\-])', '0771-'),
    (r'^824[234]\d{6}$', r'(?:0824|\+91[\s\-]?0?824|0824[\s\-])', '0824-'),
    (r'^836[234]\d{6}$', r'(?:0836|\+91[\s\-]?0?836|0836[\s\-])', '0836-'),
]


def repair_url(u: str) -> str | None:
    if not u:
        return None
    s = str(u).strip()
    if not s or s.lower() in {"-", "--", "na", "n/a", "nil", "none", "null"}:
        return None
    # Fix common punctuation typos
    s = re.sub(r',+(org|com|in|edu|ac|net)\b', r'.\1', s, flags=re.IGNORECASE)
    s = re.sub(r'^https?://+', lambda m: m.group(0).lower(), s, flags=re.IGNORECASE)
    if re.match(r'^ww\.[a-z0-9]', s, flags=re.IGNORECASE):
        s = "www." + s[3:]
    elif re.match(r'^https?://ww\.[a-z0-9]', s, flags=re.IGNORECASE):
        s = re.sub(r'^(https?://)ww\.', r'\1www.', s, flags=re.IGNORECASE)
    # Normalize scheme + netloc case
    if not s.startswith(("http://", "https://")):
        s = "http://" + s
    try:
        p = urllib.parse.urlparse(s)
        netloc = p.netloc.lower().strip()
        if "." not in netloc or len(netloc) < 4:
            return None
        # Reject truncated netlocs missing valid TLD
        tld = netloc.split(".")[-1].split(":")[0]
        if len(tld) < 2 or not tld.isalpha():
            return None
        return urllib.parse.urlunparse((p.scheme.lower(), netloc, p.path, p.params, p.query, ""))
    except Exception:
        return None


def name_tokens(name: str) -> list[str]:
    if not name:
        return []
    toks = re.findall(r'[a-z0-9]{3,}', name.lower())
    return [t for t in toks if t not in GENERIC_NAME_STOPWORDS]


def acronym_of(name: str) -> str:
    words = re.findall(r'[a-zA-Z]+', name or "")
    skip = {"of", "and", "for", "the", "in", "at", "on"}
    letters = [w[0].lower() for w in words if w.lower() not in skip]
    return "".join(letters)


def is_explicit_bad_url(url: str) -> bool:
    if not url:
        return False
    ul = url.lower()
    if any(b in ul for b in EXPLICIT_BAD_DOMAINS):
        # Allow gfgc.kar.nic.in/<college_slug>
        if "gfgc.kar.nic.in/" in ul:
            p = urllib.parse.urlparse(ul).path.strip("/")
            return len(p) < 2
        return True
    p = urllib.parse.urlparse(ul if "://" in ul else "http://" + ul)
    # Specific district whos-who collectorate portals are never college portals
    if ("gov.in" in p.netloc or "nic.in" in p.netloc) and ("whos-who" in p.path or "about-district" in p.path):
        return True
    return False


def verify_live_entity_binding(row: dict) -> dict:
    """
    Live HTTP check for non-AISHE / non-academic-TLD URLs & sources.
    Verifies the target page is NOT a commercial brand, parked page, or unrelated entity.
    """
    cid = row["college_id"]
    name = row["name"] or ""
    dist = (row["district"] or "").lower().strip()
    url = row["check_url"]

    out = {"college_id": cid, "valid": True, "reason": None, "details": None, "check_url": url}

    if is_explicit_bad_url(url):
        out["valid"] = False
        out["reason"] = "EXPLICIT_NON_INSTITUTIONAL_DOMAIN"
        out["details"] = f"Blocked non-institutional/commercial URL: {url}"
        return out

    u = url if url.startswith(("http://", "https://")) else "http://" + url
    resp = None
    try:
        with httpx.Client(headers=HEADERS, timeout=6.0, follow_redirects=True, verify=False) as client:
            try:
                resp = client.get(u)
            except Exception:
                if u.startswith("http://"):
                    resp = client.get("https://" + u[7:])
    except Exception:
        # Network timeout/DNS dead: keep website only if domain tokens/acronym clearly match college name;
        # wait - if it's an unrelated domain unreachable right now, check domain token overlap strictly
        dom = urllib.parse.urlparse(u).netloc.lower().replace("www.", "")
        ntoks = name_tokens(name)
        acr = acronym_of(name)
        if dom.endswith((".ac.in", ".edu.in", ".edu", ".res.in")):
            return out
        if any(t in dom for t in ntoks) or (len(acr) >= 3 and acr in dom) or (dist and len(dist) >= 4 and dist in dom):
            return out
        # No token match + unreachable: cannot trust unverified non-AISHE commercial .com/.org domain
        out["valid"] = False
        out["reason"] = "UNREACHABLE_UNVERIFIED_DOMAIN"
        out["details"] = f"Domain unreachable and zero name-token overlap: {url}"
        return out

    if resp is None:
        return out

    if resp.status_code in (404, 410, 500, 502, 503):
        # Keep only if AISHE or .edu/.ac.in, else wait — if a non-AISHE source gives 404, primary_mobile must be purged anyway
        if row["has_primary_mobile"] and row["check_field"] == "source":
            out["valid"] = False
            out["reason"] = f"SOURCE_HTTP_{resp.status_code}"
            out["details"] = f"HTTP {resp.status_code} on source {url}"
            return out
        return out

    html_low = resp.text[:150000].lower()
    if any(pm in html_low for pm in PARKED_MARKERS):
        out["valid"] = False
        out["reason"] = "PARKED_OR_EXPIRED_DOMAIN"
        out["details"] = f"Parked/expired domain page on {url}"
        return out

    soup = BeautifulSoup(resp.text[:150000], "html.parser")
    title = (soup.title.string if soup.title and soup.title.string else "").lower()
    headers_txt = " ".join(h.get_text(" ", strip=True).lower() for h in soup.find_all(["h1", "h2"])[:10])
    body_txt = re.sub(r'\s+', ' ', soup.get_text(" ", strip=True).lower())[:12000]

    has_edu = any(em in body_txt or em in title for em in EDU_MARKERS)
    ntoks = name_tokens(name)
    acr = acronym_of(name)
    dom = urllib.parse.urlparse(str(resp.url)).netloc.lower().replace("www.", "")

    token_hits_body = sum(1 for t in ntoks if t in body_txt or t in title or t in headers_txt or t in dom)
    acr_hit = len(acr) >= 3 and (acr in title or acr in headers_txt or acr in dom)
    dist_hit = len(dist) >= 4 and dist in (body_txt + " " + dom)
    has_commercial = any(cm in title or cm in headers_txt for cm in COMMERCIAL_NOISE_MARKERS)

    if has_commercial and token_hits_body < 2 and not has_edu:
        out["valid"] = False
        out["reason"] = "COMMERCIAL_BRAND_MISMATCH"
        out["details"] = f"Commercial page '{title[:80]}' does not belong to '{name}'"
        return out

    if not has_edu and token_hits_body == 0 and not acr_hit:
        out["valid"] = False
        out["reason"] = "ZERO_ENTITY_BINDING"
        out["details"] = f"Page title '{title[:80]}' lacks educational markers & institution tokens for '{name}'"
        return out

    # Strict check for ITI / Nursing / Degree colleges on commercial .com/.net/.in URLs when snippet didn't match name
    if has_commercial and not dist_hit and not acr_hit and token_hits_body == 0:
        out["valid"] = False
        out["reason"] = "COMMERCIAL_BRAND_MISMATCH"
        out["details"] = f"Commercial content on {url} unrelated to '{name}'"
        return out

    return out


def clean_email_list(raw_str: str, shared_bad_emails: set, cname: str) -> tuple[str | None, list[str]]:
    if not raw_str or not str(raw_str).strip():
        return None, []
    cname_toks = set(name_tokens(cname))
    parts = [p.strip().lower() for p in re.split(r'[;,\s]+', str(raw_str)) if p.strip()]
    kept = []
    purged = []
    for em in parts:
        # Clean stray e-mail- prefix if present
        if em.startswith("e-mail-"):
            em = em[7:]
        if "@" not in em or len(em) > 95:
            purged.append(em)
            continue
        local, dom = em.split("@", 1)
        if not local or not dom or "." not in dom:
            purged.append(em)
            continue
        # Reject image filenames or junk substrings
        if any(em.endswith(ext) for ext in [".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".css", ".js"]):
            purged.append(em)
            continue
        if any(b in em for b in BANNED_EMAIL_SUBSTRINGS):
            purged.append(em)
            continue
        # Typo TLDs like gmail.co / yahoo.co / rediffmail.co
        if dom in {"gmail.co", "yahoo.co", "hotmail.co", "rediffmail.co", "outlook.co"}:
            purged.append(em)
            continue
        # Shared council / directorate / aggregator bleed check
        if em in shared_bad_emails:
            dom_main = dom.split(".")[0]
            if not any(t in dom or t in local for t in cname_toks):
                purged.append(em)
                continue
        if em not in kept:
            kept.append(em)
    return ("; ".join(kept) if kept else None), purged


def run_phase1():
    print("="*70)
    print("PHASE 1: FORENSIC REMEDIATION, ENTITY-BINDING AUDIT & AISHE RESTORATION")
    print("="*70)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    audit_events = []

    # 1. Restore valid gfgc.kar.nic.in/<slug>/ & unmerged clean AISHE websites
    print("\n[1/6] Restoring genuine Karnataka GFGC & unmerged official AISHE websites...")
    cur.execute("SELECT aishe_code, website FROM aishe_official_registry WHERE website IS NOT NULL AND trim(website) != ''")
    aishe_raw = cur.fetchall()
    aishe_webs = {}
    for r in aishe_raw:
        rw = repair_url(r["website"])
        if rw and not is_explicit_bad_url(rw):
            # Allow gfgc.kar.nic.in/<slug>/ but block root gfgc.kar.nic.in/
            aishe_webs[r["aishe_code"]] = rw

    cur.execute("SELECT college_id, aishe_code, name, district, website FROM unified_colleges WHERE website IS NULL OR trim(website) = ''")
    restored = 0
    for r in cur.fetchall():
        ac = r["aishe_code"]
        if ac in aishe_webs:
            cur.execute("UPDATE unified_colleges SET website = ? WHERE college_id = ?", (aishe_webs[ac], r["college_id"]))
            restored += 1
    conn.commit()
    print(f"[+] Restored {restored:,} clean official websites directly from AISHE registry (incl. GFGC sub-portals).")

    # 2. URL Normalization & Explicit Bad URL Purge
    print("\n[2/6] Repairing malformed URLs & purging explicit commercial/social/aggregator URLs...")
    cur.execute("SELECT college_id, name, state, district, website, primary_mobile, verification_source_url FROM unified_colleges")
    url_updates = []
    explicit_purges = 0
    for r in cur.fetchall():
        cid = r["college_id"]
        w = r["website"]
        src = r["verification_source_url"]
        new_w = repair_url(w) if w else None
        if w and not new_w:
            audit_events.append((cid, r["name"], r["state"], r["district"], "website", w, "MALFORMED_UNFIXABLE_URL", f"Invalid syntax: {w}"))
        if new_w and is_explicit_bad_url(new_w):
            audit_events.append((cid, r["name"], r["state"], r["district"], "website", new_w, "EXPLICIT_NON_INSTITUTIONAL_DOMAIN", f"Blocked non-institutional URL: {new_w}"))
            new_w = None
            explicit_purges += 1

        if src and is_explicit_bad_url(src):
            if r["primary_mobile"]:
                audit_events.append((cid, r["name"], r["state"], r["district"], "primary_mobile", r["primary_mobile"], "NON_INSTITUTIONAL_SOURCE", f"Contact came from non-institutional URL: {src}"))
            cur.execute("""
                UPDATE unified_colleges
                SET website = ?, primary_mobile = NULL, secondary_mobile = NULL, landline_number = NULL,
                    contact_person_name = NULL, contact_designation = NULL,
                    verification_source_url = NULL, verbatim_context_snippet = NULL
                WHERE college_id = ?
            """, (new_w, cid))
        elif new_w != w:
            url_updates.append((new_w, cid))

    if url_updates:
        cur.executemany("UPDATE unified_colleges SET website = ? WHERE college_id = ?", url_updates)
    conn.commit()
    print(f"[+] Repaired/Normalized {len(url_updates):,} URLs | Purged {explicit_purges:,} explicit commercial/social domains.")

    # 3. Email Forensic Cleanse
    print("\n[3/6] Executing Deep Email Forensic Cleanse...")
    cur.execute("SELECT college_id, name, state, district, verified_emails, emails FROM unified_colleges WHERE verified_emails IS NOT NULL OR emails IS NOT NULL")
    email_rows = cur.fetchall()

    # Count individual emails appearing across >5 colleges
    freq = {}
    for r in email_rows:
        seen_in_row = set()
        for col_val in (r["verified_emails"], r["emails"]):
            if col_val:
                for p in re.split(r'[;,\s]+', str(col_val).lower()):
                    p = p.strip()
                    if "@" in p:
                        seen_in_row.add(p)
        for p in seen_in_row:
            freq[p] = freq.get(p, 0) + 1

    shared_bad_emails = {em for em, cnt in freq.items() if cnt > 5}
    print(f"[*] Identified {len(shared_bad_emails)} high-frequency emails (>5 institutions) to audit against college names.")

    email_updates = []
    purged_email_count = 0
    for r in email_rows:
        cid = r["college_id"]
        new_ve, p1 = clean_email_list(r["verified_emails"], shared_bad_emails, r["name"] or "")
        new_em, p2 = clean_email_list(r["emails"], shared_bad_emails, r["name"] or "")
        if new_ve != r["verified_emails"] or new_em != r["emails"]:
            email_updates.append((new_ve, new_em, cid))
            for bad_e in set(p1 + p2):
                purged_email_count += 1
                audit_events.append((cid, r["name"], r["state"], r["district"], "verified_emails", bad_e, "EMAIL_HYGIENE_OR_BLEED_PURGE", f"Purged bad/shared email: {bad_e}"))

    if email_updates:
        cur.executemany("UPDATE unified_colleges SET verified_emails = ?, emails = ? WHERE college_id = ?", email_updates)
    conn.commit()
    print(f"[+] Cleaned {len(email_updates):,} rows | Purged {purged_email_count:,} junk/calendar/aggregator/bleed email tokens.")

    # 4. Live HTTP Entity-Binding Audit on Non-AISHE, Non-.ac.in/.edu.in Domains & Primary Mobile Sources
    print("\n[4/6] Running Live HTTP Entity-Binding Audit on non-AISHE domains & primary_mobile sources...")
    cur.execute("""
        SELECT college_id, aishe_code, name, district, state, website, primary_mobile, verification_source_url
        FROM unified_colleges
        WHERE (website IS NOT NULL AND trim(website) != '')
           OR (primary_mobile IS NOT NULL AND verification_source_url IS NOT NULL)
    """)
    candidates_to_check = []
    for r in cur.fetchall():
        ac = r["aishe_code"]
        web = r["website"]
        src = r["verification_source_url"]
        pm = r["primary_mobile"]

        # Choose URL to audit: verification_source_url first if pm exists & isn't AISHE, else website if non-AISHE & non-.ac.in/.edu.in
        aishe_dom = None
        if ac in aishe_webs:
            aishe_dom = urllib.parse.urlparse(aishe_webs[ac]).netloc.lower().replace("www.", "")

        check_url = None
        check_field = None
        if pm and src:
            s_dom = urllib.parse.urlparse(src.lower()).netloc.replace("www.", "")
            if not (aishe_dom and aishe_dom in s_dom) and not s_dom.endswith((".ac.in", ".edu.in", ".edu", ".res.in")):
                check_url = src
                check_field = "source"
        if not check_url and web:
            w_dom = urllib.parse.urlparse(web.lower()).netloc.replace("www.", "")
            if not (aishe_dom and aishe_dom in w_dom) and not w_dom.endswith((".ac.in", ".edu.in", ".edu", ".res.in")):
                check_url = web
                check_field = "website"

        if check_url:
            candidates_to_check.append({
                "college_id": r["college_id"],
                "name": r["name"],
                "district": r["district"],
                "state": r["state"],
                "website": web,
                "has_primary_mobile": bool(pm),
                "primary_mobile": pm,
                "check_url": check_url,
                "check_field": check_field
            })

    print(f"[*] Live-auditing {len(candidates_to_check):,} non-AISHE / commercial-TLD institutional URLs...")
    failed_binding = []
    batch_sz = 500
    for i in range(0, len(candidates_to_check), batch_sz):
        chunk = candidates_to_check[i : i + batch_sz]
        with ThreadPoolExecutor(max_workers=40) as ex:
            futs = {ex.submit(verify_live_entity_binding, c): c for c in chunk}
            for fut in as_completed(futs):
                orig = futs[fut]
                try:
                    res = fut.result()
                    if not res["valid"]:
                        failed_binding.append((orig, res))
                except Exception:
                    pass
        print(f"    Audited {min(i + batch_sz, len(candidates_to_check)):,}/{len(candidates_to_check):,} | Failed entity binding so far: {len(failed_binding):,}")

    for orig, res in failed_binding:
        cid = orig["college_id"]
        if orig["has_primary_mobile"]:
            audit_events.append((cid, orig["name"], orig["state"], orig["district"], "primary_mobile", orig["primary_mobile"], res["reason"], res["details"]))
        if orig["website"] and res["reason"] in ("EXPLICIT_NON_INSTITUTIONAL_DOMAIN", "PARKED_OR_EXPIRED_DOMAIN", "COMMERCIAL_BRAND_MISMATCH", "ZERO_ENTITY_BINDING", "UNREACHABLE_UNVERIFIED_DOMAIN"):
            audit_events.append((cid, orig["name"], orig["state"], orig["district"], "website", orig["website"], res["reason"], res["details"]))
            cur.execute("""
                UPDATE unified_colleges
                SET website = NULL, primary_mobile = NULL, secondary_mobile = NULL, landline_number = NULL,
                    contact_person_name = NULL, contact_designation = NULL,
                    verification_source_url = NULL, verbatim_context_snippet = NULL
                WHERE college_id = ?
            """, (cid,))
        else:
            cur.execute("""
                UPDATE unified_colleges
                SET primary_mobile = NULL, secondary_mobile = NULL,
                    contact_person_name = NULL, contact_designation = NULL,
                    verification_source_url = NULL, verbatim_context_snippet = NULL
                WHERE college_id = ?
            """, (cid,))
    conn.commit()
    print(f"[+] Purged {len(failed_binding):,} non-institutional/commercial/parked URLs and their tainted contacts.")

    # 5. Expanded STD Landline Disambiguation & Collision Check
    print("\n[5/6] Auditing STD landlines & zero-collision integrity...")
    cur.execute("SELECT college_id, name, state, district, primary_mobile, secondary_mobile, landline_number, verbatim_context_snippet FROM unified_colleges WHERE primary_mobile IS NOT NULL")
    std_updates = []
    for r in cur.fetchall():
        pm = str(r["primary_mobile"]).strip()
        snip = (r["verbatim_context_snippet"] or "").lower()
        for num_pat, txt_pat, pfx in STD_LANDLINE_PATTERNS:
            if re.match(num_pat, pm):
                if re.search(txt_pat, snip, re.IGNORECASE) or any(k in snip for k in ["tel", "phone", "ph.", "ph:", "fax", "off.", "office"]):
                    formatted_ll = pfx + pm[len(pfx) - 1:]
                    std_updates.append((formatted_ll, r["college_id"]))
                    audit_events.append((r["college_id"], r["name"], r["state"], r["district"], "primary_mobile", pm, "RECLASSIFIED_AS_LANDLINE", f"Moved {pm} to Landline_Number {formatted_ll}"))
                    break

    if std_updates:
        cur.executemany("""
            UPDATE unified_colleges
            SET landline_number = COALESCE(landline_number, ?),
                primary_mobile = NULL,
                verbatim_context_snippet = NULL
            WHERE college_id = ?
        """, std_updates)

    # Zero cross-college collision kill switch
    cur.execute("SELECT primary_mobile FROM unified_colleges WHERE primary_mobile IS NOT NULL GROUP BY primary_mobile HAVING COUNT(*) > 1")
    dup_pms = [x[0] for x in cur.fetchall()]
    for dpm in dup_pms:
        cur.execute("SELECT college_id, name, state, district FROM unified_colleges WHERE primary_mobile = ?", (dpm,))
        for cr in cur.fetchall():
            audit_events.append((cr["college_id"], cr["name"], cr["state"], cr["district"], "primary_mobile", dpm, "SHARED_NUMBER_COLLISION", "Shared across >1 college"))
        cur.execute("UPDATE unified_colleges SET primary_mobile = NULL, verbatim_context_snippet = NULL WHERE primary_mobile = ?", (dpm,))

    cur.execute("SELECT secondary_mobile FROM unified_colleges WHERE secondary_mobile IS NOT NULL GROUP BY secondary_mobile HAVING COUNT(*) > 1")
    dup_sms = [x[0] for x in cur.fetchall()]
    for dsm in dup_sms:
        cur.execute("UPDATE unified_colleges SET secondary_mobile = NULL WHERE secondary_mobile = ?", (dsm,))

    # Strip orphaned contact metadata if primary_mobile & landline both NULL
    cur.execute("""
        UPDATE unified_colleges
        SET contact_person_name = NULL, contact_designation = NULL
        WHERE primary_mobile IS NULL AND landline_number IS NULL AND (contact_person_name IS NOT NULL OR contact_designation IS NOT NULL)
    """)

    print(f"[+] Reclassified {len(std_updates):,} additional STD landlines | Purged {len(dup_pms)} duplicate primary & {len(dup_sms)} duplicate secondary numbers.")

    # 6. Log all audit events
    print(f"\n[6/6] Committing {len(audit_events):,} audit records to purged_audit_log...")
    cur.executemany("""
        INSERT INTO purged_audit_log (
            college_id, college_name, state, district, field_purged, purged_value, purge_reason, details
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, audit_events)
    conn.commit()
    conn.close()
    print("[✓] Phase 1 Forensic Remediation & Entity-Binding Audit COMPLETE!")


if __name__ == "__main__":
    run_phase1()
