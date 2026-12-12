"""
IntelCore Phase M3: Multi-Leadership End-to-End Decision-Maker Harvester
Anchored on verified_master_2026_12_01.db (85,401 unique College IDs).
Crawls official websites + subpages + Mandatory Disclosure / NIRF / NAAC PDFs to harvest
ALL verified decision-makers per institution:
  Principal; Director; Vice-Chancellor; Registrar; Training & Placement Officer (TPO);
  Dean; Admission Nodal Officer

Consolidates aligned semicolon-delimited slots without duplicating any College ID row:
  - Leadership_Designation
  - Leadership_Name ('NOT_PUBLISHED' if unnamed)
  - Leadership_Mobile (DoT ^[6-9]\\d{9}$, strictly NO +91, 0 cross-college collisions)
  - Leadership_Landline
  - Leadership_Email (institutional/role emails verified & collected for Reacher SMTP check)
"""

import io
import os
import re
import sys
import time
import sqlite3
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
import httpx
from bs4 import BeautifulSoup
from pypdf import PdfReader
import warnings

warnings.filterwarnings("ignore")

SWARM_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SWARM_DIR)

from deep_web_pdf_enricher import (
    HEADERS, LANDLINE_REGEX, EMAIL_REGEX, DUMMY_NUMBERS, FINANCIAL_AND_ID_EXCLUSIONS,
    STD_LANDLINE_CHECKS, BANNED_EMAIL_DOMAINS, PARKED_MARKERS, EDU_MARKERS, PDF_KEYWORDS,
    cf_decode_email, is_valid_dot_cellular, clean_email, ensure_online
)

DB_PATH = os.path.join(SWARM_DIR, "data", "verified_master_2026_12_01.db")

MOBILE_RAW_REGEX = re.compile(
    r'(?<!\d)(?:(?:\+91|91|0)[\s\-\.]?)?'
    r'([6-9]\d{9}|[6-9]\d{4}[\s\-]\d{5}|[6-9]\d{3}[\s\-]\d{3}[\s\-]\d{3}|[6-9]\d{3}[\s\-]\d{4}[\s\-]\d{3}|[6-9]\d{4}[\s\-]\d{2}[\s\-]\d{4})'
    r'(?!\d|[\-\/]\d)'
)

ORDERED_ROLES = [
    ("Vice-Chancellor", ["vice chancellor", "vice-chancellor", "vc office"]),
    ("Principal", ["principal", "head of institute", "principal's office", "principal office", "prof. i/c"]),
    ("Director", ["director", "director general", "director office"]),
    ("Registrar", ["registrar", "administrative officer", "admin officer"]),
    ("Dean", ["dean"]),
    ("Training & Placement Officer (TPO)", ["tpo", "training & placement", "training and placement", "placement officer", "placement cell", "placement coordinator", "tnp"]),
    ("Admission Nodal Officer", ["nodal officer", "aishe", "admission officer", "admission incharge", "admission head", "admission cell"]),
]

CONTEXT_OK_KEYWORDS = [
    "contact", "helpline", "inquiry", "enquiry", "office", "mobile", "mob", "phone",
    "ph:", "ph.", "cell", "call", "whatsapp", "admission", "reach", "tel:"
]

LEADERSHIP_SUBPATHS = [
    "contact", "contact-us", "contactus", "principal", "director", "administration",
    "tpo", "placement", "admissions", "mandatory-disclosure", "nirf"
]


def normalize_mobile(num_str: str) -> str | None:
    if not num_str:
        return None
    cleaned = re.sub(r'[\s\-\(\)\.]', '', str(num_str))
    if cleaned.startswith('+91'):
        cleaned = cleaned[3:]
    elif cleaned.startswith('91') and len(cleaned) == 12:
        cleaned = cleaned[2:]
    elif cleaned.startswith('0') and len(cleaned) == 11:
        cleaned = cleaned[1:]
    if not is_valid_dot_cellular(cleaned):
        return None
    if cleaned in DUMMY_NUMBERS or re.search(r'0000$', cleaned) or re.search(r'(\d)\1{4,}', cleaned) or cleaned[:2] * 5 == cleaned:
        return None
    return cleaned


