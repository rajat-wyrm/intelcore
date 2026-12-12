"""
IntelCore Phase 2: Deep Multi-Page + Official PDF Contact & Email Enricher
Targets ALL institutions with a live Website needing:
  - primary_mobile (^[6-9]\\d{9}$, verbatim, NO +91, 100% DoT valid, 0 STD bleed, 0 collisions)
  - secondary_mobile
  - landline_number
  - contact_person_name & contact_designation
  - emails (plain + mailto: + Cloudflare data-cfemail + PDFs)
  - verification_source_url & verbatim_context_snippet

Enhancements over Pass 1:
  1. Preserves subpaths (e.g. gfgc.kar.nic.in/katgeri/) while also probing standard paths on root domains.
  2. Automatic HTTPS <-> HTTP and www. fallback on connection failure.
  3. Live Entity-Binding Guard: rejects parked/commercial pages before extracting any contact.
  4. Extracts clickable `tel:` & `mailto:` attributes + Cloudflare protected emails.
  5. Downloads and extracts text from up to 3 Mandatory Disclosure / NIRF / NAAC / AICTE / Contact PDFs via pypdf!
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

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data/unified_master.db")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/pdf,*/*;q=0.8",
    "Accept-Language": "en-IN,en-GB,en;q=0.9,hi;q=0.8"
}

MOBILE_RAW_REGEX = re.compile(
    r'(?<!\d)(?:(?:\+91|91|0)[\s\-\.]?)?'
    r'([6-9]\d{9}|[6-9]\d{4}[\s\-]\d{5}|[6-9]\d{3}[\s\-]\d{3}[\s\-]\d{3}|[6-9]\d{3}[\s\-]\d{4}[\s\-]\d{3}|[6-9]\d{4}[\s\-]\d{2}[\s\-]\d{4})'
    r'(?!\d|[\-\/]\d)'
)
LANDLINE_REGEX = re.compile(r'(?<!\d)(0\d{2,4}[\s\-]?[1-9]\d{5,7})(?!\d)')
EMAIL_REGEX = re.compile(r'[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+')

DUMMY_NUMBERS = {
    "9999999999", "8888888888", "7777777777", "6666666666", "9876543210",
    "9123456789", "9000000000", "8000000000", "7000000000", "6000000000",
    "9898989898", "9876501234", "1234567890", "0123456789", "9988776655"
}

FINANCIAL_AND_ID_EXCLUSIONS = [
    'account', 'a/c', 'bank', 'ifsc', 'micr', 'transaction', 'utr', 'challan',
    'neft', 'rtgs', 'imps', 'upi', 'pincode', 'pin code', 'pin:', 'pin-', 'roll no',
    'enrollment', 'enrolment', 'gst', 'gstin', 'pan no', 'tan no', 'fax', 'saving',
    'current account', 'balance', 'deposit', 'latitude', 'longitude', 'aishe code',
    'udise', 'affiliation no', 'reg no', 'registration no', 'tender no', 'invoice',
    'designed by', 'developed by', 'powered by', 'maintained by', 'created by',
    'designed &#038; developed', 'designed &amp; developed', 'designed & developed',
    'software developer', 'web solution', 'web solutions', 'web studio', 'web design',
    'it solution', 'site by', 'website by', 'webdunia', 'orisonweb', 'newshine',
    'charviassociates', 'lucent info', 'lemonade software', 'datalogy', 'bitss.tech',
    'websoft technologies', 'f.s.enterprise', 'siddheshwar software',
    'vc_custom_', 'image_id', 'suckhoedoisong', 'fusion_gallery'
]

STD_LANDLINE_CHECKS = [
    (r'^11[246]\d{7}$', r'(?:011|\+91[\s\-]?0?11)'),
    (r'^22[246]\d{7}$', r'(?:022|\+91[\s\-]?0?22)'),
    (r'^33[246]\d{7}$', r'(?:033|\+91[\s\-]?0?33)'),
    (r'^44[246]\d{7}$', r'(?:044|\+91[\s\-]?0?44)'),
    (r'^40[246]\d{7}$', r'(?:040|\+91[\s\-]?0?40)'),
    (r'^20[246]\d{7}$', r'(?:020|\+91[\s\-]?0?20)'),
    (r'^80[2346]\d{7}$', r'(?:080|\+91[\s\-]?0?80)'),
    (r'^79[2346]\d{7}$', r'(?:079|\+91[\s\-]?0?79)'),
    (r'^657[234]\d{6}$', r'(?:0657|\+91[\s\-]?0?657)'),
    (r'^612[234]\d{6}$', r'(?:0612|\+91[\s\-]?0?612)'),
    (r'^755[234]\d{6}$', r'(?:0755|\+91[\s\-]?0?755)'),
    (r'^731[234]\d{6}$', r'(?:0731|\+91[\s\-]?0?731)'),
    (r'^821[234]\d{6}$', r'(?:0821|\+91[\s\-]?0?821)'),
    (r'^891[234]\d{6}$', r'(?:0891|\+91[\s\-]?0?891)'),
    (r'^863[234]\d{6}$', r'(?:0863|\+91[\s\-]?0?863)'),
    (r'^866[234]\d{6}$', r'(?:0866|\+91[\s\-]?0?866)'),
    (r'^877[234]\d{6}$', r'(?:0877|\+91[\s\-]?0?877)'),
    (r'^883[234]\d{6}$', r'(?:0883|\+91[\s\-]?0?883)'),
    (r'^712[234]\d{6}$', r'(?:0712|\+91[\s\-]?0?712)'),
    (r'^721[23]\d{6}$', r'(?:0721|\+91[\s\-]?0?721)'),
    (r'^724[23]\d{6}$', r'(?:0724|\+91[\s\-]?0?724)'),
    (r'^674[234]\d{6}$', r'(?:0674|\+91[\s\-]?0?674)'),
    (r'^651[234]\d{6}$', r'(?:0651|\+91[\s\-]?0?651)'),
]

ROLE_KEYWORDS = {
    "Principal": ["principal", "head of institute", "principal office", "principal's office", "prof. i/c", "incharge"],
    "Director": ["director", "director general", "dean", "director office"],
    "TPO": ["tpo", "training & placement", "training and placement", "placement officer", "placement cell", "placement coordinator"],
    "Registrar": ["registrar", "administrative officer", "admin officer", "superintendent"],
    "Nodal Officer": ["nodal officer", "aishe", "admission officer", "admission incharge", "coordinator"]
}

CONTEXT_OK_KEYWORDS = [
    "contact", "helpline", "inquiry", "enquiry", "office", "mobile", "mob", "phone",
    "ph:", "ph.", "cell", "call", "whatsapp", "admission", "reach", "tel:", "fax/ph"
]

BANNED_EMAIL_DOMAINS = [
    "airtel.com", "google.com", "wixpress.com", "sentry.io", "example.com", "yourdomain",
    "yourschoolemail", "godaddy.com", "hostinger", "shiksha.com", "collegedunia",
    "careers360", "justdial", "sulekha", "indiamart", "collegekampus", "noreply",
    "no-reply", "donotreply", "cloudflare", "w3.org", "schema.org", "wordpress.com",
    "webportal@karnataka.gov.in", "batery.in"
]

PARKED_MARKERS = [
    "domain is for sale", "buy this domain", "this domain has expired", "hugedomains",
    "sedoparking", "dan.com", "afternic", "parked free", "domain parking", "airtel broadband",
    "account suspended", "cgi-sys/suspendedpage", "baterybet", "aviator game", "online betting",
    "teen patti", "slot game", "online casino"
]

EDU_MARKERS = [
    "college", "institute", "institution", "university", "iti", "industrial training",
    "polytechnic", "principal", "director", "admission", "department", "faculty",
    "ncvt", "aishe", "aicte", "naac", "ugc", "education", "student", "campus",
    "course", "mahavidyalaya", "vidyalaya", "shikshan", "sansthan", "nursing",
    "medical", "pharmacy", "engineering", "research", "hospital", "school", "degree"
]

SUBPATH_PROBES = [
    "contact", "contact-us", "contactus", "contact.html", "contact.php",
    "mandatory-disclosure", "disclosure", "principal", "administration",
    "nirf", "iqac", "tpo", "placement", "about-us", "faculty"
]

PDF_KEYWORDS = [
    "mandatory", "disclosure", "nirf", "naac", "ssr", "iiqa", "aicte", "eoa",
    "prospectus", "brochure", "contact", "faculty", "principal", "directory"
]


def ensure_online():
    while True:
        try:
            r = httpx.get("https://www.google.com", timeout=3.0)
            if r.status_code < 500:
                return
        except Exception:
            pass
        print("[!] Network outage detected! Circuit breaker pausing 15s...", flush=True)
        time.sleep(15)


def cf_decode_email(cf_hex: str) -> str | None:
    try:
        k = int(cf_hex[:2], 16)
        return ''.join(chr(int(cf_hex[i:i+2], 16) ^ k) for i in range(2, len(cf_hex), 2)).lower()
    except Exception:
        return None


def is_valid_dot_cellular(cleaned: str) -> bool:
    """Enforces India DoT National Numbering Plan mobile MSC allocations."""
    if not cleaned or len(cleaned) != 10 or not cleaned.isdigit():
        return False
    p2 = int(cleaned[:2])
    p3 = int(cleaned[:3])
    # 6xxx: ONLY 600, 602, 603, 620-639, 690 are genuine India GSM/LTE mobile series
    # Rejects 61xx (Bihar STD), 64xx (Bhagalpur/Bihar STD), 65xx (Jharkhand STD), 66xx-68xx (Odisha STD), 691-699
    if 60 <= p2 <= 69:
        return p3 in (600, 602, 603, 690) or (620 <= p3 <= 639)
    # 71xx: Vidarbha / Nagpur STD landlines (zero mobile series in 71x)
    if p2 == 71:
        return False
    return p2 >= 70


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
    if len(cleaned) != 10 or cleaned[0] not in '6789' or not cleaned.isdigit():
        return None
    if not is_valid_dot_cellular(cleaned):
        return None
    if cleaned in DUMMY_NUMBERS or re.search(r'0000$', cleaned) or re.search(r'(\d)\1{4,}', cleaned):
        return None
    if cleaned[:2] * 5 == cleaned:
        return None
    return cleaned


def clean_email(em: str) -> str | None:
    if not em:
        return None
    em = em.strip().lower().lstrip(".")
    if em.startswith("e-mail-"):
        em = em[7:]
    if "@" not in em or len(em) > 90:
        return None
    local, dom = em.split("@", 1)
    if not local or not dom or "." not in dom:
        return None
    if any(em.endswith(ext) for ext in [".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".css", ".js", ".pdf"]):
        return None
    if any(b in em for b in BANNED_EMAIL_DOMAINS):
        return None
    if dom in {"gmail.co", "yahoo.co", "hotmail.co", "rediffmail.co"}:
        return None
    return em


def extract_from_text_block(text: str, source_url: str, extra_emails: list[str] = None, extra_tels: list[str] = None, prefix_tag: str = "") -> dict:
    res = {
        "primary_mobile": None,
        "secondary_mobile": None,
        "landline": None,
        "contact_name": None,
        "contact_designation": None,
        "snippet": None,
        "emails": [],
        "source_url": source_url
    }

    # Emails
    raw_ems = EMAIL_REGEX.findall(text) + (extra_emails or [])
    for re_m in raw_ems:
        ce = clean_email(re_m)
        if ce and ce not in res["emails"]:
            res["emails"].append(ce)

    # Landlines
    ll_matches = LANDLINE_REGEX.findall(text)
    if ll_matches:
        res["landline"] = re.sub(r'\s+', '-', ll_matches[0].strip())

    # Mobiles from text + tel:
    candidates = []
    for rm in MOBILE_RAW_REGEX.findall(text):
        cm = normalize_mobile(rm)
        if not cm or cm in [c[0] for c in candidates]:
            continue
        idx = text.find(rm)
        if idx == -1:
            continue
        win_full = text[max(0, idx - 140) : min(len(text), idx + 140)]
        win_low = win_full.lower()
        if any(fe in win_low for fe in FINANCIAL_AND_ID_EXCLUSIONS):
            continue
        # Reject if number sits inside an 11-18 digit string (e.g. bank account or broken 11-digit typo)
        if any(cm in ln and ln != ("0" + cm) and ln != ("91" + cm) for ln in re.findall(r'(?<!\+)\b\d{11,18}\b', win_full)):
            continue
        # Reject STD landline falsely parsed as 10-digit mobile
        is_std = False
        for num_pat, txt_pat in STD_LANDLINE_CHECKS:
            if re.match(num_pat, cm) and (re.search(txt_pat, win_full, re.I) or "0" + cm in win_full or "fax" in win_low):
                is_std = True
                break
        if is_std:
            continue
        snip = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\s]+', ' ', text[max(0, idx - 85) : min(len(text), idx + 85)]).strip()
        if prefix_tag:
            snip = f"{prefix_tag} {snip}"
        candidates.append((cm, win_low, snip))

    for tm in (extra_tels or []):
        cm = normalize_mobile(tm)
        if cm and cm not in [c[0] for c in candidates]:
            is_std = False
            for num_pat, txt_pat in STD_LANDLINE_CHECKS:
                if re.match(num_pat, cm) and ("0" + cm in tm or re.search(txt_pat, tm, re.I)):
                    is_std = True
                    break
            if not is_std:
                candidates.append((cm, "tel: phone contact", f"{prefix_tag} href=tel:{cm}".strip()))

    # Prioritize leadership roles first, then explicit contact contexts
    for mob, win_low, snip in candidates:
        matched_role = None
        for role, kws in ROLE_KEYWORDS.items():
            if any(kw in win_low for kw in kws):
                matched_role = role
                break
        if matched_role:
            res["primary_mobile"] = mob
            res["contact_designation"] = matched_role
            res["snippet"] = snip
            nm = re.search(r'\b((?:Dr|Prof|Mr|Mrs|Ms|Shri|Smt)\.?\s+[A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z\.]+){1,3})\b', snip)
            if nm:
                res["contact_name"] = nm.group(1).strip()
            break

    if not res["primary_mobile"]:
        for mob, win_low, snip in candidates:
            if any(kw in win_low for kw in CONTEXT_OK_KEYWORDS):
                res["primary_mobile"] = mob
                res["contact_designation"] = "Office / Contact"
                res["snippet"] = snip
                nm = re.search(r'\b((?:Dr|Prof|Mr|Mrs|Ms|Shri|Smt)\.?\s+[A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z\.]+){1,3})\b', snip)
                if nm:
                    res["contact_name"] = nm.group(1).strip()
                break

    if res["primary_mobile"] and len(candidates) > 1:
        sec = [c[0] for c in candidates if c[0] != res["primary_mobile"]]
        if sec:
            res["secondary_mobile"] = sec[0]

    return res


def extract_from_html(html_text: str, source_url: str) -> tuple[bool, dict, list[str], list[str]]:
    low = html_text[:100000].lower()
    if any(pm in low for pm in PARKED_MARKERS):
        return False, {}, [], []

    soup = BeautifulSoup(html_text, "html.parser")
    decoded_cf = [cf_decode_email(el["data-cfemail"]) for el in soup.find_all(attrs={"data-cfemail": True})]
    mailtos = []
    tels = []
    html_links = []
    pdf_links = []

    parsed_src = urllib.parse.urlparse(source_url)
    base_netloc = parsed_src.netloc.lower()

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

        full = urllib.parse.urljoin(source_url, href)
        pfull = urllib.parse.urlparse(full)
        if pfull.netloc.lower() != base_netloc:
            continue
        if full.lower().endswith(".pdf"):
            if any(k in full.lower() or k in atext for k in PDF_KEYWORDS):
                if full not in pdf_links:
                    pdf_links.append(full)
        elif not full.lower().endswith((".jpg", ".jpeg", ".png", ".gif", ".zip", ".rar", ".mp4", ".doc", ".docx", ".xls", ".xlsx")):
            if any(k in full.lower() or k in atext for k in ["contact", "principal", "faculty", "staff", "reach", "admin", "tpo", "placement", "nirf", "iqac", "disclosure", "about"]):
                if full not in html_links and full != source_url:
                    html_links.append(full)

    for tag in soup(["script", "style", "noscript", "svg"]):
        tag.decompose()
    text = soup.get_text(separator=" ")

    # Entity check: ensure page has institutional markers if non-academic TLD
    if not base_netloc.endswith((".ac.in", ".edu.in", ".edu", ".res.in", ".gov.in", ".nic.in")):
        if not any(em in text[:15000].lower() for em in EDU_MARKERS):
            return False, {}, [], []

    intel = extract_from_text_block(text, source_url, extra_emails=decoded_cf + mailtos, extra_tels=tels)
    return True, intel, html_links, pdf_links


def fetch_page(client: httpx.Client, url: str) -> httpx.Response | None:
    try:
        r = client.get(url)
        if r.status_code == 200 and len(r.content) > 120:
            return r
    except Exception:
        pass
    return None


def enrich_college(record: dict) -> dict:
    need_mob = not record.get("primary_mobile")
    need_ll = not record.get("landline_number")
    need_email = not record.get("existing_email")
    if not (need_mob or need_ll or need_email):
        return record

    website = record.get("website")
    if not website:
        return record
    if not website.startswith(("http://", "https://")):
        website = "http://" + website

    parsed = urllib.parse.urlparse(website)
    has_subpath = len(parsed.path.strip("/")) > 0
    scheme = parsed.scheme
    netloc = parsed.netloc.lower()

    candidate_start_urls = [website]
    if scheme == "http":
        candidate_start_urls.append("https://" + netloc + (parsed.path or ""))
    if not netloc.startswith("www."):
        candidate_start_urls.append(f"https://www.{netloc}" + (parsed.path or ""))

    client = httpx.Client(headers=HEADERS, timeout=httpx.Timeout(4.5, connect=2.5), follow_redirects=True, verify=False)
    discovered_html = []
    discovered_pdfs = []
    harvested_emails = []

    try:
        landing_resp = None
        for cu in candidate_start_urls:
            landing_resp = fetch_page(client, cu)
            if landing_resp is not None:
                break

        if landing_resp is None:
            client.close()
            return record

        if "pdf" not in landing_resp.headers.get("content-type", "").lower():
            ok, intel, hlinks, plinks = extract_from_html(landing_resp.text, str(landing_resp.url))
            if not ok:
                client.close()
                return record
            discovered_html.extend(hlinks)
            discovered_pdfs.extend(plinks)

            for em in intel.get("emails", []):
                if em not in harvested_emails:
                    harvested_emails.append(em)
            if intel.get("primary_mobile") and need_mob:
                record["new_primary_mobile"] = intel["primary_mobile"]
                record["new_secondary_mobile"] = intel["secondary_mobile"]
                record["new_contact_name"] = intel["contact_name"]
                record["new_contact_designation"] = intel["contact_designation"]
                record["new_snippet"] = intel["snippet"]
                record["new_source_url"] = intel["source_url"]
                need_mob = False
            if intel.get("landline") and need_ll:
                record["new_landline"] = intel["landline"]
                need_ll = False

        # Add high-yield standard paths if root domain & still need data
        final_base = str(landing_resp.url) if landing_resp is not None else website
        pfinal = urllib.parse.urlparse(final_base)
        root_base = f"{pfinal.scheme}://{pfinal.netloc}"
        if not has_subpath and (need_mob or need_email or need_ll):
            for sp in SUBPATH_PROBES:
                cand = f"{root_base}/{sp}"
                if cand not in discovered_html:
                    discovered_html.append(cand)

        # Crawl up to 7 HTML subpages if still missing anything
        if need_mob or need_email or need_ll:
            seen_h = {final_base}
            probed = 0
            for hurl in discovered_html:
                if hurl in seen_h or probed >= 7:
                    continue
                seen_h.add(hurl)
                probed += 1
                resp = fetch_page(client, hurl)
                if resp is None or "html" not in resp.headers.get("content-type", "text/html").lower():
                    continue
                ok, intel, _, plinks = extract_from_html(resp.text, str(resp.url))
                if not ok:
                    continue
                for pl in plinks:
                    if pl not in discovered_pdfs:
                        discovered_pdfs.append(pl)
                for em in intel.get("emails", []):
                    if em not in harvested_emails:
                        harvested_emails.append(em)
                if intel.get("primary_mobile") and need_mob:
                    record["new_primary_mobile"] = intel["primary_mobile"]
                    record["new_secondary_mobile"] = intel["secondary_mobile"]
                    record["new_contact_name"] = intel["contact_name"]
                    record["new_contact_designation"] = intel["contact_designation"]
                    record["new_snippet"] = intel["snippet"]
                    record["new_source_url"] = intel["source_url"]
                    need_mob = False
                if intel.get("landline") and need_ll:
                    record["new_landline"] = intel["landline"]
                    need_ll = False
                if not need_mob and not need_ll and (not need_email or len(harvested_emails) >= 2):
                    break

        # Crawl up to 3 high-signal PDFs if STILL missing primary_mobile or email
        if (need_mob or (need_email and not harvested_emails)) and discovered_pdfs:
            for pdf_url in discovered_pdfs[:3]:
                try:
                    pr = client.get(pdf_url)
                    if pr.status_code != 200 or len(pr.content) > 4_500_000 or b"%PDF" not in pr.content[:10]:
                        continue
                    reader = PdfReader(io.BytesIO(pr.content))
                    for pg_idx, page in enumerate(reader.pages[:10], 1):
                        ptxt = page.extract_text() or ""
                        if len(ptxt) < 30:
                            continue
                        intel = extract_from_text_block(ptxt, pdf_url, prefix_tag=f"[PDF p.{pg_idx}]")
                        for em in intel.get("emails", []):
                            if em not in harvested_emails:
                                harvested_emails.append(em)
                        if intel.get("primary_mobile") and need_mob:
                            record["new_primary_mobile"] = intel["primary_mobile"]
                            record["new_secondary_mobile"] = intel["secondary_mobile"]
                            record["new_contact_name"] = intel["contact_name"]
                            record["new_contact_designation"] = intel["contact_designation"]
                            record["new_snippet"] = intel["snippet"]
                            record["new_source_url"] = pdf_url
                            need_mob = False
                        if intel.get("landline") and need_ll:
                            record["new_landline"] = intel["landline"]
                            need_ll = False
                        if not need_mob and (not need_email or harvested_emails):
                            break
                    if not need_mob and (not need_email or harvested_emails):
                        break
                except Exception:
                    continue
    finally:
        client.close()

    if harvested_emails:
        record["new_emails"] = "; ".join(harvested_emails[:4])
    return record


def run_phase2_enricher(batch_size: int = 250, workers: int = 65, min_college_id: int = 0):
    print("="*70)
    print("PHASE 2: DEEP WEB + PDF MULTI-PROBE ENRICHER (MOBILES + EMAILS + LANDLINES)")
    print("="*70)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    cur.execute("""
        SELECT college_id, name, state, district, website, primary_mobile, landline_number,
               verified_emails, emails, merge_source_tier
        FROM unified_colleges
        WHERE college_id >= ?
          AND website IS NOT NULL AND trim(website) != ''
          AND (
              primary_mobile IS NULL
              OR landline_number IS NULL
              OR ((verified_emails IS NULL OR trim(verified_emails) = '') AND (emails IS NULL OR trim(emails) = ''))
          )
        ORDER BY college_id ASC
    """, (min_college_id,))
    rows = []
    for r in cur.fetchall():
        d = dict(r)
        d["existing_email"] = d["verified_emails"] or d["emails"]
        rows.append(d)

    cur.execute("SELECT primary_mobile FROM unified_colleges WHERE primary_mobile IS NOT NULL")
    used_mobiles = {x[0] for x in cur.fetchall()}
    cur.execute("SELECT secondary_mobile FROM unified_colleges WHERE secondary_mobile IS NOT NULL")
    used_secondaries = {x[0] for x in cur.fetchall()}
    conn.close()

    total = len(rows)
    num_batches = (total + batch_size - 1) // batch_size
    print(f"[*] Target institutions with websites needing Mobiles/Emails/Landlines: {total:,} ({num_batches} batches)")

    tot_mobs = 0
    tot_emails = 0
    tot_lls = 0

    for b in range(num_batches):
        if b % 10 == 0:
            ensure_online()
        chunk = rows[b * batch_size : (b + 1) * batch_size]
        t0 = time.time()

        results = []
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = {ex.submit(enrich_college, r): r for r in chunk}
            for fut in as_completed(futs):
                try:
                    results.append(fut.result())
                except Exception:
                    pass

        conn_b = sqlite3.connect(DB_PATH)
        cur_b = conn_b.cursor()
        b_m = b_e = b_l = 0

        for res in results:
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
                    b_m += 1

            if sm:
                if sm in used_secondaries or sm in used_mobiles:
                    sm = None
                else:
                    used_secondaries.add(sm)

            if ll:
                b_l += 1

            if ems:
                b_e += 1

            if pm or ll or ems or sm:
                cur_b.execute("""
                    UPDATE unified_colleges
                    SET primary_mobile = COALESCE(primary_mobile, ?),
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
                    pm, sm, ll,
                    res.get("new_contact_name"), res.get("new_contact_designation"),
                    pm, res.get("new_source_url"),
                    res.get("new_snippet"), ems, cid
                ))

        conn_b.commit()
        conn_b.close()

        tot_mobs += b_m
        tot_emails += b_e
        tot_lls += b_l
        print(f"[+] Batch {b+1}/{num_batches} ({time.time()-t0:.1f}s) | +Mob: {b_m} | +Email: {b_e} | +LL: {b_l} || Cumul: Mob +{tot_mobs:,}, Email +{tot_emails:,}, LL +{tot_lls:,}", flush=True)

        if (b + 1) % 30 == 0:
            try:
                from rebuild_remediated_deliverables import build_remediated_deliverables
                build_remediated_deliverables()
            except Exception as e:
                print(f"[!] Interim export error: {e}", flush=True)

    print(f"[✓] Phase 2 Complete! Added Mobiles: {tot_mobs:,} | Raw Emails Harvested: {tot_emails:,} | Landlines: {tot_lls:,}")


if __name__ == "__main__":
    run_phase2_enricher()
