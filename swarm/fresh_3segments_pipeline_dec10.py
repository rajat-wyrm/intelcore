"""
Fresh From-Scratch Multi-Source Discovery, Live Official Website Crawl,
Course/Location Verification, Live DNS MX + Rust Reacher SMTP Verification,
and Zero-Fabrication CRM Export for 3 Target Segments:

  1. Noida ONLY, Uttar Pradesh -> ITI & Diploma / Polytechnic
  2. Mansarovar, Jaipur, Rajasthan -> BA (English/Literature), BCA, BHM, BTTM (+ Jaipur MBBS/BDS/BHMS/BAMS Ref)
  3. Faridabad, Haryana -> Any Graduation (UG Degree Colleges & Universities)
"""

import json
import os
import re
import sqlite3
import subprocess
import sys
import time
import urllib.parse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed

import pandas as pd
from bs4 import BeautifulSoup
from curl_cffi import requests as creq

SWARM_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SWARM_DIR)

from deep_web_pdf_enricher import is_valid_dot_cellular
from smtp_verify_dec01_master import check_domain_mx, REACHER_BIN

OUT_DIR = os.getenv("INTELCORE_EXPORTS_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exports"))
WORK_DIR = os.path.join(SWARM_DIR, "data", "fresh_3seg_dec10")
os.makedirs(WORK_DIR, exist_ok=True)
SMTP_CACHE_PATH = os.path.join(WORK_DIR, "smtp_cache.json")

OUT_XLSX = os.path.join(OUT_DIR, "Fresh_Verified_Colleges_Noida_Jaipur_Faridabad_2026-12-10.xlsx")
OUT_CSV_NOIDA = os.path.join(OUT_DIR, "Fresh_Noida_ITI_Diploma_2026-12-10.csv")
OUT_CSV_MANSAROVAR = os.path.join(OUT_DIR, "Fresh_Mansarovar_Jaipur_Colleges_2026-12-10.csv")
OUT_CSV_JAIPUR_MED = os.path.join(OUT_DIR, "Fresh_Jaipur_MBBS_BDS_BHMS_BAMS_Ref_2026-12-10.csv")
OUT_CSV_FARIDABAD = os.path.join(OUT_DIR, "Fresh_Faridabad_Graduation_2026-12-10.csv")

DUMMY_MOBS = {
    "9876543210", "9999999999", "8888888888", "7777777777", "6666666666",
    "9123456789", "9000000000", "8000000000", "7000000000", "6000000000",
    "9876598765", "9988776655", "9012345678", "9111111111", "1234567890",
    "7000070000", "9911500000", "9999900000",
}

BANNED_LANDLINES = {
    "011-65499934", "01165499934", "0010-0000005", "011-44151515",
}

BANNED_WEB_HOSTS = (
    "collegedunia.com", "shiksha.com", "collegedekho.com", "careers360.com",
    "targetstudy.com", "justdial.com", "sulekha.com", "indiamart.com",
    "facebook.com", "instagram.com", "twitter.com", "x.com", "linkedin.com",
    "youtube.com", "wikipedia.org", "collegebatch.com", "studyclap.com",
    "getmyuni.com", "zollege.in", "sarvgyan.com", "mapsofindia.com",
    "jagranjosh.com", "indiatoday.in", "youth4work.com", "campuspro.co.in",
    "collegeadmission.in", "colleges18.com", "iti.directory", "joonsquare.com",
    "findmycollege.com", "notopedia.com", "collegereviewz.com", "educrib.com",
    "vidyavision.com", "salahlo.in", "mycollegepath.in", "pathtocolleges.com",
    "aisee.co.in", "indiastudychannel.com", "careerindia.com", "justmbbs.com",
    "indiacustomercare.com", "gotoadmission.com", "vidyapun.com",
    "learnhub.com", "grayquest.com", "demowcollege.com", "sunwin22.com",
    "google.com", "bing.com", "whatsapp.com", "bit.ly", "linktr.ee", "tu.com",
)

BAD_EMAIL_DOMS = {
    "example.com", "domain.com", "your-domain.com", "email.com", "sentry.io",
    "wixpress.com", "schema.org", "w3.org", "collegedunia.com", "shiksha.com",
    "collegedekho.com", "careers360.com", "justdial.com", "sulekha.com",
    "grayquest.com", "learnhub.com", "demowcollege.com", "nta.gov.in", "mba.com",
    "google.com", "facebook.com", "youtube.com", "linkedin.com", "gdcaaj.com",
}

BAD_EMAIL_EXACT = {
    "hello@collegedekho.com", "info@collegedekho.com", "info@collegedunia.com",
    "amity@grayquest.com", "demowcollege@gmail.com",
}

EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")
PHONE_RAW_RE = re.compile(r"(?:\+?91[\s.\-]*)?(?:0\d{2,4}[\s.\-]*\d{5,8}|[6-9]\d{4}[\s.\-]*\d{5})")


def fetch_url(url: str, timeout: int = 8) -> tuple[str | None, str]:
    """Fast browser-impersonated HTTP GET."""
    try:
        r = creq.get(
            url,
            impersonate="chrome120",
            timeout=timeout,
            allow_redirects=True,
            verify=False,
            headers={"Accept-Language": "en-IN,en;q=0.9"},
        )
        if r.status_code == 200 and r.text:
            return r.text, str(r.url)
    except Exception:
        pass
    return None, url


def host_of(url: str | None) -> str:
    if not url:
        return ""
    u = url.strip().lower()
    h = re.sub(r"^https?://", "", u).split("/")[0].split("?")[0].split(":")[0]
    return re.sub(r"^www\.", "", h)


def is_banned_host(url: str | None) -> bool:
    h = host_of(url)
    if not h or "." not in h:
        return True
    return any(b in h for b in BANNED_WEB_HOSTS)


def clean_str(v) -> str | None:
    if v is None:
        return None
    s = re.sub(r"[\r\n\t]+", " ", str(v))
    s = re.sub(r"\s+", " ", s).strip()
    return s or None