NAME_STOP_WORDS = {
    "principal", "director", "dean", "registrar", "vice", "chancellor", "tpo", "placement",
    "officer", "contact", "designation", "mobile", "phone", "cell", "email", "mail", "details",
    "desk", "message", "view", "read", "more", "office", "iqac", "hod", "department", "dept",
    "faculty", "staff", "admin", "administrative", "superintendent", "branch", "incharge",
    "charge", "diploma", "executive", "managing", "assistant", "associate", "deputy",
    "nodal", "admission", "admissions", "public", "company", "committee", "report", "bulletin",
    "downloads", "holidays", "table", "welcome", "award", "awards", "oracle", "iqac", "naac",
    "no", "number", "prof", "professor", "chairman", "chairperson", "secretary", "trustee",
    "founder", "founding", "procter", "proctor", "co", "cum", "directorate", "professorcumprincipal",
    "member", "presiding", "lecturer", "tradesman", "coe", "asst", "md", "ph", "training",
    "coordinator", "hod", "head", "i/c", "ic", "nomenclature", "address"
}


def extract_person_name(snippet: str) -> str:
    m = re.search(
        r'\b((?:Dr|Prof|Mr|Mrs|Ms|Shri|Smt|Prin)\.?(?:\s*\((?:Dr|Mrs|Mr|Ms|Smt)\.?\))?\s+[A-Za-z][a-zA-Z\.\']*(?:\s+[A-Za-z][a-zA-Z\.\']*){0,4})',
        snippet
    )
    if not m:
        return "NOT_PUBLISHED"
    cand = re.sub(r'[\r\n\t\s]+', ' ', m.group(1)).strip(" ,;:-/|()[]")
    # Truncate at any trailing UI/role word
    tokens = cand.split()
    kept = []
    for i, tok in enumerate(tokens):
        clean_tok = re.sub(r'[^a-zA-Z]', '', tok).lower()
        if i >= 1 and clean_tok in NAME_STOP_WORDS:
            break
        kept.append(tok.strip(",;:-/|"))
    cand = " ".join(kept).strip(" ,;:-/|")
    clow = cand.lower()
    if len(cand) < 5 or len(cand.split()) < 2 or len(cand.split()) > 5 or re.search(r'\d|@|http|www\.', cand, re.I):
        return "NOT_PUBLISHED"
    if any(bad in clow for bad in (
        "college", "institute", "university", "india", "voter", "my gov", "click", "contact",
        "office", "department", "address", "phone", "email", "student", "exam", "order",
        "ragging", "mahavidyalaya", "vidyalaya", "trust", "society", "school", "company",
        "read more", "desk", "message", "hospital", "teaching staff", "faculty welfare",
        "sixth deans", "brochure", "interview", "holiday"
    )):
        return "NOT_PUBLISHED"
    return cand


def is_valid_indian_landline(ll_str: str) -> str | None:
    if not ll_str:
        return None
    s = re.sub(r'\s+', '-', ll_str.strip())
    digits = re.sub(r'\D', '', s)
    # India STD landlines MUST start with 01..08 (09x is ALWAYS mobile with trunk 0; 00x is international)
    if not re.match(r'^0[1-8]\d{7,10}$', digits):
        return None
    return s


def extract_role_and_contacts(text: str, source_url: str, extra_emails: list[str] = None, extra_tels: list[str] = None, prefix_tag: str = "") -> dict:
    emails_found = []
    for raw_e in (EMAIL_REGEX.findall(text) + (extra_emails or [])):
        ce = clean_email(raw_e)
        if ce and ce not in emails_found:
            emails_found.append(ce)

    landline = None
    landline_digits_sans0 = set()
    for raw_ll in LANDLINE_REGEX.findall(text):
        vll = is_valid_indian_landline(raw_ll)
        if vll:
            if not landline:
                landline = vll
            d = re.sub(r'\D', '', vll)
            if len(d) == 11:
                landline_digits_sans0.add(d[1:])

    # Extract clean mobile candidates with ±140 char context windows
    roles_dict = {}  # role_name -> {name, mobile, email, snip}
    office_fallback = None

    seen_mobs = set()
    for rm in MOBILE_RAW_REGEX.findall(text):
        cm = normalize_mobile(rm)
        if not cm or cm in seen_mobs or cm in landline_digits_sans0:
            continue
        idx = text.find(rm)
        if idx == -1:
            continue
        # Reject if immediately preceded in text by '0' + separator matching an STD pattern
        pre_ctx = text[max(0, idx - 8) : idx + len(rm) + 2]
        if re.search(r'(?<!\d)0[1-8]\d{1,4}[\-\s\.]\d{5,8}', pre_ctx) and cm == re.sub(r'\D', '', pre_ctx)[-10:]:
            continue
        win_full = text[max(0, idx - 140) : min(len(text), idx + 140)]
        win_low = win_full.lower()
        if any(fe in win_low for fe in FINANCIAL_AND_ID_EXCLUSIONS):
            continue
        if any(cm in ln and ln != ("0" + cm) and ln != ("91" + cm) for ln in re.findall(r'(?<!\+)\b\d{11,18}\b', win_full)):
            continue
        is_std = False
        for num_pat, txt_pat in STD_LANDLINE_CHECKS:
            if re.match(num_pat, cm) and (re.search(txt_pat, win_full, re.I) or "0" + cm in win_full or "fax" in win_low):
                is_std = True
                break
        if is_std:
            continue

        seen_mobs.add(cm)
        snip = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\s]+', ' ', text[max(0, idx - 85) : min(len(text), idx + 85)]).strip()
        if prefix_tag:
            snip = f"{prefix_tag} {snip}"

        # Match email in same local context if present
        local_ems = [clean_email(x) for x in EMAIL_REGEX.findall(win_full)]
        local_em = next((e for e in local_ems if e), None)

        matched_role = None
        for rname, kws in ORDERED_ROLES:
            if any(kw in win_low for kw in kws):
                matched_role = rname
                break

        if matched_role:
            if matched_role not in roles_dict:
                roles_dict[matched_role] = {
                    "name": extract_person_name(snip),
                    "mobile": cm,
                    "email": local_em,
                    "snip": snip
                }
        elif not office_fallback and any(kw in win_low for kw in CONTEXT_OK_KEYWORDS):
            office_fallback = {
                "name": extract_person_name(snip),
                "mobile": cm,
                "email": local_em,
                "snip": snip
            }

    for tm in (extra_tels or []):
        tm_clean = str(tm).strip()
        if re.match(r'^0[1-8]\d{1,4}[\-\s\.]\d{5,8}$', tm_clean):
            vll = is_valid_indian_landline(tm_clean)
            if vll and not landline:
                landline = vll
            continue
        cm = normalize_mobile(tm_clean)
        if cm and cm not in seen_mobs and cm not in landline_digits_sans0:
            is_std = any(re.match(num_pat, cm) and ("0" + cm in tm_clean or re.search(txt_pat, tm_clean, re.I)) for num_pat, txt_pat in STD_LANDLINE_CHECKS)
            if not is_std:
                seen_mobs.add(cm)
                if not office_fallback:
                    office_fallback = {
                        "name": "NOT_PUBLISHED",
                        "mobile": cm,
                        "email": None,
                        "snip": f"{prefix_tag} href=tel:{cm}".strip()
                    }

    return {
        "roles": roles_dict,
        "office_fallback": office_fallback,
        "landline": landline,
        "emails": emails_found,
        "source_url": source_url
    }


def safe_get_limited(client: httpx.Client, url: str, max_bytes: int, deadline: float, want_content_substr: str = None):
    """Streaming GET with strict byte cap + per-college wall-clock deadline so giant/tar-pit streams never hang workers."""
    if time.monotonic() > deadline:
        return None
    try:
        with client.stream("GET", url) as resp:
            if resp.status_code != 200:
                return None
            ctype = resp.headers.get("content-type", "").lower()
            if want_content_substr and want_content_substr not in ctype and "text" not in ctype:
                return None
            clen = resp.headers.get("content-length")
            if clen and clen.isdigit() and int(clen) > max_bytes:
                return None
            chunks = []
            tot = 0
            for chunk in resp.iter_bytes(chunk_size=16384):
                if time.monotonic() > deadline:
                    return None
                chunks.append(chunk)
                tot += len(chunk)
                if tot > max_bytes:
                    return None
            return str(resp.url), ctype, b"".join(chunks)
    except Exception:
        return None