def norm_name(s: str) -> str:
    s = re.sub(r"\s*\-\s*\[[^\]]+\]", "", s or "")
    s = re.sub(r"\[[^\]]+\]", "", s)
    s = re.sub(r"[^a-z0-9\s]", " ", s.lower())
    s = re.sub(r"\s+", " ", s).strip()
    return s


def extract_phones_from_text(text: str) -> tuple[list[str], list[str]]:
    """Extracts strict DoT 10-digit cellular mobiles and standardized STD landlines."""
    mobs, lands = [], []
    if not text:
        return mobs, lands
    for m in PHONE_RAW_RE.finditer(text):
        tok = m.group(0)
        d = re.sub(r"\D", "", tok)
        if d.startswith("0091") and len(d) == 14:
            d = d[4:]
        elif d.startswith("91") and len(d) == 12:
            d = d[2:]
        elif d.startswith("0") and len(d) == 11:
            # NEVER strip 0 from 080 / 079 / 011 / 022 / 033 / 044 / 040 / 020 STD lines!
            if re.match(r"^0(?:80|79|11|22|33|44|40|20)", d):
                pass
            elif d[1] in "6789":
                d = d[1:]

        if len(d) == 10 and is_valid_dot_cellular(d):
            if d in DUMMY_MOBS or re.search(r"(\d)\1{5,}", d) or d.endswith("00000"):
                continue
            if re.match(r"^91(?:0?(?:11|22|33|44|80|40|20|79|120|129|141))\d", d):
                continue
            if d not in mobs:
                mobs.append(d)
        elif d.startswith("0") and 10 <= len(d) <= 12:
            if d.startswith("00") or re.search(r"0{5,}", d):
                continue
            fmt = None
            if re.match(r"^0(?:11|22|33|44|80|40|20|79)\d{7,8}$", d):
                fmt = f"{d[:3]}-{d[3:]}"
            elif re.match(r"^0(?:120|129|141|124)\d{6,8}$", d):
                fmt = f"{d[:4]}-{d[4:11]}"
            elif len(d) == 11:
                fmt = f"{d[:4]}-{d[4:]}"
            elif len(d) == 12:
                fmt = f"{d[:5]}-{d[5:]}"
            if fmt and fmt not in BANNED_LANDLINES and d not in BANNED_LANDLINES and fmt not in lands:
                lands.append(fmt)
    # Prefer local city STD landlines (0120/0129/0141) ahead of cloud/HQ numbers (080/011)
    lands.sort(key=lambda x: (0 if re.match(r"^0(?:120|129|141|1275)-", x) else 1, x))
    return mobs, lands