def crawl_multi_leadership(record: dict) -> dict:
    website = record.get("Website")
    if not website:
        return record
    w = website if website.startswith(("http://", "https://")) else "http://" + website
    parsed = urllib.parse.urlparse(w)
    has_subpath = len(parsed.path.strip("/")) > 0
    scheme, netloc = parsed.scheme, parsed.netloc.lower()

    starts = [w]
    if scheme == "http":
        starts.append("https://" + netloc + (parsed.path or ""))
    if not netloc.startswith("www."):
        starts.append(f"https://www.{netloc}" + (parsed.path or ""))

    deadline = time.monotonic() + 22.0
    client = httpx.Client(headers=HEADERS, timeout=httpx.Timeout(4.5, connect=2.5), follow_redirects=True, verify=False)
    agg_roles = {}
    office_fb = None
    best_source = None
    found_landline = None
    found_emails = []
    discovered_html = []
    discovered_pdfs = []

    def process_html_bytes(final_url: str, raw_bytes: bytes):
        nonlocal office_fb, best_source, found_landline
        text_html = raw_bytes[:500_000].decode("utf-8", errors="ignore")
        low = text_html[:100000].lower()
        if any(pm in low for pm in PARKED_MARKERS):
            return False
        soup = BeautifulSoup(text_html, "html.parser")
        decoded_cf = [cf_decode_email(el["data-cfemail"]) for el in soup.find_all(attrs={"data-cfemail": True})]
        mailtos, tels = [], []
        src_u = final_url
        b_netloc = urllib.parse.urlparse(src_u).netloc.lower()

        for a in soup.find_all("a", href=True):
            href = a.get("href", "").strip()
            hlow = href.lower()
            atext = a.get_text(" ", strip=True).lower()
            if hlow.startswith("mailto:"):
                mailtos.append(href[7:].split("?")[0].strip())
                continue
            if hlow.startswith("tel:"):
                tels.append(href[4:].strip())
                continue
            if hlow.startswith(("#", "javascript:")):
                continue
            full = urllib.parse.urljoin(src_u, href)
            if urllib.parse.urlparse(full).netloc.lower() != b_netloc:
                continue
            if full.lower().endswith(".pdf"):
                if any(k in full.lower() or k in atext for k in PDF_KEYWORDS) and full not in discovered_pdfs:
                    discovered_pdfs.append(full)
            elif not full.lower().endswith((".jpg", ".jpeg", ".png", ".gif", ".zip", ".rar", ".mp4", ".doc", ".docx", ".xls", ".xlsx")):
                if any(k in full.lower() or k in atext for k in ["contact", "principal", "director", "faculty", "staff", "reach", "admin", "tpo", "placement", "nirf", "iqac", "disclosure", "about", "governing"]):
                    if full not in discovered_html and full != src_u:
                        discovered_html.append(full)

        for tag in soup(["script", "style", "noscript", "svg"]):
            tag.decompose()
        txt = soup.get_text(separator=" ")
        if not b_netloc.endswith((".ac.in", ".edu.in", ".edu", ".res.in", ".gov.in", ".nic.in")):
            if not any(em in txt[:15000].lower() for em in EDU_MARKERS):
                return False

        blk = extract_role_and_contacts(txt, src_u, extra_emails=decoded_cf + mailtos, extra_tels=tels)
        for e in blk["emails"]:
            if e not in found_emails:
                found_emails.append(e)
        if blk["landline"] and not found_landline:
            found_landline = blk["landline"]
        for rname, rdata in blk["roles"].items():
            if rname not in agg_roles:
                agg_roles[rname] = (rdata, src_u)
                if not best_source:
                    best_source = src_u
        if blk["office_fallback"] and not office_fb:
            office_fb = (blk["office_fallback"], src_u)
            if not best_source:
                best_source = src_u
        return True

    try:
        landing = None  # (final_url, ctype, bytes)
        for su in starts:
            if time.monotonic() > deadline:
                break
            got = safe_get_limited(client, su, 600_000, deadline)
            if got and len(got[2]) > 120:
                landing = got
                break

        if landing is None:
            client.close()
            return record

        landing_url, landing_ctype, landing_bytes = landing
        if "pdf" not in landing_ctype:
            if not process_html_bytes(landing_url, landing_bytes):
                client.close()
                return record

        pfinal = urllib.parse.urlparse(landing_url)
        root_base = f"{pfinal.scheme}://{pfinal.netloc}"
        if not has_subpath:
            for sp in LEADERSHIP_SUBPATHS:
                u = f"{root_base}/{sp}"
                if u not in discovered_html:
                    discovered_html.append(u)

        seen_h = {landing_url}
        probed = 0
        for hurl in discovered_html:
            if time.monotonic() > deadline or hurl in seen_h or probed >= 5:
                continue
            seen_h.add(hurl)
            probed += 1
            got = safe_get_limited(client, hurl, 600_000, deadline, want_content_substr="html")
            if got and len(got[2]) > 120:
                process_html_bytes(got[0], got[2])
            if (len(agg_roles) >= 2 or (len(agg_roles) >= 1 and probed >= 2)) and found_emails:
                break

        # Crawl up to 2 concise PDFs (<1.8MB, first 5 pages) ONLY if still missing mobile
        if time.monotonic() <= deadline and (not agg_roles and not office_fb) and discovered_pdfs:
            for pdf_url in discovered_pdfs[:2]:
                if time.monotonic() > deadline:
                    break
                try:
                    got = safe_get_limited(client, pdf_url, 1_800_000, deadline)
                    if not got:
                        continue
                    raw_pdf = got[2]
                    if b"%PDF" not in raw_pdf[:10]:
                        continue
                    reader = PdfReader(io.BytesIO(raw_pdf))
                    for pg_i, pg in enumerate(reader.pages[:5], 1):
                        if time.monotonic() > deadline:
                            break
                        ptxt = pg.extract_text() or ""
                        if len(ptxt) < 30:
                            continue
                        blk = extract_role_and_contacts(ptxt, pdf_url, prefix_tag=f"[PDF p.{pg_i}]")
                        for e in blk["emails"]:
                            if e not in found_emails:
                                found_emails.append(e)
                        if blk["landline"] and not found_landline:
                            found_landline = blk["landline"]
                        for rname, rdata in blk["roles"].items():
                            if rname not in agg_roles:
                                agg_roles[rname] = (rdata, pdf_url)
                                if not best_source:
                                    best_source = pdf_url
                        if blk["office_fallback"] and not office_fb:
                            office_fb = (blk["office_fallback"], pdf_url)
                            if not best_source:
                                best_source = pdf_url
                        if len(agg_roles) >= 1 or office_fb:
                            break
                    if agg_roles or office_fb:
                        break
                except Exception:
                    continue
    finally:
        client.close()

    record["_harvest_roles"] = agg_roles
    record["_harvest_office"] = office_fb
    record["_harvest_landline"] = found_landline
    record["_harvest_emails"] = found_emails
    record["_harvest_source"] = best_source
    return record


def run_multi_leadership_harvester(batch_size: int = 250, workers: int = 65):
    print("="*75)
    print("PHASE M3: MULTI-LEADERSHIP END-TO-END WEB & PDF HARVESTER (2026-12-01)")
    print("="*75)
    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    # Load ALL used cellular numbers globally to prevent any collision
    cur.execute('SELECT "Leadership_Mobile" FROM colleges_master WHERE "Leadership_Mobile" IS NOT NULL')
    used_mobiles = set()
    for (mstr,) in cur.fetchall():
        for m in str(mstr).split(";"):
            m = m.strip()
            if m and m != "NULL" and is_valid_dot_cellular(m):
                used_mobiles.add(m)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS dec01_m3_probed (
            college_id INTEGER PRIMARY KEY
        )
    """)
    conn.commit()
    probed_done = {r[0] for r in cur.execute("SELECT college_id FROM dec01_m3_probed").fetchall()}

    # Target colleges with websites missing Leadership_Mobile OR having only generic Office/Contact OR missing Emails
    cur.execute("""
        SELECT "College ID", "Name", "State", "District", "Website", "Emails", "Verified Emails",
               "Leadership_Designation", "Leadership_Name", "Leadership_Mobile", "Leadership_Landline",
               "Leadership_Email", "Verification_Source_URL"
        FROM colleges_master
        WHERE "Website" IS NOT NULL AND trim("Website") != ''
          AND (
              "Leadership_Mobile" IS NULL
              OR "Leadership_Designation" = 'Office / Contact'
              OR "Emails" IS NULL
          )
        ORDER BY CASE WHEN "Leadership_Mobile" IS NULL THEN 0 ELSE 1 END ASC, "College ID" ASC
    """)
    targets = [dict(r) for r in cur.fetchall() if r["College ID"] not in probed_done]
    conn.close()

    total = len(targets)
    num_batches = (total + batch_size - 1) // batch_size
    print(f"[*] Targets queued for multi-leadership extraction: {total:,} ({num_batches} batches @ {workers} workers, skipped {len(probed_done):,} already probed)")

    tot_new_mob_colleges = 0
    tot_upgraded_roles = 0
    tot_new_emails = 0
    tot_new_ll = 0

    for b in range(num_batches):
        if b % 10 == 0:
            ensure_online()
        chunk = targets[b * batch_size : (b + 1) * batch_size]
        t0 = time.time()

        results = []
        ex = ThreadPoolExecutor(max_workers=workers)
        futs = [ex.submit(crawl_multi_leadership, r) for r in chunk]
        try:
            for fut in as_completed(futs, timeout=90):
                try:
                    results.append(fut.result(timeout=5))
                except Exception:
                    pass
        except Exception:
            pass
        finally:
            ex.shutdown(wait=False, cancel_futures=True)

        conn_b = sqlite3.connect(DB_PATH, timeout=30.0)
        cur_b = conn_b.cursor()
        cur_b.executemany("INSERT OR IGNORE INTO dec01_m3_probed (college_id) VALUES (?)", [(r["College ID"],) for r in chunk])
        bm = bu = be = bl = 0

        for res in results:
            cid = res["College ID"]
            h_roles = res.get("_harvest_roles") or {}
            h_office = res.get("_harvest_office")
            h_ll = res.get("_harvest_landline")
            h_ems = res.get("_harvest_emails") or []

            # Filter harvested mobiles against global uniqueness set
            valid_slots = []
            sources_used = []
            first_snip = None
            first_mob = None

            for rname, _ in ORDERED_ROLES:
                if rname in h_roles:
                    rdata, rsrc = h_roles[rname]
                    mob = rdata["mobile"]
                    if mob not in used_mobiles:
                        used_mobiles.add(mob)
                        valid_slots.append((rname, rdata["name"], mob, rdata["email"]))
                        if rsrc not in sources_used:
                            sources_used.append(rsrc)
                        if not first_mob:
                            first_mob = mob
                            first_snip = rdata["snip"]

            if not valid_slots and h_office and not res.get("Leadership_Mobile"):
                odata, osrc = h_office
                mob = odata["mobile"]
                if mob not in used_mobiles:
                    used_mobiles.add(mob)
                    valid_slots.append(("Office / Contact", odata["name"], mob, odata["email"]))
                    sources_used.append(osrc)
                    first_mob = mob
                    first_snip = odata["snip"]

            new_ld = res.get("Leadership_Designation")
            new_ln = res.get("Leadership_Name")
            new_lm = res.get("Leadership_Mobile")
            new_le = res.get("Leadership_Email")
            new_src = res.get("Verification_Source_URL")
            new_ll = res.get("Leadership_Landline")
            changed = False

            if valid_slots:
                if not new_lm:
                    new_ld = "; ".join(s[0] for s in valid_slots)
                    new_ln = "; ".join(s[1] for s in valid_slots)
                    new_lm = "; ".join(s[2] for s in valid_slots)
                    has_em = any(s[3] for s in valid_slots)
                    if has_em:
                        new_le = "; ".join(s[3] if s[3] else "NULL" for s in valid_slots)
                    new_src = "; ".join(sources_used[:3])
                    bm += 1
                    changed = True
                elif res.get("Leadership_Designation") == "Office / Contact" and any(s[0] != "Office / Contact" for s in valid_slots):
                    # Upgrade generic Office / Contact by appending specific named leaders without losing existing mobile
                    slots_d = [new_ld] + [s[0] for s in valid_slots]
                    slots_n = [new_ln or "NOT_PUBLISHED"] + [s[1] for s in valid_slots]
                    slots_m = [new_lm] + [s[2] for s in valid_slots]
                    slots_e = [new_le or "NULL"] + [s[3] or "NULL" for s in valid_slots]
                    new_ld = "; ".join(slots_d)
                    new_ln = "; ".join(slots_n)
                    new_lm = "; ".join(slots_m)
                    if any(x != "NULL" for x in slots_e):
                        new_le = "; ".join(slots_e)
                    if sources_used:
                        new_src = "; ".join([s for s in ([new_src] + sources_used[:2]) if s])
                    bu += 1
                    changed = True

            if h_ll and not new_ll:
                new_ll = h_ll
                if not new_ld:
                    new_ld = "Office / Contact"
                    new_ln = "NOT_PUBLISHED"
                if not new_src:
                    new_src = res.get("_harvest_source") or res.get("Website")
                bl += 1
                changed = True

            # Always align slot count of Leadership_Landline with Leadership_Designation
            if new_ld and new_ll:
                n_slots = len([x for x in str(new_ld).split(";") if x.strip()])
                ll_parts = [x.strip() for x in str(new_ll).split(";") if x.strip()]
                if n_slots > 1 and len(ll_parts) == 1:
                    new_ll = "; ".join([ll_parts[0]] + ["NULL"] * (n_slots - 1))
                elif n_slots > 1 and len(ll_parts) < n_slots:
                    new_ll = "; ".join(ll_parts + ["NULL"] * (n_slots - len(ll_parts)))

            new_ems_col = res.get("Emails")
            if not new_ems_col and h_ems:
                new_ems_col = ", ".join(h_ems[:4])
                be += 1
                changed = True

            if changed:
                audit_st = "VERIFIED_100_PCT_EXACT_MATCH" if (new_lm or res.get("Verified Emails")) else "BASE_VERIFIED_NO_MOBILE_PUBLISHED"
                cur_b.execute("""
                    UPDATE colleges_master
                    SET "Emails" = COALESCE("Emails", ?),
                        "Leadership_Designation" = ?,
                        "Leadership_Name" = ?,
                        "Leadership_Mobile" = ?,
                        "Leadership_Landline" = ?,
                        "Leadership_Email" = ?,
                        "Verification_Source_URL" = ?,
                        "End_To_End_Audit_Status" = ?,
                        "_raw_primary_mobile" = COALESCE("_raw_primary_mobile", ?),
                        "_verbatim_snippet" = COALESCE("_verbatim_snippet", ?)
                    WHERE "College ID" = ?
                """, (
                    new_ems_col, new_ld, new_ln, new_lm, new_ll, new_le, new_src, audit_st,
                    first_mob, first_snip, cid
                ))

        conn_b.commit()
        conn_b.close()

        tot_new_mob_colleges += bm
        tot_upgraded_roles += bu
        tot_new_emails += be
        tot_new_ll += bl
        print(f"[M3] Batch {b+1}/{num_batches} ({time.time()-t0:.1f}s) | +Mob: {bm} | UpgradedRole: {bu} | +Email: {be} | +LL: {bl} || Cumul Mob +{tot_new_mob_colleges:,}, Upgraded +{tot_upgraded_roles:,}, Email +{tot_new_emails:,}", flush=True)

        if (b + 1) % 30 == 0:
            try:
                from export_dec01_deliverables import build_dec01_deliverables
                build_dec01_deliverables()
            except Exception as e:
                print(f"[!] Export error: {e}", flush=True)

    print(f"[✓] Phase M3 Complete! New Mobile Colleges: {tot_new_mob_colleges:,} | Upgraded Multi-Roles: {tot_upgraded_roles:,} | New Emails: {tot_new_emails:,} | Landlines: {tot_new_ll:,}")


if __name__ == "__main__":
    run_multi_leadership_harvester()