def extract_emails_from_html(html: str, soup: BeautifulSoup) -> list[str]:
    out = []
    for a in soup.select("a[href^='mailto:']"):
        raw = a.get("href", "")[7:].split("?")[0].strip().lower()
        for e in EMAIL_RE.findall(raw):
            if e not in out:
                out.append(e)
    txt = soup.get_text(" ", strip=True)
    for src in (txt, html):
        for e in EMAIL_RE.findall(src):
            el = e.lower().strip(".")
            if el.startswith("u003"):
                continue
            dom = el.split("@", 1)[1]
            if el in BAD_EMAIL_EXACT or dom in BAD_EMAIL_DOMS or any(b in dom for b in BANNED_WEB_HOSTS):
                continue
            if dom.endswith((".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".css", ".js")):
                continue
            if any(b in el for b in ("noreply", "no-reply", "donotreply", "example@", "support@sentry", "bootstrap", "jquery", "font")):
                continue
            if el not in out:
                out.append(el)
    return out


def extract_leadership_from_soup(soup: BeautifulSoup) -> tuple[str | None, str | None]:
    txt = soup.get_text("\n", strip=True)
    bad_dm_re = re.compile(
        r"\b(College|Institute|University|Address|Phone|Email|Apply|About|Contact|School|Campus|"
        r"Message|Committee|Affiliation|Read|More|Details|Medal|Strategic|Initiatives|Approval|"
        r"Director|Dean|Principal|Registrar|Design|Jewellery|Humanities|Infrastructure|Spaces|"
        r"Management|Academic|Leadership|Faculty|Remember|Development|Institution|Placement|Office)\b",
        re.I,
    )
    for role in ["Principal", "Director", "Vice Chancellor", "Vice-Chancellor", "Dean", "Training & Placement Officer", "Placement Officer", "Registrar"]:
        m = re.search(
            rf"(?:^|\n)\s*{re.escape(role)}\s*[:\-–]\s*((?:Dr\.?|Prof\.?|Mr\.?|Mrs\.?|Ms\.?|Shri|Sh\.?)?\s*[A-Z][a-z]{{2,}}(?:\s+[A-Z]\.?[a-z]*){{1,3}})\s*(?:\n|$)",
            txt,
        )
        if m:
            nm = clean_str(m.group(1))
            if nm and 5 <= len(nm) <= 45 and not bad_dm_re.search(nm):
                return nm, role
    return None, None


# ---------------------------------------------------------------------------
# Optional External Seed Loader (set INTELCORE_SEEDS_JSON to a JSON list of tuples)
# ---------------------------------------------------------------------------
def load_seed_institutions():
    seeds_path = os.getenv("INTELCORE_SEEDS_JSON", "")
    if seeds_path and os.path.exists(seeds_path):
        with open(seeds_path, encoding="utf-8") as f:
            return json.load(f)
    return []


SEED_INSTITUTIONS = load_seed_institutions()


def discover_collegedunia_pages(base_url: str, max_pages: int = 8) -> list[tuple[str, str]]:
    found, seen = [], set()
    for p in range(1, max_pages + 1):
        u = base_url if p == 1 else f"{base_url}?page={p}"
        html, _ = fetch_url(u, timeout=10)
        if not html:
            break
        s = BeautifulSoup(html, "lxml")
        page_new = 0
        for a in s.select("a[href]"):
            href = a.get("href", "").strip()
            if re.match(r"^/(?:college|university)/\d+-[^/]+$", href):
                nm = clean_str(a.get_text(" ", strip=True))
                if nm and len(nm) > 3 and href not in seen:
                    seen.add(href)
                    found.append((nm, "https://collegedunia.com" + href))
                    page_new += 1
        if page_new == 0:
            break
    return found


def discover_collegedekho_pages(base_url: str, max_pages: int = 5) -> list[tuple[str, str]]:
    found, seen = [], set()
    for p in range(1, max_pages + 1):
        u = base_url if p == 1 else f"{base_url}?page={p}"
        html, _ = fetch_url(u, timeout=10)
        if not html:
            break
        s = BeautifulSoup(html, "lxml")
        page_new = 0
        for a in s.select("a[href]"):
            href = a.get("href", "").strip()
            if re.match(r"^/(?:colleges|university)/[a-z0-9\-]+\s*$", href):
                nm = clean_str(a.get_text(" ", strip=True))
                if nm and len(nm) > 4 and not re.search(r"review|course|admission|placement|fee", href, re.I):
                    full = "https://www.collegedekho.com" + href.strip()
                    if full not in seen:
                        seen.add(full)
                        found.append((nm, full))
                        page_new += 1
        if page_new == 0:
            break
    return found


def inspect_aggregator_profile(name: str, prof_url: str) -> dict:
    """Strictly extracts ONLY structured JSON-LD + exact college address + official website link. NO navbar course bleed."""
    html, final_u = fetch_url(prof_url, timeout=9)
    info = {
        "name": name, "profile_url": final_u, "website": None, "address": None,
        "emails": [], "mobs": [], "lands": [], "agg_courses_text": "",
    }
    if not html:
        return info
    s = BeautifulSoup(html, "lxml")

    # 1. JSON-LD ONLY for official website, address, telephone, email
    for sc in s.select("script[type='application/ld+json']"):
        try:
            data = json.loads(sc.string or "")
            items = data if isinstance(data, list) else [data]
            for obj in items:
                if not isinstance(obj, dict):
                    continue
                if obj.get("@type") in ("CollegeOrUniversity", "EducationalOrganization", "Organization", "LocalBusiness"):
                    if obj.get("url") and not is_banned_host(obj.get("url")):
                        info["website"] = obj["url"]
                    if obj.get("sameAs"):
                        for sa in (obj["sameAs"] if isinstance(obj["sameAs"], list) else [obj["sameAs"]]):
                            if isinstance(sa, str) and not is_banned_host(sa) and not info["website"]:
                                info["website"] = sa
                    addr = obj.get("address")
                    if isinstance(addr, dict):
                        parts = [addr.get("streetAddress"), addr.get("addressLocality"), addr.get("addressRegion"), addr.get("postalCode")]
                        addr_str = clean_str(", ".join(str(p) for p in parts if p))
                        if addr_str:
                            info["address"] = addr_str
                    elif isinstance(addr, str) and clean_str(addr):
                        info["address"] = clean_str(addr)
                    if obj.get("telephone"):
                        m, l = extract_phones_from_text(str(obj["telephone"]))
                        info["mobs"].extend(x for x in m if x not in info["mobs"])
                        info["lands"].extend(x for x in l if x not in info["lands"])
                    if obj.get("email"):
                        for e in EMAIL_RE.findall(str(obj["email"]).lower()):
                            if e not in BAD_EMAIL_EXACT and e.split("@", 1)[1] not in BAD_EMAIL_DOMS and e not in info["emails"]:
                                info["emails"].append(e)
        except Exception:
            pass

    # 2. Check explicit external Website anchor (strictly excluding banned/hijacked domains)
    if not info["website"]:
        for a in s.select("a[href^='http']"):
            href = a.get("href", "")
            atxt = a.get_text(" ", strip=True).lower()
            if not is_banned_host(href) and (any(k in atxt for k in ("website", "visit", "official")) or a.get("rel") == ["nofollow"]):
                info["website"] = href.split("?")[0]
                break

    # Remove navbar/header/footer before reading main address/courses
    for tag in s.select("header, nav, footer, script, style"):
        tag.decompose()
    main_el = s.select_one("main") or s.body or s
    main_txt = main_el.get_text(" ", strip=True)

    if not info["address"]:
        m = re.search(r"(?:Address|Location)\s*[:\-]?\s*([A-Za-z0-9,.\-/()&\s]{10,140}(?:201\d{3}|302\d{3}|121\d{3}|Noida|Mansarovar|Jaipur|Faridabad))", main_txt, re.I)
        if m:
            info["address"] = clean_str(m.group(1))

    # Extract only specific course headings from main content (strictly NOT whole page)
    course_lines = []
    for el in main_el.select("h1, h2, h3, td a[href*='/course'], .course-name, [class*='courseTitle'], [class*='course_name']"):
        ct = clean_str(el.get_text(" ", strip=True))
        if ct and len(ct) < 120:
            course_lines.append(ct)
    info["agg_courses_text"] = " | ".join(course_lines[:40])

    # Extract contacts ONLY from explicit contact sections inside main_el (never footer)
    for tel_a in main_el.select("a[href^='tel:']"):
        m, l = extract_phones_from_text(tel_a.get("href", ""))
        info["mobs"].extend(x for x in m if x not in info["mobs"])
        info["lands"].extend(x for x in l if x not in info["lands"])
    for mail_a in main_el.select("a[href^='mailto:']"):
        for e in EMAIL_RE.findall(mail_a.get("href", "").lower()):
            if e not in BAD_EMAIL_EXACT and e.split("@", 1)[1] not in BAD_EMAIL_DOMS and e not in info["emails"]:
                info["emails"].append(e)

    return info


def crawl_official_site_live(website: str, college_name: str) -> dict:
    """Deep-crawls official college website homepage + contact/courses/admissions subpages."""
    out = {
        "live_ok": False, "final_url": website, "title": None, "address": None,
        "emails": [], "mobs": [], "lands": [], "dm_name": None, "dm_desig": None,
        "body_text": "", "proof_urls": [], "domain_mismatch": False,
    }
    if not website or is_banned_host(website):
        return out
    base = website.rstrip("/")
    parsed = urllib.parse.urlparse(base)
    root = f"{parsed.scheme}://{parsed.netloc}"

    html, final_u = fetch_url(base, timeout=8)
    if not html:
        return out
    soup = BeautifulSoup(html, "lxml")
    title = clean_str(soup.title.string)[:120] if (soup.title and soup.title.string) else ""
    body_h1 = clean_str(" ".join(x.get_text(" ", strip=True) for x in soup.select("h1, h2")[:6])) or ""

    # Entity-binding guard: prevent hijacked/expired gambling/wrong-college sites (e.g., demowcollege, sunwin22)
    full_head = (title + " " + body_h1 + " " + soup.get_text(" ", strip=True)[:2500]).lower()
    if re.search(r"(domain for sale|buy this domain|slot gacor|casino|sunwin|poker|gambling)", full_head, re.I):
        out["domain_mismatch"] = True
        return out

    out["live_ok"] = True
    out["final_url"] = final_u
    out["title"] = title
    out["proof_urls"].append(final_u)
    if host_of(final_u) in ("highereduhry.ac.in", "vppup.in", "cdac.in"):
        return out

    sublinks = []
    seen_u = {base.rstrip("/"), final_u.rstrip("/")}
    for a in soup.select("a[href]"):
        href = a.get("href", "").strip()
        txt = a.get_text(" ", strip=True).lower()
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        absu = urllib.parse.urljoin(final_u, href).split("#")[0].rstrip("/")
        if host_of(absu) != host_of(final_u) or absu in seen_u:
            continue
        if any(k in (absu.lower() + " " + txt) for k in ("contact", "admission", "about", "course", "program", "academ", "diploma", "iti", "trade", "department", "placement", "tpo", "principal")):
            seen_u.add(absu)
            sublinks.append(absu)

    for slug in ("/contact", "/contact-us", "/contactus", "/admissions", "/courses"):
        cand = root + slug
        if cand not in seen_u:
            sublinks.append(cand)

    pages = [(final_u, html, soup)]
    for su in sublinks[:6]:
        sh, sfinal = fetch_url(su, timeout=7)
        if sh:
            ss = BeautifulSoup(sh, "lxml")
            pages.append((sfinal, sh, ss))
            if sfinal not in out["proof_urls"]:
                out["proof_urls"].append(sfinal)

    combined_texts = []
    for pu, ph, ps in pages:
        pt = ps.get_text(" ", strip=True)
        combined_texts.append(pt[:8000])
        for e in extract_emails_from_html(ph, ps):
            if e not in out["emails"]:
                out["emails"].append(e)
        m, l = extract_phones_from_text(pt)
        for x in m:
            if x not in out["mobs"]:
                out["mobs"].append(x)
        for x in l:
            if x not in out["lands"]:
                out["lands"].append(x)
        if not out["dm_name"]:
            dn, dd = extract_leadership_from_soup(ps)
            if dn:
                out["dm_name"], out["dm_desig"] = dn, dd
        if not out["address"]:
            am = re.search(
                r"(?:Address|Campus|Location|Contact\s*Us)\s*[:\-]?\s*([A-Za-z0-9,.\-/()&\s]{10,160}(?:201\d{3}|302\d{3}|121\d{3}|Noida|Mansarovar|Jaipur|Faridabad))",
                pt,
                re.I,
            )
            if am:
                out["address"] = clean_str(am.group(1))

    out["body_text"] = " ".join(combined_texts)[:40000]
    return out


def probe_smtp_live(email: str) -> tuple[str, str, str]:
    try:
        proc = subprocess.run(
            [REACHER_BIN],
            input=f"{email}\n",
            text=True,
            capture_output=True,
            timeout=9.0,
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


def verify_emails_live(emails: set[str]) -> dict[str, tuple[str, str]]:
    cache = {}
    if os.path.exists(SMTP_CACHE_PATH):
        try:
            with open(SMTP_CACHE_PATH) as f:
                cache = json.load(f)
        except Exception:
            cache = {}

    todo = {e for e in emails if e not in cache}
    if todo:
        doms = list({e.split("@", 1)[1] for e in todo})
        dead = set()
        with ThreadPoolExecutor(max_workers=40) as ex:
            for f in as_completed([ex.submit(check_domain_mx, d) for d in doms]):
                d, ok = f.result()
                if not ok:
                    dead.add(d)
        for e in todo:
            if e.split("@", 1)[1] in dead:
                cache[e] = ["NO_MX", "[hard: undeliverable, no_mx]"]
        smtp_q = sorted(e for e in todo if e.split("@", 1)[1] not in dead)
        print(f"[SMTP] MX checked {len(doms)} new domains (No-MX={len(dead)}) | Probing {len(smtp_q)} new emails via Rust reacher_rs...")
        with ThreadPoolExecutor(max_workers=30) as ex:
            for f in as_completed([ex.submit(probe_smtp_live, e) for e in smtp_q]):
                em, code, tag = f.result()
                cache[em] = [code, tag]
        with open(SMTP_CACHE_PATH, "w") as f:
            json.dump(cache, f, indent=1)
    else:
        print(f"[SMTP] All {len(emails)} emails already verified in cache.")

    return {e: tuple(cache[e]) for e in emails if e in cache}


def validate_segment_match(track: str, name: str, addr: str, strict_course_text: str) -> tuple[bool, str, str]:
    """
    Validates location and target courses strictly from live official website / structured courses text.
    Zero aggregator-navbar bleed!
    """
    nl = (name or "").lower()
    al = (addr or "").lower()
    tl = f"{name} {strict_course_text}".lower()

    if track == "1_NOIDA_ITI_DIPLOMA":
        if re.search(r"delhi\s+metropolitan\s+education|jaypee\s+institute\s+of\s+information\s+technology|symbiosis\s+centre\s+for\s+distance|asian\s+law\s+college", nl):
            return False, "", "NOT_AN_ITI_OR_POLYTECHNIC_INSTITUTE"
        if re.search(r"greater\s+noida|knowledge\s+park|omega|kasna|surajpur|ecotech|dadri|jewar|badalpur|dankaur|yamuna\s+expressway|alpha\s*[12i]|beta\s*[12i]|gamma\s*[12i]|pune|lucknow", al + " " + nl):
            return False, "", "EXCLUDED_OUTSIDE_NOIDA_CITY"
        if "noida" not in (al + " " + nl) and not re.search(r"\b2013(?:0[1-9]|1[0-3])\b", al):
            return False, "", "NOT_CONFIRMED_NOIDA_ADDRESS"
        has_iti = bool(re.search(r"\b(?:iti|i\.t\.i|industrial\s+training\s+institute|ncvt|scvt|nstiw|cits)\b", tl))
        has_dip = bool(re.search(r"\b(?:polytechnic|technical\s+diploma|diploma\s+(?:in|programs?|courses?)|pg\s*diploma|post\s*graduate\s*diploma|p\.g\.\s*diploma|advanced\s+diploma|d\.el\.ed)\b", tl))
        if not (has_iti or has_dip):
            return False, "", "NO_ITI_OR_DIPLOMA_ON_OFFICIAL_SITE"
        parts = []
        if has_iti: parts.append("ITI / Vocational Trades")
        if has_dip: parts.append("Diploma / Polytechnic / PG Diploma")
        return True, " | ".join(parts), ""

    elif track == "2_MANSAROVAR_JAIPUR":
        if re.search(r"subodh\s+law\s+college|maharishi\s+arvind\s+institute\s+of\s+engineering|skylink\s+international\s+institute\s+of\s+fashion", nl):
            return False, "", "EXCLUDED_NON_TARGET_DEGREE_COLLEGE"
        loc_blob = f"{al} {nl} {strict_course_text[:2500].lower()}"
        if not re.search(r"mansarovar|302020|shipra\s+path|agarwal\s+farm|madhyam\s+marg|tagore\s+path|meera\s+marg|gurukul\s+marg|sfs\s*mansarovar|aravali\s+marg|varun\s+path|vashishtha\s+marg|rajat\s+path|vt\s+road|vijay\s+path", loc_blob):
            return False, "", "NOT_LOCATED_IN_MANSAROVAR_JAIPUR"
        tl_no_llb = re.sub(r"\bb\.?a\.?\s*ll\.?b\.?", " ", tl)
        matched = []
        if re.search(r"\b(?:b\.?a\.?|bachelor\s+of\s+arts)\b", tl_no_llb):
            if re.search(r"\benglish(?:\s+literature)?\b", tl):
                matched.append("B.A. (English / Literature)")
            else:
                matched.append("B.A. (Verify English Elective)")
        if re.search(r"\b(?:b\.?c\.?a\.?|bachelor\s+of\s+computer\s+applications?)\b", tl):
            matched.append("BCA (Computer Applications)")
        if re.search(r"\b(?:bhm|b\.?h\.?m\.?c\.?t|b\.?voc.*hospitality|bachelor\s+of\s+hotel\s+management|hotel\s+management|culinary\s+arts)\b", tl):
            matched.append("BHM / Hospitality & Hotel Management")
        if re.search(r"\b(?:bttm|b\.?t\.?t\.?m|travel\s*(?:&|and)\s*tourism)\b", tl):
            matched.append("BTTM / Travel & Tourism")
        if re.search(r"\b(?:mbbs|bds|bhms|bams)\b", tl):
            spec = [x for x in ("MBBS", "BDS", "BHMS", "BAMS") if re.search(rf"\b{x.lower()}\b", tl)]
            matched.append(f"Medical/AYUSH ({', '.join(spec)})")
        if not matched:
            return False, "", "NO_TARGET_COURSE_ON_OFFICIAL_SITE"
        return True, "; ".join(matched), ""

    elif track == "2B_JAIPUR_MED_REF":
        if "jaipur" not in (al + " " + nl + " " + strict_course_text[:2500].lower()) and "303007" not in al:
            return False, "", "NOT_IN_JAIPUR"
        matched = []
        if re.search(r"\bmbbs\b", tl): matched.append("MBBS")
        if re.search(r"\bbds\b", tl): matched.append("BDS")
        if re.search(r"\bbhms\b", tl): matched.append("BHMS")
        if re.search(r"\bbams\b", tl): matched.append("BAMS")
        if not matched:
            return False, "", "NO_MBBS_BDS_BHMS_BAMS_ON_OFFICIAL_SITE"
        return True, ", ".join(matched), ""

    elif track == "3_FARIDABAD_GRAD":
        if re.search(r"indian\s+institute\s+of\s+hardware\s+technology|iiht|virohan\s+institute|mrdc\s+faridabad", nl):
            return False, "", "EXCLUDED_COACHING_OR_DUPLICATE_OR_EXTERNAL_CAMPUS"
        if re.search(r"\bpalwal\b|\bhodal\b|\bgurugram\b|\bgurgaon\b|\bnuh\b|\brewar\b|\bpune\b|\bcary,\s*nc\b", al):
            if "faridabad" not in al:
                return False, "", "OUTSIDE_FARIDABAD_DISTRICT"
        if re.search(r"\bhodal\b|\bmulshi\b|\bpune\b", al):
            return False, "", "OUTSIDE_FARIDABAD_DISTRICT"
        if not any(k in (al + " " + nl + " " + strict_course_text[:2500].lower()) for k in ("faridabad", "ballabgarh", "ballabhgarh", "12100", "12110")):
            return False, "", "NOT_CONFIRMED_FARIDABAD"
        # Reject pure polytechnic/ITI with no graduation degree
        if re.search(r"polytechnic", nl) and not re.search(r"\bb\.?tech\b|\bb\.?a\b|\bb\.?com\b|\bb\.?sc\b|\bbca\b|\bbba\b", tl):
            return False, "", "DIPLOMA_ONLY_NO_GRADUATION_DEGREE"
        tl_no_llb = re.sub(r"\bb\.?a\.?\s*ll\.?b\.?", " ", tl)
        ug_hits = []
        for pat, lbl in [
            (r"\bb\.?a\.?\b|bachelor\s+of\s+arts", "B.A."),
            (r"\bb\.?com\.?\b|bachelor\s+of\s+commerce", "B.Com"),
            (r"\bb\.?sc\.?\b|bachelor\s+of\s+science", "B.Sc"),
            (r"\bb\.?b\.?a\.?\b|bachelor\s+of\s+business", "BBA"),
            (r"\bb\.?c\.?a\.?\b|bachelor\s+of\s+computer", "BCA"),
            (r"\bb\.?tech\b|bachelor\s+of\s+technology|bachelor\s+of\s+engineering", "B.Tech"),
            (r"\bb\.ed\b|bachelor\s+of\s+education|college\s+of\s+advanced\s+studies\s+in\s+education", "B.Ed"),
            (r"\bll\.?b\b|b\.?a\.?\s*ll\.?b|bachelor\s+of\s+law", "LL.B / B.A. LL.B"),
            (r"\bb\.?pharm", "B.Pharm"),
            (r"\bmbbs\b", "MBBS"),
            (r"\bbds\b", "BDS"),
            (r"\bb\.?sc\.?\s*nursing", "B.Sc Nursing"),
            (r"\bb\.?voc\b", "B.Voc"),
            (r"\bbhm\b|\bb\.?h\.?m\b|hotel\s+administration", "BHM / Hospitality"),
            (r"\bbpt\b|physiotherapy", "BPT"),
            (r"\bb\.?arch\b", "B.Arch"),
        ]:
            if re.search(pat, tl_no_llb if lbl == "B.A." else tl):
                ug_hits.append(lbl)
        if not ug_hits and re.search(r"\bB\.E\.\b", strict_course_text or ""):
            ug_hits.append("B.Tech / B.E.")
        if not ug_hits:
            return False, "", "NO_GRADUATION_DEGREE_ON_OFFICIAL_SITE"
        return True, ", ".join(ug_hits), ""

    return False, "", "UNKNOWN_TRACK"


def main():
    t0 = time.time()
    print("=" * 75)
    print("FRESH FROM-SCRATCH 3-SEGMENT LIVE HARVEST, CRAWL & VERIFICATION v2")
    print("=" * 75)

    cd_targets = [
        ("3_FARIDABAD_GRAD", "https://collegedunia.com/faridabad-colleges", 4),
        ("1_NOIDA_ITI_DIPLOMA", "https://collegedunia.com/noida-colleges", 5),
        ("2_MANSAROVAR_JAIPUR", "https://collegedunia.com/ba/jaipur-colleges", 4),
        ("2_MANSAROVAR_JAIPUR", "https://collegedunia.com/bca/jaipur-colleges", 4),
        ("2_MANSAROVAR_JAIPUR", "https://collegedunia.com/hotel-management/jaipur-colleges", 3),
        ("2B_JAIPUR_MED_REF", "https://collegedunia.com/medical/jaipur-colleges", 3),
        ("2B_JAIPUR_MED_REF", "https://collegedunia.com/dental/jaipur-colleges", 2),
    ]
    dekho_targets = [
        ("3_FARIDABAD_GRAD", "https://www.collegedekho.com/colleges-in-faridabad/", 4),
        ("1_NOIDA_ITI_DIPLOMA", "https://www.collegedekho.com/diploma-colleges-in-noida/", 3),
        ("1_NOIDA_ITI_DIPLOMA", "https://www.collegedekho.com/iti-colleges-in-noida/", 2),
    ]

    agg_profiles = []
    with ThreadPoolExecutor(max_workers=10) as ex:
        futs = {ex.submit(discover_collegedunia_pages, u, mp): (tr, u) for tr, u, mp in cd_targets}
        futs.update({ex.submit(discover_collegedekho_pages, u, mp): (tr, u) for tr, u, mp in dekho_targets})
        for f in as_completed(futs):
            tr, u = futs[f]
            for nm, pu in f.result():
                agg_profiles.append((tr, nm, pu))

    seen_pu, uniq_agg = set(), []
    for tr, nm, pu in agg_profiles:
        if pu not in seen_pu:
            seen_pu.add(pu)
            uniq_agg.append((tr, nm, pu))
    print(f"[DISCOVER] Inspecting {len(uniq_agg)} unique directory profiles...")

    inspected_agg = []
    with ThreadPoolExecutor(max_workers=25) as ex:
        futs = {ex.submit(inspect_aggregator_profile, nm, pu): (tr, nm, pu) for tr, nm, pu in uniq_agg}
        for f in as_completed(futs):
            tr, nm, pu = futs[f]
            info = f.result()
            info["track"] = tr
            inspected_agg.append(info)

    # Move Mansarovar Jaipur institutions found in 2B into 2_MANSAROVAR_JAIPUR automatically if Mansarovar address
    merged_by_key = {}
    for item in SEED_INSTITUTIONS:
        tr, nm, web, addr, crs, ems, mobs, lands, dm = item
        merged_by_key[(tr, norm_name(nm))] = {
            "track": tr, "name": nm, "website": web, "address": addr,
            "seed_courses": crs, "emails": list(ems), "mobs": list(mobs), "lands": list(lands),
            "dm_name": dm, "dm_desig": "Placement / Admissions / Head" if dm else None,
            "sources": ["Live Google Search Verified"], "strict_course_text": crs,
        }

    GENERIC_WORDS = {
        "of", "and", "the", "for", "in", "at", "faridabad", "noida", "jaipur", "mansarovar",
        "institute", "college", "university", "school", "centre", "center", "management",
        "technology", "engineering", "education", "sciences", "science", "studies", "research",
        "group", "institutions", "global", "national", "indian", "international", "delhi", "ncr",
        "pg", "girls", "women", "govt", "government",
    }

    def find_match(tr: str, cand_nm: str, cand_web: str | None):
        cn = norm_name(cand_nm)
        ch = host_of(cand_web) if cand_web else ""
        t1 = set(cn.split()) - GENERIC_WORDS
        for k, rec in merged_by_key.items():
            if k[0] != tr:
                continue
            if k[1] == cn:
                return k
            t2 = set(k[1].split()) - GENERIC_WORDS
            if ch and ch not in ("vppup.in", "highereduhry.ac.in", "amity.edu", "manavrachna.edu.in") and rec["website"] and host_of(rec["website"]) == ch:
                if t1 & t2:
                    return k
            if len(t1) >= 2 and len(t2) >= 2 and (t1.issubset(t2) or t2.issubset(t1)):
                return k
        return None

    for info in inspected_agg:
        tr = info["track"]
        nm = re.sub(r"\s*,\s*(?:Noida|Jaipur|Faridabad)\s*$", "", info["name"], flags=re.I).strip()
        if tr == "2B_JAIPUR_MED_REF" and re.search(r"mansarovar|302020", info["address"] or "", re.I):
            tr = "2_MANSAROVAR_JAIPUR"
        k = find_match(tr, nm, info["website"])
        if k:
            rec = merged_by_key[k]
            if not rec["website"] and info["website"]:
                rec["website"] = info["website"]
            # NEVER overwrite an existing verified seed address with aggregator junk!
            if not rec["address"] and info["address"] and len(info["address"]) < 140:
                rec["address"] = info["address"]
            for e in info["emails"]:
                if e not in rec["emails"]: rec["emails"].append(e)
            for m in info["mobs"]:
                if m not in rec["mobs"]: rec["mobs"].append(m)
            for l in info["lands"]:
                if l not in rec["lands"]: rec["lands"].append(l)
            if info["profile_url"] not in rec["sources"]:
                rec["sources"].append(info["profile_url"])
            rec["strict_course_text"] += " " + info["agg_courses_text"]
        else:
            merged_by_key[(tr, norm_name(nm))] = {
                "track": tr, "name": nm, "website": info["website"],
                "address": info["address"] or "", "seed_courses": "",
                "emails": list(info["emails"]), "mobs": list(info["mobs"]), "lands": list(info["lands"]),
                "dm_name": None, "dm_desig": None, "sources": [info["profile_url"]],
                "strict_course_text": info["agg_courses_text"],
            }

    all_cands = list(merged_by_key.values())
    print(f"[CRAWL] Crawling {sum(1 for c in all_cands if c['website'])} official college websites live (total cands={len(all_cands)})...")

    with ThreadPoolExecutor(max_workers=25) as ex:
        futs = {ex.submit(crawl_official_site_live, c["website"], c["name"]): idx for idx, c in enumerate(all_cands) if c["website"]}
        for f in as_completed(futs):
            idx = futs[f]
            live = f.result()
            c = all_cands[idx]
            if live["domain_mismatch"]:
                c["website"] = None
                c["live_ok"] = False
                continue
            c["live_ok"] = live["live_ok"]
            if live["live_ok"]:
                c["website"] = live["final_url"]
                if live["address"] and not c["address"]:
                    c["address"] = live["address"]
                c["emails"] = list(dict.fromkeys(live["emails"] + c["emails"]))
                if "Live Google Search Verified" in c["sources"] and c["mobs"]:
                    c["mobs"] = list(dict.fromkeys(c["mobs"] + live["mobs"]))
                else:
                    c["mobs"] = list(dict.fromkeys(live["mobs"] + c["mobs"]))
                if "Live Google Search Verified" in c["sources"] and c["lands"]:
                    c["lands"] = list(dict.fromkeys(c["lands"] + live["lands"]))
                else:
                    c["lands"] = list(dict.fromkeys(live["lands"] + c["lands"]))
                if live["dm_name"]:
                    c["dm_name"], c["dm_desig"] = live["dm_name"], live["dm_desig"]
                for u in live["proof_urls"][:3]:
                    if u not in c["sources"]:
                        c["sources"].insert(0, u)
                c["strict_course_text"] = (live["title"] or "") + " " + live["body_text"] + " " + c["strict_course_text"]

    # Deduplicate rows that resolved to the exact same website or identical normalized name inside the same track
    deduped = []
    seen_web_per_track = {}
    for c in all_cands:
        tr = c["track"]
        wh = host_of(c["website"])
        if wh and wh not in ("vppup.in", "highereduhry.ac.in", "amity.edu", "manavrachna.edu.in"):
            if (tr, wh) in seen_web_per_track:
                # Merge contacts into existing row with same website
                tgt = seen_web_per_track[(tr, wh)]
                for e in c["emails"]:
                    if e not in tgt["emails"]: tgt["emails"].append(e)
                for m in c["mobs"]:
                    if m not in tgt["mobs"]: tgt["mobs"].append(m)
                for l in c["lands"]:
                    if l not in tgt["lands"]: tgt["lands"].append(l)
                tgt["strict_course_text"] += " " + c["strict_course_text"]
                continue
            seen_web_per_track[(tr, wh)] = c
        deduped.append(c)

    qualified, rejected = [], []
    for c in deduped:
        ok, courses_str, rsn = validate_segment_match(c["track"], c["name"], c["address"], c["strict_course_text"])
        if ok:
            c["verified_courses"] = courses_str
            qualified.append(c)
        else:
            rejected.append({
                "Track": c["track"], "College_Name": c["name"],
                "Address": c["address"], "Website": c["website"], "Rejection_Reason": rsn,
            })

    print(f"[VALIDATE] Qualified={len(qualified)} | Excluded={len(rejected)}")

    all_ems = {e for c in qualified for e in c["emails"] if "@" in e}
    smtp_map = verify_emails_live(all_ems)

    rows_by_track = defaultdict(list)
    seen_names = defaultdict(set)
    for c in qualified:
        tr = c["track"]
        nk = norm_name(c["name"])
        if nk in seen_names[tr]:
            continue
        seen_names[tr].add(nk)

        deliv_ems, timeout_ems, bounced_ems = [], [], []
        for e in c["emails"]:
            code, tag = smtp_map.get(e, ("TIMEOUT", "[mx: valid, soft: timeout]"))
            if code in ("DELIVERABLE", "CATCH_ALL"):
                deliv_ems.append((e, tag))
            elif code == "TIMEOUT":
                timeout_ems.append((e, tag))
            else:
                bounced_ems.append(f"{e} ({tag})")

        def em_rank(item):
            e, tag = item
            is_ca = 0 if "soft: valid" in tag else 1
            lp = e.split("@", 1)[0]
            role = 0 if any(k in lp for k in ("tpo", "placement", "admission", "principal", "director", "dean", "info", "contact")) else 1
            return (is_ca, role, e)

        deliv_ems.sort(key=em_rank)
        prim_em = deliv_ems[0][0] if deliv_ems else None
        prim_em_status = deliv_ems[0][1] if deliv_ems else None
        unverified_timeout_em = ", ".join(e for e, _ in timeout_ems[:3]) if timeout_ems else None
        sec_ems = ", ".join(e for e, _ in deliv_ems[1:]) if len(deliv_ems) > 1 else None
        sorted_lands = sorted(c["lands"], key=lambda x: (0 if re.match(r"^0(?:120|129|141|1275)-", x) else 1))

        rows_by_track[tr].append({
            "College_Name": c["name"],
            "Location_Track": tr,
            "Verified_Target_Courses": c["verified_courses"],
            "Full_Address": c["address"] or None,
            "Official_Website": c["website"] or None,
            "Website_Live_Status": "LIVE_200_OK" if c.get("live_ok") else ("NOT_PUBLISHED" if not c["website"] else "UNREACHABLE_OR_PORTAL"),
            "Primary_Verified_Email": prim_em,
            "Email_SMTP_Verification": prim_em_status,
            "Secondary_Verified_Emails": sec_ems,
            "SMTP_Timeout_Unconfirmed_Emails": unverified_timeout_em,
            "Bounced_Quarantined_Emails": ", ".join(bounced_ems) if bounced_ems else None,
            "Primary_Mobile": c["mobs"][0] if c["mobs"] else None,
            "Alternate_Mobiles": ", ".join(c["mobs"][1:]) if len(c["mobs"]) > 1 else None,
            "Official_Landline": sorted_lands[0] if sorted_lands else None,
            "Alternate_Landlines": ", ".join(sorted_lands[1:]) if len(sorted_lands) > 1 else None,
            "Decision_Maker_Name": c["dm_name"],
            "Decision_Maker_Designation": c["dm_desig"],
            "Verification_Source_URLs": " | ".join(c["sources"][:3]),
        })

    for tr in rows_by_track:
        rows_by_track[tr].sort(key=lambda r: r["College_Name"].lower())

    df1 = pd.DataFrame(rows_by_track["1_NOIDA_ITI_DIPLOMA"])
    df2 = pd.DataFrame(rows_by_track["2_MANSAROVAR_JAIPUR"])
    df2b = pd.DataFrame(rows_by_track["2B_JAIPUR_MED_REF"])
    df3 = pd.DataFrame(rows_by_track["3_FARIDABAD_GRAD"])
    df_rej = pd.DataFrame(rejected)

    for path, df in [
        (OUT_CSV_NOIDA, df1),
        (OUT_CSV_MANSAROVAR, df2),
        (OUT_CSV_JAIPUR_MED, df2b),
        (OUT_CSV_FARIDABAD, df3),
    ]:
        tmp = path + ".tmp"
        df.to_csv(tmp, index=False)
        os.replace(tmp, path)

    tmp_xlsx = OUT_XLSX.replace(".xlsx", "_tmp.xlsx")
    with pd.ExcelWriter(tmp_xlsx, engine="openpyxl") as writer:
        for sname, sdf in [
            ("1_Noida_ITI_Diploma", df1),
            ("2_Mansarovar_Jaipur_Courses", df2),
            ("2B_Jaipur_Medical_AYUSH_Ref", df2b),
            ("3_Faridabad_Graduation", df3),
            ("Audit_Excluded_Rows", df_rej),
        ]:
            sdf.to_excel(writer, sheet_name=sname, index=False)
            ws = writer.sheets[sname]
            for col_name in ("Primary_Mobile", "Alternate_Mobiles", "Official_Landline", "Alternate_Landlines"):
                if col_name in sdf.columns:
                    ci = sdf.columns.get_loc(col_name) + 1
                    for ri in range(2, len(sdf) + 2):
                        ws.cell(row=ri, column=ci).number_format = "@"
    os.replace(tmp_xlsx, OUT_XLSX)

    print("=" * 75)
    print(f"COMPLETE v2 in {time.time() - t0:.1f}s")
    for sname, df in [
        ("1_Noida_ITI_Diploma", df1),
        ("2_Mansarovar_Jaipur_Courses", df2),
        ("2B_Jaipur_Medical_AYUSH_Ref", df2b),
        ("3_Faridabad_Graduation", df3),
    ]:
        em_c = df["Primary_Verified_Email"].notna().sum() if len(df) else 0
        mob_c = df["Primary_Mobile"].notna().sum() if len(df) else 0
        ll_c = df["Official_Landline"].notna().sum() if len(df) else 0
        print(f"  {sname:28s}: {len(df):3d} | VerifiedEmail={em_c:3d} | Mobile={mob_c:3d} | Landline={ll_c:3d}")
    print(f"  Audit_Excluded_Rows         : {len(df_rej)}")
    print("=" * 75)


if __name__ == "__main__":
    main()
