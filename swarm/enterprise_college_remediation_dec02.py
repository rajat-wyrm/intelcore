"""
Enterprise College Master End-to-End Remediation, Anti-Contamination,
Live Zero-Bounce SMTP Re-Verification & CRM-Ready Export Engine.

Fixes all systemic defects uncovered in forensic X-ray:
  1. Removes non-Indian foreign entities & trims/canonicalizes all 36 Indian States/UTs.
  2. Deduplicates overlapping AISHE-NULL rows into canonical AISHE institutions.
  3. Strips contaminated, swapped, commercial, aggregator, blog, social, foreign-univ,
     state-mismatched gov/nic, and shifted AISHE U-* Websites & Emails.
  4. Purges shared cross-state/cross-district free-webmail & university spam emails.
  5. Removes 910+STD disguised landlines from Mobile, standardizes STD Landline hyphenation,
     removes dummy/repeated numbers, formats all phone columns as Excel '@' plain text.
  6. Eliminates literal 'NOT_PUBLISHED', 'NULL', ';', and multi-email-list CRM blockers.
  7. Live-verifies 100% of legacy/risky/unverified emails via DNS MX + Rust reacher_rs.
  8. Exports Enterprise CRM workbooks + CSVs sorted strictly by State -> District -> College_Name.
"""

import argparse
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed

import openpyxl
import pandas as pd

SWARM_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SWARM_DIR)

from smtp_verify_dec01_master import check_domain_mx, REACHER_BIN
from deep_web_pdf_enricher import is_valid_dot_cellular

SRC_DB = os.path.join(SWARM_DIR, "data", "verified_master_2026_12_01.db")
ENT_DB = os.path.join(SWARM_DIR, "data", "enterprise_colleges_2026_12_02.db")
SMTP_CACHE_DB = os.path.join(SWARM_DIR, "data", "smtp_cache_dec02.db")

OUT_MASTER_XLSX = os.path.join(os.getenv("INTELCORE_EXPORTS_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exports")), "Enterprise_Colleges_Master_CRM_2026-12-02.xlsx")
OUT_MASTER_CSV = os.path.join(os.getenv("INTELCORE_EXPORTS_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exports")), "Enterprise_Colleges_Master_CRM_2026-12-02.csv")
OUT_CRM_XLSX = os.path.join(os.getenv("INTELCORE_EXPORTS_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exports")), "Enterprise_Colleges_Outreach_CRM_Upload_2026-12-02.xlsx")
OUT_CRM_CSV = os.path.join(os.getenv("INTELCORE_EXPORTS_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exports")), "Enterprise_Colleges_Outreach_CRM_Upload_2026-12-02.csv")

CANONICAL_STATES = {
    "andaman and nicobar islands": "Andaman and Nicobar Islands",
    "andhra pradesh": "Andhra Pradesh",
    "arunachal pradesh": "Arunachal Pradesh",
    "assam": "Assam",
    "bihar": "Bihar",
    "chandigarh": "Chandigarh",
    "chhattisgarh": "Chhattisgarh",
    "delhi": "Delhi",
    "goa": "Goa",
    "gujarat": "Gujarat",
    "haryana": "Haryana",
    "himachal pradesh": "Himachal Pradesh",
    "jammu and kashmir": "Jammu and Kashmir",
    "jharkhand": "Jharkhand",
    "karnataka": "Karnataka",
    "kerala": "Kerala",
    "ladakh": "Ladakh",
    "lakshadweep": "Lakshadweep",
    "madhya pradesh": "Madhya Pradesh",
    "maharashtra": "Maharashtra",
    "manipur": "Manipur",
    "meghalaya": "Meghalaya",
    "mizoram": "Mizoram",
    "nagaland": "Nagaland",
    "odisha": "Odisha",
    "puducherry": "Puducherry",
    "punjab": "Punjab",
    "rajasthan": "Rajasthan",
    "sikkim": "Sikkim",
    "tamil nadu": "Tamil Nadu",
    "telangana": "Telangana",
    "the dadra and nagar haveli and daman and diu": "The Dadra and Nagar Haveli and Daman and Diu",
    "tripura": "Tripura",
    "uttar pradesh": "Uttar Pradesh",
    "uttarakhand": "Uttarakhand",
    "west bengal": "West Bengal",
}

FREE_WEBMAILS = {
    "gmail.com", "yahoo.com", "yahoo.co.in", "yahoo.in", "rediffmail.com",
    "hotmail.com", "outlook.com", "live.com", "ymail.com", "msn.com",
    "icloud.com", "protonmail.com", "zoho.com", "aol.com", "googlegroups.com",
}

AGG_OR_BAD_DOM_RE = re.compile(
    r'(collegedunia|shiksha\.|careers360|collegeadmission|getmyuni|zollege|targetstudy|'
    r'sarvgyan|justdial|sulekha|indiamart|wikipedia|facebook|instagram|linkedin|youtube|'
    r'twitter|x\.com|blogspot|wordpress|weebly|wixsite|sites\.google|website\.com|'
    r'yolasite|webnode|freewebs|unaux|bit\.ly|tinyurl|linktr\.ee|jagranjosh|vidyavision|'
    r'studyguideindia|htcampus|entrancezone|edufever|schools\.org\.in|icbse\.com|asklaila|'
    r'indiaeducation|way2college|salahlo\.in|shikshasphere\.com|collegeindia\.in|'
    r'collegekampus\.com|admissionhub\.co\.in|collegechalo\.|schools360\.|best99\.in|'
    r'gmail\.com|yahoo\.com|yahoo\.co\.in|rediffmail\.com|hotmail\.com|outlook\.com|'
    r'pw\.live|tradingeconomics\.com|mfcentral\.com|cleartrip\.com|astrology\.com|'
    r'udaan\.com|shabdkosh\.com|rekhtadictionary\.com|continenten\.com|trivenialmirah\.com|'
    r'ahinsashoes\.com|spardhaschoolofmusic\.com|melbetaffiliates\.com|vijayadiagnostic\.com|'
    r'careerchoicesolution\.com|healthcare-ssc\.in|apssdc\.in|sikkimtourism\.org|'
    r'xylem\.com|evitalrx\.in|prfree\.org|loopia\.com|your-domain\.com|tenetbrandstudio\.com|'
    r'spreehotels\.com|dishastars\.com|techspakes\.com|dialmia\.com|purwell\.com|aktif\.net|'
    r'aahanatours\.com|indigoboutique\.com|sheth-realty\.com|amrapalijewels\.com|cigma\.in|'
    r'bsrcoeblogspot\.com|harvard\.edu|mit\.edu|stanford\.edu|ox\.ac\.uk|cam\.ac\.uk|coventry\.|'
    r'amarujala\.|bhaskar\.com|dainikjagran|jagran\.com|navbharattimes|indiatimes\.|livehindustan|'
    r'hindustantimes|timesofindia|indianexpress|ndtv\.|news18|firstpost|thehindu\.|deccanherald|'
    r'livemint|economictimes|moneycontrol|zeenews|aajtak|abplive|indiatv|indiatoday|oneindia|'
    r'theprint\.|thewire\.|scroll\.in|quora\.com|reddit\.com|medium\.com|github\.com|'
    r'amazon\.|flipkart|snapdeal|meesho|paytm|zomato|swiggy|nykaa|naukri\.|indeed\.|glassdoor|'
    r'internshala|coursera|udemy|edx\.org|byjus|vedantu|unacademy|toppr|doubtnut|dlp\.aakash|'
    r'fiitjee|resonance\.ac|allen\.ac\.in|infosys\.com|tcs\.com|wipro\.com|hcltech|tatamotors|'
    r'sbi\.co\.in|icicibank|hdfcbank|axisbank|licindia|irctc|uidai|epfindia|incometax|'
    r'parivahan|passportindia|csre\.iitb\.ac\.in)',
    re.I,
)

TYPO_WEBMAIL_RE = re.compile(
    r'^(?:gmail\.co|gamil\.com|gmial\.com|gmai\.com|yaho\.com|yhoo\.com|yahoo\.co|roketmail\.com|redifmail\.com|hotmal\.com|outlok\.com)$',
    re.I,
)

STRICT_NON_EDU_RE = re.compile(
    r'(?:\b(?:shoes|almirah|furniture|jewel\w*|motors|autotech|resorts|realty|'
    r'builders|properties|developers|logistics|cargo|packers|movers|textiles|garments|'
    r'apparel|boutique|salon|restaurant|bakery|sweets|traders|exports|imports|'
    r'steels|cements|plastics|betting|affiliates|casino|crypto|forex|trading|astrology|'
    r'shabdkosh|dictionary|translate|gstbilling\w*)\b|'
    r'cellularjail|matrimon\w*\.(?:com|in|org)|\.bank\.in$|tv\.in$|'
    r'(?:aabkaritimes|bastiexpress|madhatv|andamantourism|karnatakatourism|keralatourism))',
    re.I,
)

NON_EDU_BIZ_WORDS_RE = re.compile(
    r'\b(?:travels|tours|tourism|hotel|catering|music)\b',
    re.I,
)

EDU_ROOT_RE = re.compile(
    r'(college|univ|inst|poly|iti|itc|acad|vidya|shiksha|gyan|bharati|gurukul|trust|'
    r'society|samiti|mandal|seva|foundation|school|edu|campus|study|medical|nurs|pharma|'
    r'hospital|dental|ayurved|paramed|agricult|vet|law|eng|mgmt|mba|mca|bca|bed|ded|'
    r'teacher|research|centre|center|krishi|dte|hte|scert|diet)',
    re.I,
)

GENERIC_PORTAL_PATHS_RE = re.compile(
    r'^(?:https?://)?(?:www\.)?(?:scvtup\.in(?:/hi/article/locate-iti)?|'
    r'update\.vppup\.in/newversionapp/profile/view|vppup\.in|'
    r'iti\.ap\.gov\.in|medicaleducation\.gov\.in)/?$',
    re.I,
)

GOV_STATE_MAP = {
    "kar.": "Karnataka", "karnataka.": "Karnataka",
    "mah.": "Maharashtra", "maharashtra.": "Maharashtra",
    "guj.": "Gujarat", "gujarat.": "Gujarat",
    "raj.": "Rajasthan", "rajasthan.": "Rajasthan",
    "bih.": "Bihar", "bihar.": "Bihar",
    "tn.": "Tamil Nadu", "ap.": "Andhra Pradesh",
    "cgg.gov.in": "Telangana", "telangana.": "Telangana",
    "wb.": "West Bengal", "wbtetsd.": "West Bengal",
    "odisha.": "Odisha", "ori.": "Odisha",
    "kerala.": "Kerala", "punjab.": "Punjab",
    "hry.": "Haryana", "haryana.": "Haryana",
    "assam.": "Assam", "up.": "Uttar Pradesh",
    "mp.": "Madhya Pradesh", "cg.": "Chhattisgarh",
    "jharkhand.": "Jharkhand", "uk.": "Uttarakhand",
    "hp.": "Himachal Pradesh", "jk.": "Jammu and Kashmir",
    "del.": "Delhi", "delhi.": "Delhi",
    "goa.": "Goa", "and.": "Andaman and Nicobar Islands",
    "puducherry.": "Puducherry", "chd.": "Chandigarh",
}

DUMMY_MOBS = {
    "9876543210", "9999999999", "8888888888", "7777777777", "6666666666",
    "9123456789", "9000000000", "8000000000", "7000000000", "6000000000",
    "9876598765", "9988776655", "9012345678", "9111111111",
}

STD_2DIGIT = {"11", "22", "33", "44", "80", "40", "20", "79"}

STOP_SHORT = {"of", "and", "the", "for", "in", "at", "to", "by", "on", "with"}
STOP_GEN = STOP_SHORT | {
    "college", "institute", "university", "school", "academy", "centre", "center",
    "society", "trust", "education", "educational", "technical", "technology",
    "engineering", "science", "arts", "commerce", "management", "research", "studies",
    "medical", "nursing", "pharmacy", "polytechnic", "industrial", "training",
    "private", "government", "govt", "iti", "itc", "pvt", "ltd", "degree", "pg", "ug",
    "womens", "women", "girls", "boys", "memorial", "shri", "shree", "sri", "dr",
    "late", "smt", "prof", "campus", "department", "faculty", "national", "indian",
    "state", "central", "regional", "district", "higher", "secondary", "mahavidyalaya",
    "vidyalaya", "sansthan", "shikshan", "prasarak", "mandal", "samiti", "seva",
    "charitable", "foundation", "group", "institutions", "teacher", "bed", "d", "ed",
}

ILLEGAL_XML_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def clean_scalar(v) -> str | None:
    if v is None:
        return None
    s = ILLEGAL_XML_RE.sub(" ", str(v))
    s = re.sub(r"[\r\n\t]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    if not s or s.upper() in ("NULL", "NONE", "NAN", "NA", "N/A", "NOT_PUBLISHED", "-", "--", "NIL"):
        return None
    if s.startswith("="):
        s = s.lstrip("= ")
    return s or None


def clean_college_name(v) -> str | None:
    s = clean_scalar(v)
    if not s:
        return None
    s = re.sub(r"[,;:\-]+$", "", s).strip()
    s = re.sub(r"\s+", " ", s).strip()
    return s or None


def norm_key(s: str | None) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", (s or "").lower())).strip()


def host_of(url: str | None) -> str:
    if not url:
        return ""
    first = re.split(r"[;,\s]+", url.strip())[0]
    h = re.sub(r"^https?://", "", first.lower()).split("/")[0].split("?")[0].split(":")[0]
    h = re.sub(r"^wwww+\.", "", h)
    h = re.sub(r"^www\.", "", h)
    return h.strip(".")


def normalize_website_url(raw_w: str | None) -> str | None:
    s = clean_scalar(raw_w)
    if not s:
        return None
    first = re.split(r"[;,\s]+", s)[0].strip()
    if "@" in first or not re.match(r"^(?:https?://)?[a-z0-9.\-]+\.[a-z]{2,}", first, re.I):
        return None
    if not re.match(r"^https?://", first, re.I):
        first = "https://" + first
    # Fix wwww. typo in host
    m = re.match(r"^(https?://)([^/]+)(.*)$", first, re.I)
    if not m:
        return None
    scheme, host, rest = m.group(1).lower(), m.group(2).lower(), m.group(3)
    host = re.sub(r"^wwww+\.", "www.", host)
    return f"{scheme}{host}{rest}"


def domain_fits_college(domain: str, nm: str, dist: str, st: str) -> bool:
    if not domain:
        return True
    d_low = domain.lower()
    parts = [
        p for p in d_low.split(".")
        if p not in ("www", "ac", "edu", "res", "org", "co", "gov", "nic", "net", "in", "com", "info", "biz", "site", "online", "live", "tech", "io", "uk", "kz", "us")
    ]
    d_core = "".join(parts)
    if not d_core:
        return False
    n_txt, dist_txt, st_txt = norm_key(nm), norm_key(dist), norm_key(st)
    words = [w for w in n_txt.split() if len(w) >= 2 and w not in STOP_SHORT]
    sig_words = [w for w in n_txt.split() if len(w) >= 3 and w not in STOP_GEN]

    # Direct word / 3-char exact word match or 4-char prefix
    for w in sig_words + [x for x in (dist_txt.split() + st_txt.split()) if len(x) >= 4]:
        if len(w) == 3 and w in d_core:
            return True
        if len(w) >= 4 and (w in d_core or d_core in w):
            return True
        if len(w) >= 5 and w[:4] in d_core:
            return True

    # Acronym checks: whole-name + sliding windows of 3..6 words (handles igpbelwandi, scesasaram, dbuglobal, gdcaron, gcbeetan)
    all_toks = [w for w in n_txt.split() if w]
    acr_candidates = {
        "".join(w[0] for w in all_toks),
        "".join(w[0] for w in words),
        "".join(w[0] for w in sig_words),
    }
    for win_len in (3, 4, 5):
        for i in range(max(0, len(words) - win_len + 1)):
            acr_candidates.add("".join(w[0] for w in words[i : i + win_len]))
        for i in range(max(0, len(all_toks) - win_len + 1)):
            acr_candidates.add("".join(w[0] for w in all_toks[i : i + win_len]))
    for ac in acr_candidates:
        if len(ac) >= 3 and ac in d_core:
            return True
        if len(ac) >= 4 and ac[:3] in d_core:
            return True
    # Common 2-letter + city pattern e.g. gdcaron, gcbeetan
    if any(k in n_txt for k in ("government", "govt")) and any(k in d_core for k in ("gdc", "gc", "gpgc", "gmc", "gpoly", "iti", "giti", "diet")):
        return True

    # Ordered subsequence abbreviation check on first host label
    first_lbl = parts[0] if parts else d_core
    if 3 <= len(first_lbl) <= 10:
        it = iter(n_txt.replace(" ", "") + dist_txt.replace(" ", ""))
        if all(ch in it for ch in first_lbl):
            return True
    if len(first_lbl) >= 4:
        it = iter(n_txt.replace(" ", ""))
        if all(ch in it for ch in first_lbl[:4]):
            return True
    return False


def format_indian_landline(tok: str) -> str | None:
    s = clean_scalar(tok)
    if not s:
        return None
    s = s.replace(".", "-")
    digits = re.sub(r"\D", "", s)
    if not digits:
        return None
    if not digits.startswith("0") and len(digits) in (9, 10):
        digits = "0" + digits
    if not digits.startswith("0") or not (9 <= len(digits) <= 12):
        return None
    # Keep existing sane hyphenation if valid 0XX-XXXXXX..
    if re.match(r"^0\d{2,4}-\d{5,8}$", s):
        return s
    # Metro 2-digit STD (011, 022, 033, 044, 080, 040, 020, 079) -> 0XX-XXXXXXXX
    if len(digits) == 11 and digits[1:3] in STD_2DIGIT:
        return f"{digits[:3]}-{digits[3:]}"
    # Tier-2/3 3-digit / 4-digit STD
    if len(digits) == 11:
        return f"{digits[:4]}-{digits[4:]}"
    if len(digits) == 10:
        return f"{digits[:4]}-{digits[4:]}"
    if len(digits) == 12:
        return f"{digits[:5]}-{digits[5:]}"
    return None


def parse_mobiles_strict(raw_mob: str | None) -> tuple[list[str], list[str]]:
    """Returns (valid_10digit_mobiles, rejected_or_std_disguised_tokens)."""
    if not raw_mob:
        return [], []
    good, bad = [], []
    for part in re.split(r"[;,\s/|]+", str(raw_mob)):
        p = clean_scalar(part)
        if not p:
            continue
        p = re.sub(r"\.0+$", "", p)
        d = re.sub(r"\D", "", p)
        if d.startswith("0091") and len(d) == 14:
            d = d[4:]
        elif d.startswith("91") and len(d) == 12:
            d = d[2:]
        elif d.startswith("0") and len(d) == 11 and d[1] in "6789":
            d = d[1:]

        # Reject disguised +91 + 0xx metro/city landline (e.g., 9101120861, 9102226602, 9108026311)
        if re.match(r"^910(?:11|22|33|44|80|40|20|79|141|522|172|484|422|712|755|612|674)\d{4,6}$", d):
            bad.append(f"DISGUISED_910_STD:{d}")
            continue
        if d in DUMMY_MOBS or re.search(r"(\d)\1{5,}", d):
            bad.append(f"DUMMY_OR_REP:{d}")
            continue
        if is_valid_dot_cellular(d):
            if d not in good:
                good.append(d)
        else:
            bad.append(f"BAD_MOB:{p}")
    return good, bad


def parse_landlines_strict(raw_ll: str | None) -> list[str]:
    if not raw_ll:
        return []
    out = []
    for part in re.split(r"[;,\s/|]+", str(raw_ll)):
        p = clean_scalar(part)
        if not p:
            continue
        fmt = format_indian_landline(p)
        if fmt and fmt not in out:
            out.append(fmt)
    return out


def clean_leadership_pairs(raw_desig: str | None, raw_name: str | None) -> tuple[str | None, str | None]:
    """Extracts cleanest single (Decision_Maker_Name, Decision_Maker_Designation), never NOT_PUBLISHED/NULL."""
    names = []
    if raw_name:
        for t in re.split(r"[;|]+", str(raw_name)):
            c = clean_scalar(t)
            if not c:
                continue
            if re.search(r"(^home page|^close menu|copyright|privacy policy|read more|click here)", c, re.I):
                continue
            c = re.sub(r"\s+\b(about|contact|home|menu|login)\b\s*$", "", c, flags=re.I).strip()
            if len(c) >= 3 and len(c) <= 75 and not re.search(r"(http|@|\d{4,})", c, re.I):
                names.append(c)

    desigs = []
    if raw_desig:
        for t in re.split(r"[;|]+", str(raw_desig)):
            c = clean_scalar(t)
            if c and len(c) <= 80:
                desigs.append(c)

    dm_name = names[0] if names else None
    dm_desig = None
    # Pick best non-generic designation if present, else first clean designation
    for d in desigs:
        if d.lower() not in ("office / contact", "contact", "office"):
            dm_desig = d
            break
    if not dm_desig and desigs:
        dm_desig = desigs[0]
    return dm_name, dm_desig


def extract_email_tokens(raw_em: str | None) -> list[str]:
    if not raw_em:
        return []
    out = []
    for tok in re.split(r"[,;\s]+", str(raw_em).lower()):
        e = tok.strip()
        if not e or e in ("null", "none", "not_published"):
            continue
        if not re.match(r"^[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}$", e):
            continue
        local, dom = e.split("@", 1)
        if re.match(r"^\d{6,}$", local):
            continue
        if any(b in e for b in ("noreply", "no-reply", "donotreply", "example.com", "yourdomain", "test@")):
            continue
        if e not in out:
            out.append(e)
    return out


def parse_existing_status_map(raw_ecs: str | None) -> dict[str, str]:
    mp = {}
    if not raw_ecs:
        return mp
    for m in re.finditer(r"([a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,})\s*(\[[^\]]+\])", str(raw_ecs).lower()):
        mp[m.group(1)] = m.group(2)
    return mp


def check_gov_state_mismatch(dom_or_em: str, state: str) -> bool:
    low = dom_or_em.lower()
    if "@" in low:
        low = low.split("@", 1)[1]
    if not low.endswith(("gov.in", "nic.in")):
        return False
    for k, exp_st in GOV_STATE_MAP.items():
        if exp_st != state:
            if low.endswith("." + k + "gov.in") or low.endswith("." + k + "nic.in") or low == k + "gov.in" or k in low:
                # Extra safety: only trigger if '.gov.in' or '.nic.in' with explicit state code match
                if re.search(rf"(?:^|\.|-){re.escape(k.rstrip('.'))}(?:\.|$)", low):
                    return True
    return False


def run_phase1() -> dict:
    t0 = time.time()
    conn = sqlite3.connect(f"file:{SRC_DB}?mode=ro", uri=True)
    raw_rows = conn.execute('''
        SELECT "College ID", "AISHE Code", "Name", "State", "District", "Location", "Website",
               "College Types", "Emails", "Verified Emails", "Email Check Status",
               "Standalone Type", "Management", "Leadership_Designation", "Leadership_Name",
               "Leadership_Mobile", "Leadership_Landline", "Leadership_Email",
               "Verification_Source_URL"
        FROM colleges_master
    ''').fetchall()
    conn.close()

    q_logs = []
    records = []

    # Step 1: Canonicalize basic fields, drop Coventry foreign row
    for r in raw_rows:
        (cid, aishe, nm, st, dist, loc, web, ct, ems, vems, ecs,
         stp, mgmt, ldes, lnm, lmob, lll, lem, vurl) = r
        st_clean = CANONICAL_STATES.get((st or "").strip().lower())
        if not st_clean:
            q_logs.append((cid, aishe or "", nm or "", str(st or ""), "FOREIGN_OR_NON_INDIAN_STATE", f"State={st!r} excluded"))
            continue

        nm_c = clean_college_name(nm)
        dist_c = clean_college_name(dist)
        loc_c = clean_scalar(loc)
        ct_c = clean_scalar(ct)
        stp_c = clean_scalar(stp)
        mgmt_c = clean_scalar(mgmt)
        web_c = normalize_website_url(web)
        aishe_c = clean_scalar(aishe)
        vurl_c = normalize_website_url(vurl) if vurl else None

        mobs, bad_mobs = parse_mobiles_strict(mob_raw := lmob)
        if bad_mobs:
            q_logs.append((cid, aishe_c or "", nm_c or "", st_clean, "INVALID_OR_910STD_MOBILE_STRIPPED", "; ".join(bad_mobs)))
        lls = parse_landlines_strict(lll)
        dm_name, dm_desig = clean_leadership_pairs(ldes, lnm)

        status_mp = parse_existing_status_map(ecs)
        raw_ems = extract_email_tokens(ems)
        ve_ems = extract_email_tokens(vems)
        lem_ems = extract_email_tokens(lem)

        # Union all clean candidate emails preserving original trust tier metadata
        all_ems = []
        for e in ve_ems + lem_ems + raw_ems:
            if e not in all_ems:
                all_ems.append(e)

        records.append({
            "cid": int(cid),
            "aishe": aishe_c,
            "name": nm_c,
            "state": st_clean,
            "district": dist_c,
            "location": loc_c,
            "college_types": ct_c,
            "standalone_type": stp_c,
            "management": mgmt_c,
            "website": web_c,
            "all_ems": all_ems,
            "ve_set": set(ve_ems),
            "lem_set": set(lem_ems),
            "status_mp": status_mp,
            "mobs": mobs,
            "lls": lls,
            "dm_name": dm_name,
            "dm_desig": dm_desig,
            "vurl": vurl_c,
            "audit_notes": [],
        })

    # Step 2: Build legitimate domain ownership index BEFORE stripping swaps
    domain_owners = defaultdict(list)
    for rec in records:
        h = host_of(rec["website"])
        if h and not AGG_OR_BAD_DOM_RE.search(h) and not STRICT_NON_EDU_RE.search(h) and not NON_EDU_BIZ_WORDS_RE.search(h):
            if domain_fits_college(h, rec["name"], rec["district"], rec["state"]):
                domain_owners[h].append(rec)

    # Known university constituent parent portals that legit child colleges share
    CONSTITUENT_KEYWORDS = ("agricultural", "agriculture", "horticult", "veterinary", "university college", "constituent", "campus", "gf ", "gfgc", "govt. first grade", "government first grade", "government college", "govt college", "govt. college", "govt degree", "government degree", "iti", "diet", "polytechnic", "nift", "icar", "csir", "cipet")

    # Step 3: Clean Websites (aggregators, commercial, gov-state-mismatch, foreign, swapped ac.in/edu.in, generic portals)
    bad_web_domains_global = set()
    stripped_web_cnt = 0
    for rec in records:
        w = rec["website"]
        if not w:
            continue
        h = host_of(w)
        reason = None
        if AGG_OR_BAD_DOM_RE.search(w) or AGG_OR_BAD_DOM_RE.search(h):
            reason = "AGGREGATOR_SOCIAL_BLOG_OR_COMMERCIAL_DOMAIN"
        elif GENERIC_PORTAL_PATHS_RE.match(w):
            reason = "GENERIC_MULTI_COLLEGE_PORTAL_URL"
        elif check_gov_state_mismatch(h, rec["state"]):
            reason = "GOV_NIC_STATE_MISMATCH"
        elif STRICT_NON_EDU_RE.search(h):
            reason = "COMMERCIAL_NON_EDU_DOMAIN"
        elif NON_EDU_BIZ_WORDS_RE.search(h) and not any(k in norm_key(rec["name"]) for k in ("hotel", "catering", "tourism", "travel", "music", "sangeet", "dance", "fine arts")):
            reason = "COMMERCIAL_NON_EDU_DOMAIN"
        elif re.search(r"stanford|harvard", h, re.I) and "stanford" not in norm_key(rec["name"]) and "harvard" not in norm_key(rec["name"]):
            reason = "FOREIGN_UNIV_DOMAIN"
        else:
            fits = domain_fits_college(h, rec["name"], rec["district"], rec["state"])
            is_iti_only = bool(re.search(r'\b(?:iti|itc|industrial training)\b', rec["name"], re.I) and "polytechnic" not in rec["name"].lower())
            if is_iti_only and h.endswith((".ac.in", ".edu.in", ".edu")) and not re.search(r'(?:iti|itc|vppup|scvt|ncvt|skill|train)', h):
                reason = "ITI_HIJACKED_UNIVERSITY_OR_ENGG_DOMAIN"
            elif re.search(r'(?:^|\.)bits-pilani\.ac\.in$', h) and not re.search(r'\b(?:bits|birla)\b', norm_key(rec["name"])):
                reason = "WRONG_INSTITUTION_DOMAIN_SWAP"
            elif not fits and not h.endswith(("gov.in", "nic.in")):
                # Check if commercial non-ac/edu with zero edu root word OR non-Indian ccTLD / bad path
                if re.search(r"/(?:en-us|commodity|meaning-of-|detail\.php)", w, re.I) or h.endswith((".au", ".de", ".kz", ".cn", ".pk", ".uk")):
                    reason = "FOREIGN_OR_NON_COLLEGE_URL"
                elif not h.endswith((".ac.in", ".edu.in", ".edu", ".res.in", ".ernet.in")) and not EDU_ROOT_RE.search(h):
                    reason = "UNRELATED_COMMERCIAL_DOMAIN"
                elif h.endswith((".ac.in", ".edu.in", ".edu", ".res.in")) and h in domain_owners:
                    own_recs = domain_owners[h]
                    same_state = any(o["state"] == rec["state"] for o in own_recs)
                    is_univ_row = bool(rec["aishe"] and rec["aishe"].startswith("U-"))
                    is_constituent = any(ck in norm_key(rec["name"]) for ck in CONSTITUENT_KEYWORDS)
                    if is_univ_row or (not same_state) or (not is_constituent):
                        reason = "WRONG_INSTITUTION_DOMAIN_SWAP"

        if reason:
            stripped_web_cnt += 1
            rec["audit_notes"].append(f"WEB_STRIPPED:{reason}")
            q_logs.append((rec["cid"], rec["aishe"] or "", rec["name"], rec["state"], f"WEBSITE_STRIPPED_{reason}", w))
            bad_web_domains_global.add((rec["cid"], h))
            if rec["vurl"] and host_of(rec["vurl"]) == h:
                rec["vurl"] = None
            rec["website"] = None

    # Step 4: Clean Emails (wrong domain, commercial, student rolls, state mismatch, shared free-webmail & shared parent spam)
    # Track occurrences across all colleges for cross-college shared email detection
    free_occ = defaultdict(list)
    inst_occ = defaultdict(list)

    for rec in records:
        kept = []
        rec_bad_hosts = {bh for (bcid, bh) in bad_web_domains_global if bcid == rec["cid"]}
        rec_wh = host_of(rec["website"])
        for e in rec["all_ems"]:
            dom = e.split("@", 1)[1]
            reason = None
            if TYPO_WEBMAIL_RE.match(dom):
                reason = "TYPO_WEBMAIL_DOMAIN"
            elif AGG_OR_BAD_DOM_RE.search(dom) and dom not in FREE_WEBMAILS:
                reason = "COMMERCIAL_OR_BAD_EMAIL_DOMAIN"
            elif dom in rec_bad_hosts:
                reason = "FROM_STRIPPED_MISMATCH_DOMAIN"
            elif check_gov_state_mismatch(e, rec["state"]):
                reason = "GOV_NIC_EMAIL_STATE_MISMATCH"
            elif STRICT_NON_EDU_RE.search(dom) or STRICT_NON_EDU_RE.search(e.split("@", 1)[0]):
                reason = "COMMERCIAL_NON_EDU_EMAIL"
            elif (NON_EDU_BIZ_WORDS_RE.search(dom) or (NON_EDU_BIZ_WORDS_RE.search(e.split("@", 1)[0]) and dom in FREE_WEBMAILS)):
                if not any(k in norm_key(rec["name"]) for k in ("hotel", "catering", "tourism", "travel", "music", "sangeet", "dance", "fine arts")):
                    reason = "COMMERCIAL_NON_EDU_EMAIL"
            elif re.search(r'\b(?:iti|itc|industrial training)\b', rec["name"], re.I) and "polytechnic" not in rec["name"].lower() and dom.endswith((".ac.in", ".edu.in", ".edu")) and not re.search(r'(?:iti|itc|vppup|scvt|ncvt|skill|train)', dom):
                reason = "ITI_HIJACKED_UNIVERSITY_OR_ENGG_EMAIL"
            elif dom in domain_owners and not (rec["aishe"] and rec["aishe"].startswith("U-")) and "university" not in norm_key(rec["name"]) and "vishwavidyalaya" not in norm_key(rec["name"]):
                # Strip external University / IIT / NIT / IIIT / BITS email if wrong state OR college already has its own distinct website and fails name match
                univ_owners = [o for o in domain_owners[dom] if (o["aishe"] and o["aishe"].startswith("U-")) or re.search(r'\b(?:university|vishwavidyalaya|indian institute of|national institute of|bits)\b', o["name"], re.I)]
                if univ_owners and (not rec_wh or (dom not in rec_wh and rec_wh not in dom)):
                    same_st_u = any(o["state"] == rec["state"] for o in univ_owners)
                    if (not same_st_u and not domain_fits_college(dom, rec["name"], rec["district"], "")) or (rec_wh and not domain_fits_college(dom, rec["name"], "", "")):
                        reason = "EXTERNAL_UNIVERSITY_EMAIL_HIJACK"
            if not reason and dom not in FREE_WEBMAILS and not dom.endswith(("gov.in", "nic.in", "res.in")) and not domain_fits_college(dom, rec["name"], rec["district"], rec["state"]):
                if not rec_wh or (dom not in rec_wh and rec_wh not in dom):
                    if not dom.endswith((".ac.in", ".edu.in", ".edu")) and not EDU_ROOT_RE.search(dom):
                        reason = "UNRELATED_COMMERCIAL_EMAIL_DOMAIN"
                    elif dom.endswith((".ac.in", ".edu.in", ".edu")) and dom in domain_owners:
                        same_st = any(o["state"] == rec["state"] for o in domain_owners[dom])
                        is_const = any(ck in norm_key(rec["name"]) for ck in CONSTITUENT_KEYWORDS)
                        if (rec["aishe"] and rec["aishe"].startswith("U-")) or (not same_st) or (not is_const):
                            reason = "WRONG_INSTITUTION_EMAIL_SWAP"
            # Explicit city/territory mismatch e.g. 'daman' (word boundary, never 'andaman') inside email when state != Daman & Diu
            if not reason and re.search(r"(?:^|[^a-z]|gp|tpo)daman(?:[^a-z]|$)", e.split("@")[0]) and "andaman" not in e.split("@")[0] and "Daman" not in rec["state"]:
                reason = "EXPLICIT_GEO_TOKEN_MISMATCH"

            if reason:
                q_logs.append((rec["cid"], rec["aishe"] or "", rec["name"], rec["state"], f"EMAIL_STRIPPED_{reason}", e))
                rec["audit_notes"].append(f"EM_STRIPPED:{reason}")
            else:
                kept.append(e)
                if dom in FREE_WEBMAILS:
                    free_occ[e].append(rec)
                else:
                    inst_occ[e].append(rec)
        rec["all_ems"] = kept

    # Step 4b: Cross-college shared free-webmail & shared non-constituent institutional email spam pruning
    strip_pairs = set()  # (cid, email)
    for e, rlist in free_occ.items():
        if len(rlist) <= 1:
            continue
        # Only intervene if shared across >=2 distinct districts OR >=2 distinct states OR >=4 colleges
        n_dists = len({norm_key(x["district"]) for x in rlist if x["district"]})
        n_states = len({x["state"] for x in rlist})
        if n_states >= 2 or n_dists >= 2 or len(rlist) >= 4:
            # Score affinity between localpart of free webmail & college name/district/state
            local = re.sub(r"[^a-z0-9]", "", e.split("@", 1)[0])
            scored = []
            for x in rlist:
                sc = 0
                for w in norm_key(x["name"]).split():
                    if len(w) >= 4 and w not in STOP_GEN and w in local:
                        sc += 3
                if x["district"] and len(norm_key(x["district"])) >= 4 and norm_key(x["district"]).split()[0] in local:
                    sc += 5
                if norm_key(x["state"]).split()[0] in local:
                    sc += 4
                scored.append((sc, x))
            max_sc = max(s for s, _ in scored)
            for sc, x in scored:
                # Keep ONLY best-scoring owner(s) if max_sc > 0; if 0 affinity across >=3 colleges or >1 state, keep NONE if ambiguous multi-state
                if max_sc > 0 and sc < max_sc:
                    strip_pairs.add((x["cid"], e, "SHARED_FREE_WEBMAIL_CROSS_CONTAMINATION"))
                elif max_sc == 0 and n_states >= 2:
                    strip_pairs.add((x["cid"], e, "AMBIGUOUS_MULTI_STATE_FREE_WEBMAIL"))

    for e, rlist in inst_occ.items():
        if len(rlist) < 4:
            continue
        dom = e.split("@", 1)[1]
        n_states = len({x["state"] for x in rlist})
        # If generic/parent university email (e.g. mcu.ac.in, nobleuniversity.ac.in, vidya-india.org, cpas.ac.in) stamped onto >=4 colleges
        # Keep ONLY on colleges whose own name/website actually matches that domain!
        for x in rlist:
            wh = host_of(x["website"])
            name_match = domain_fits_college(dom, x["name"], x["district"], x["state"])
            web_match = bool(wh and (dom in wh or wh in dom))
            if (not name_match and not web_match) or (n_states >= 3 and not name_match):
                strip_pairs.add((x["cid"], e, "SHARED_PARENT_OR_SCRAPED_SPAM_EMAIL"))

    if strip_pairs:
        by_cid_strip = defaultdict(dict)
        for cid, e, rsn in strip_pairs:
            by_cid_strip[cid][e] = rsn
        for rec in records:
            if rec["cid"] in by_cid_strip:
                bad_map = by_cid_strip[rec["cid"]]
                new_ems = []
                for e in rec["all_ems"]:
                    if e in bad_map:
                        q_logs.append((rec["cid"], rec["aishe"] or "", rec["name"], rec["state"], bad_map[e], e))
                        rec["audit_notes"].append("SHARED_EM_STRIPPED")
                    else:
                        new_ems.append(e)
                rec["all_ems"] = new_ems

    # Step 5: Deduplicate overlapping AISHE-NULL rows into canonical AISHE institutions in same State
    aishe_index = defaultdict(list)
    for rec in records:
        if rec["aishe"]:
            aishe_index[rec["state"]].append(rec)

    def core_tokens(s: str) -> set[str]:
        return {w for w in norm_key(s).split() if len(w) >= 2 and w not in STOP_SHORT}

    retired_cids = set()
    for rec in records:
        if rec["aishe"]:
            continue
        nn = norm_key(rec["name"])
        wh = host_of(rec["website"])
        toks = core_tokens(rec["name"])
        sig = {w for w in toks if w not in STOP_GEN}
        target = None
        for cand in aishe_index.get(rec["state"], []):
            cn = norm_key(cand["name"])
            ch = host_of(cand["website"])
            if cn == nn:
                target = cand
                break
            if wh and ch and wh == ch and (len(sig & core_tokens(cand["name"])) >= 2 or cn.startswith(nn) or nn.startswith(cn)):
                target = cand
                break
        if target:
            # Merge clean non-duplicate emails/mobiles/landlines/website/DM into canonical AISHE record
            if not target["website"] and rec["website"]:
                target["website"] = rec["website"]
            for e in rec["all_ems"]:
                if e not in target["all_ems"]:
                    target["all_ems"].append(e)
                    if e in rec["ve_set"]:
                        target["ve_set"].add(e)
                    target["status_mp"].update(rec["status_mp"])
            for m in rec["mobs"]:
                if m not in target["mobs"]:
                    target["mobs"].append(m)
            for l in rec["lls"]:
                if l not in target["lls"]:
                    target["lls"].append(l)
            if not target["dm_name"] and rec["dm_name"]:
                target["dm_name"] = rec["dm_name"]
            if not target["dm_desig"] and rec["dm_desig"]:
                target["dm_desig"] = rec["dm_desig"]
            retired_cids.add(rec["cid"])
            q_logs.append((rec["cid"], "", rec["name"], rec["state"], "DUPLICATE_NO_AISHE_MERGED", f"Merged into CID={target['cid']} ({target['aishe']})"))

    # Also merge VR Siddhartha exact duplicate 71836 & 71864 (both AISHE NULL in Vijayawada) -> merge 71836 into 71864 (or keep full name Velagapudi Ramakrishna Siddhartha Engineering College)
    by_cid = {r["cid"]: r for r in records if r["cid"] not in retired_cids}
    if 71836 in by_cid and 71864 in by_cid:
        r_src, r_dst = by_cid[71836], by_cid[71864]
        for m in r_src["mobs"]:
            if m not in r_dst["mobs"]: r_dst["mobs"].append(m)
        for e in r_src["all_ems"]:
            if e not in r_dst["all_ems"]: r_dst["all_ems"].append(e)
        r_dst["status_mp"].update(r_src["status_mp"])
        retired_cids.add(71836)
        q_logs.append((71836, "", r_src["name"], r_src["state"], "DUPLICATE_NO_AISHE_MERGED", "Merged into CID=71864 (Velagapudi Ramakrishna Siddhartha Engineering College)"))

    final_records = [r for r in records if r["cid"] not in retired_cids]

    # Save into ENT_DB + populate SMTP_CACHE_DB with already-known hard deliverable/bounce verdicts from dec01
    if os.path.exists(ENT_DB):
        os.remove(ENT_DB)
    econn = sqlite3.connect(ENT_DB)
    econn.execute('''
        CREATE TABLE colleges_clean (
            college_id INTEGER PRIMARY KEY,
            aishe_code TEXT,
            college_name TEXT,
            state TEXT,
            district TEXT,
            location_type TEXT,
            college_types TEXT,
            standalone_type TEXT,
            management TEXT,
            official_website TEXT,
            candidate_emails_json TEXT,
            mobiles_json TEXT,
            landlines_json TEXT,
            dm_name TEXT,
            dm_desig TEXT,
            lem_json TEXT,
            verification_source_url TEXT,
            audit_notes TEXT
        )
    ''')
    econn.execute('''
        CREATE TABLE quarantine_log (
            college_id INTEGER,
            aishe_code TEXT,
            college_name TEXT,
            state TEXT,
            issue_type TEXT,
            detail TEXT
        )
    ''')
    econn.executemany(
        "INSERT INTO colleges_clean VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [
            (
                r["cid"], r["aishe"], r["name"], r["state"], r["district"], r["location"],
                r["college_types"], r["standalone_type"], r["management"], r["website"],
                json.dumps(r["all_ems"]), json.dumps(r["mobs"]), json.dumps(r["lls"]),
                r["dm_name"], r["dm_desig"], json.dumps(sorted(r["lem_set"])),
                r["vurl"], "; ".join(sorted(set(r["audit_notes"]))) or None,
            )
            for r in final_records
        ],
    )
    econn.executemany("INSERT INTO quarantine_log VALUES (?,?,?,?,?,?)", q_logs)
    econn.commit()
    econn.close()

    # Initialize SMTP_CACHE_DB with fresh-verified dec01 verdicts (strictly valid/catch_all or confirmed bounce/no_mx)
    cconn = sqlite3.connect(SMTP_CACHE_DB)
    cconn.execute('''
        CREATE TABLE IF NOT EXISTS smtp_cache (
            email TEXT PRIMARY KEY,
            code TEXT,
            tag TEXT
        )
    ''')
    known_seed = {}
    need_live = set()
    for r in final_records:
        mp = r["status_mp"]
        for e in r["all_ems"]:
            tag = mp.get(e, "")
            if tag in ("[hard: deliverable, soft: valid]", "[hard: deliverable, soft: catch_all]"):
                known_seed[e] = ("DELIVERABLE" if "soft: valid" in tag else "CATCH_ALL", tag)
            elif tag in ("[hard: undeliverable, soft: invalid]", "[hard: undeliverable, no_mx]"):
                known_seed[e] = ("BOUNCE" if "invalid" in tag else "NO_MX", tag)
            else:
                need_live.add(e)

    # Do not overwrite already live-checked entries inside smtp_cache_dec02.db if re-running
    existing_cached = {row[0] for row in cconn.execute("SELECT email FROM smtp_cache").fetchall()}
    to_seed = [(e, v[0], v[1]) for e, v in known_seed.items() if e not in existing_cached]
    if to_seed:
        cconn.executemany("INSERT OR IGNORE INTO smtp_cache VALUES (?,?,?)", to_seed)
        cconn.commit()
    all_cached_now = {row[0] for row in cconn.execute("SELECT email FROM smtp_cache").fetchall()}
    cconn.close()

    remaining_to_probe = need_live - all_cached_now
    print("=" * 75)
    print(f"PHASE 1 COMPLETE in {time.time() - t0:.1f}s")
    print(f"  Input rows: {len(raw_rows):,} -> Clean Indian entities: {len(final_records):,} (Quarantined/Retired: {len(raw_rows) - len(final_records):,})")
    print(f"  Websites stripped: {stripped_web_cnt:,} | Quarantine Audit entries: {len(q_logs):,}")
    print(f"  Distinct States: {len({r['state'] for r in final_records})} (Must be 36)")
    print(f"  Total candidate clean emails across DB: {len(known_seed) + len(need_live):,}")
    print(f"    Already confirmed dec01 live SMTP/Bounce: {len(known_seed):,}")
    print(f"    Need live DNS MX + Rust Reacher SMTP probe: {len(remaining_to_probe):,}")
    print("=" * 75)
    return {"final_count": len(final_records), "remaining_probe": len(remaining_to_probe)}


def probe_one_smtp(email: str) -> tuple[str, str, str]:
    try:
        proc = subprocess.run(
            [REACHER_BIN],
            input=f"{email}\n",
            text=True,
            capture_output=True,
            timeout=7.5,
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


def run_phase2(max_workers: int = 75):
    """Live DNS MX + Rust Reacher SMTP confirmation across all unconfirmed/legacy/risky emails."""
    econn = sqlite3.connect(f"file:{ENT_DB}?mode=ro", uri=True)
    all_ems = set()
    for (em_json,) in econn.execute("SELECT candidate_emails_json FROM colleges_clean").fetchall():
        for e in json.loads(em_json):
            all_ems.add(e)
    econn.close()

    cconn = sqlite3.connect(SMTP_CACHE_DB)
    cached = {r[0]: (r[1], r[2]) for r in cconn.execute("SELECT email, code, tag FROM smtp_cache").fetchall()}
    # Probe all candidate emails not yet confirmed in cache (or only probe non-TIMEOUT? First pass skip already cached!)
    queue = sorted([e for e in all_ems if e not in cached])
    print(f"[PHASE 2] Total unique candidate emails={len(all_ems):,} | Cached={len(cached):,} | Queue={len(queue):,}")
    if not queue:
        cconn.close()
        return

    doms = list({e.split("@", 1)[1] for e in queue})
    dead_doms = set()
    print(f"[PHASE 2] Checking DNS MX across {len(doms):,} unique domains...")
    with ThreadPoolExecutor(max_workers=60) as ex:
        for f in as_completed([ex.submit(check_domain_mx, d) for d in doms]):
            d, ok = f.result()
            if not ok:
                dead_doms.add(d)

    no_mx_rows = [(e, "NO_MX", "[hard: undeliverable, no_mx]") for e in queue if e.split("@", 1)[1] in dead_doms]
    if no_mx_rows:
        cconn.executemany("INSERT OR REPLACE INTO smtp_cache VALUES (?,?,?)", no_mx_rows)
        cconn.commit()

    smtp_queue = [e for e in queue if e.split("@", 1)[1] not in dead_doms]
    print(f"[PHASE 2] DNS No-MX={len(dead_doms):,} domains ({len(no_mx_rows):,} emails) | Probing {len(smtp_queue):,} live SMTP targets ({max_workers} workers)...")

    t0 = time.time()
    batch = []
    counts = Counter()
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        futs = [ex.submit(probe_one_smtp, e) for e in smtp_queue]
        for idx, f in enumerate(as_completed(futs), 1):
            em, code, tag = f.result()
            batch.append((em, code, tag))
            counts[code] += 1
            if len(batch) >= 300:
                cconn.executemany("INSERT OR REPLACE INTO smtp_cache VALUES (?,?,?)", batch)
                cconn.commit()
                batch.clear()
            if idx % 2000 == 0 or idx == len(smtp_queue):
                rate = idx / max(0.1, time.time() - t0)
                print(f"  ... {idx:,}/{len(smtp_queue):,} ({rate:.1f}/s) | D={counts['DELIVERABLE']:,} CA={counts['CATCH_ALL']:,} B={counts['BOUNCE']:,} T={counts['TIMEOUT']:,}")
    if batch:
        cconn.executemany("INSERT OR REPLACE INTO smtp_cache VALUES (?,?,?)", batch)
        cconn.commit()
    cconn.close()
    print(f"[PHASE 2 DONE] Live SMTP finished in {time.time() - t0:.1f}s: {dict(counts)}")


ROLE_PRIORITY_ORDER = [
    ("tpo@", "tpo.", "placement@", "placements@", "placementcell@", "tnp@", "career@", "careers@"),
    ("principal@", "principal.", "director@", "director.", "vc@", "vicechancellor@", "dean@", "registrar@"),
    ("info@", "contact@", "office@", "admin@", "enquiry@", "admissions@", "admission@", "helpdesk@"),
]


def email_priority_key(email: str, tag: str, lem_set: set[str]) -> tuple:
    # 0 = strictly [hard: deliverable, soft: valid], 1 = catch_all
    is_ca = 0 if "soft: valid" in tag else 1
    is_lem = 0 if email in lem_set else 1
    lp = email.split("@", 1)[0]
    role_rank = 3
    for idx, grp in enumerate(ROLE_PRIORITY_ORDER):
        if any(email.startswith(p) or lp == p.rstrip("@.") for p in grp):
            role_rank = idx
            break
    is_inst = 0 if email.split("@", 1)[1] not in FREE_WEBMAILS else 1
    return (is_ca, role_rank, is_lem, is_inst, email)


def write_sheet_text_cols(ws, df: pd.DataFrame, text_col_names: list[str]):
    col_indices = [df.columns.get_loc(c) + 1 for c in text_col_names if c in df.columns]
    for ci in col_indices:
        for r_i in range(2, len(df) + 2):
            ws.cell(row=r_i, column=ci).number_format = "@"


def run_phase3():
    """Assembles CRM-ready scalar rows, applies canonical sort, and exports Workbooks + CSVs."""
    t0 = time.time()
    econn = sqlite3.connect(f"file:{ENT_DB}?mode=ro", uri=True)
    clean_rows = econn.execute('''
        SELECT college_id, aishe_code, college_name, state, district, location_type,
               college_types, standalone_type, management, official_website,
               candidate_emails_json, mobiles_json, landlines_json,
               dm_name, dm_desig, lem_json, verification_source_url, audit_notes
        FROM colleges_clean
    ''').fetchall()
    q_rows = econn.execute('''
        SELECT college_id, aishe_code, college_name, state, issue_type, detail
        FROM quarantine_log
        ORDER BY state, college_name, college_id
    ''').fetchall()
    econn.close()

    cconn = sqlite3.connect(f"file:{SMTP_CACHE_DB}?mode=ro", uri=True)
    smtp_map = {r[0]: (r[1], r[2]) for r in cconn.execute("SELECT email, code, tag FROM smtp_cache").fetchall()}
    cconn.close()

    master_recs = []
    q_extra = []

    for r in clean_rows:
        (cid, aishe, nm, st, dist, loc, ct, stp, mgmt, web,
         em_json, mob_json, ll_json, dm_name, dm_desig, lem_json, vurl, notes_s) = r
        cand_ems = json.loads(em_json)
        mobs = json.loads(mob_json)
        lls = json.loads(ll_json)
        lem_set = set(json.loads(lem_json))

        deliverable_ems = []
        notes = [notes_s] if notes_s else []
        bounced_cnt = 0
        for e in cand_ems:
            code, tag = smtp_map.get(e, ("TIMEOUT", "[unverified]"))
            if code in ("DELIVERABLE", "CATCH_ALL"):
                deliverable_ems.append((e, tag))
            elif code in ("BOUNCE", "NO_MX"):
                bounced_cnt += 1
                q_extra.append((cid, aishe or "", nm, st, f"EMAIL_QUARANTINED_{code}", e))

        if bounced_cnt:
            notes.append(f"BOUNCED_EMAILS_REMOVED:{bounced_cnt}")

        deliverable_ems.sort(key=lambda pair: email_priority_key(pair[0], pair[1], lem_set))
        primary_em = deliverable_ems[0][0] if deliverable_ems else None
        primary_tag = deliverable_ems[0][1] if deliverable_ems else None
        secondary_ems = ", ".join(e for e, _ in deliverable_ems[1:]) if len(deliverable_ems) > 1 else None

        primary_mob = mobs[0] if mobs else None
        alt_mobs = ", ".join(mobs[1:]) if len(mobs) > 1 else None
        official_ll = lls[0] if lls else None

        # Match DM email strictly from verified deliverable emails if available
        dm_em = None
        for e, _ in deliverable_ems:
            if e in lem_set:
                dm_em = e
                break
        if not dm_em and primary_em and dm_desig:
            dm_em = primary_em

        # CRM Outreach Tier
        has_em = primary_em is not None
        has_mob = primary_mob is not None
        if has_em and has_mob:
            tier = "Tier_1_Dual_Channel_Mobile_And_Email"
        elif has_em:
            tier = "Tier_2_Verified_Email_Deliverable"
        elif has_mob:
            tier = "Tier_3_Direct_Cellular_Only"
        elif official_ll or web:
            tier = "Tier_4_Landline_or_Website_Only"
        else:
            tier = "Tier_5_Directory_No_Contact"

        audit_status = "CRM_READY_VERIFIED" if (has_em or has_mob) else ("DIRECTORY_ONLY_CLEAN" if not notes else "DIRECTORY_REMEDIATED")
        if (has_em or has_mob) and notes:
            audit_status = "CRM_READY_REMEDIATED"

        master_recs.append({
            "College_ID": str(cid),
            "AISHE_Code": aishe,
            "College_Name": nm,
            "State": st,
            "District": dist,
            "Location_Type": loc,
            "College_Types": ct,
            "Standalone_Type": stp,
            "Management": mgmt,
            "Official_Website": web,
            "Primary_Verified_Email": primary_em,
            "Primary_Email_Status": primary_tag,
            "Secondary_Verified_Emails": secondary_ems,
            "Total_Verified_Emails": len(deliverable_ems),
            "Primary_Mobile": primary_mob,
            "Alternate_Mobiles": alt_mobs,
            "Official_Landline": official_ll,
            "Decision_Maker_Name": dm_name,
            "Decision_Maker_Designation": dm_desig,
            "Decision_Maker_Email": dm_em,
            "Verification_Source_URL": vurl,
            "CRM_Outreach_Tier": tier,
            "Data_Quality_Audit_Status": audit_status,
        })

    # Canonical Enterprise Sort: State (A->Z), District (A->Z, nulls last), College_Name (A->Z), College_ID (int asc)
    master_recs.sort(key=lambda x: (
        x["State"].lower(),
        (x["District"] or "~").lower(),
        x["College_Name"].lower(),
        int(x["College_ID"]),
    ))

    df_master = pd.DataFrame(master_recs)
    df_outreach = df_master[
        df_master["Primary_Verified_Email"].notna() | df_master["Primary_Mobile"].notna()
    ].copy()
    df_dual = df_master[
        df_master["Primary_Verified_Email"].notna() & df_master["Primary_Mobile"].notna()
    ].copy()

    all_q = list(q_rows) + q_extra
    df_q = pd.DataFrame(
        all_q,
        columns=["College_ID", "AISHE_Code", "College_Name", "State", "Issue_Type", "Quarantined_Value"],
    )

    text_cols = ["College_ID", "Primary_Mobile", "Alternate_Mobiles", "Official_Landline"]

    # Atomic CSV exports
    for path, frame in [(OUT_MASTER_CSV, df_master), (OUT_CRM_CSV, df_outreach)]:
        tmp = path + ".tmp"
        frame.to_csv(tmp, index=False)
        os.replace(tmp, path)

    # Atomic Master 4-tab XLSX
    tmp_m_xlsx = OUT_MASTER_XLSX.replace(".xlsx", "_tmp.xlsx")
    with pd.ExcelWriter(tmp_m_xlsx, engine="openpyxl") as writer:
        df_outreach.to_excel(writer, sheet_name="CRM_Outreach_Ready", index=False)
        df_dual.to_excel(writer, sheet_name="Dual_Channel_Gold", index=False)
        df_master.to_excel(writer, sheet_name="All_Indian_Colleges_Master", index=False)
        df_q.to_excel(writer, sheet_name="Remediation_Quarantine_Log", index=False)
        for sname, sdf in [
            ("CRM_Outreach_Ready", df_outreach),
            ("Dual_Channel_Gold", df_dual),
            ("All_Indian_Colleges_Master", df_master),
        ]:
            write_sheet_text_cols(writer.sheets[sname], sdf, text_cols)
    os.replace(tmp_m_xlsx, OUT_MASTER_XLSX)

    # Atomic Single-Sheet CRM Upload XLSX
    tmp_c_xlsx = OUT_CRM_XLSX.replace(".xlsx", "_tmp.xlsx")
    with pd.ExcelWriter(tmp_c_xlsx, engine="openpyxl") as writer:
        df_outreach.to_excel(writer, sheet_name="CRM_Outreach_Ready", index=False)
        write_sheet_text_cols(writer.sheets["CRM_Outreach_Ready"], df_outreach, text_cols)
    os.replace(tmp_c_xlsx, OUT_CRM_XLSX)

    tier_counts = df_master["CRM_Outreach_Tier"].value_counts().to_dict()
    status_counts = df_outreach["Primary_Email_Status"].fillna("<MOBILE_ONLY>").value_counts().to_dict()
    print("=" * 75)
    print(f"PHASE 3 EXPORT COMPLETE in {time.time() - t0:.1f}s")
    print(f"  All_Indian_Colleges_Master: {len(df_master):,}")
    print(f"  CRM_Outreach_Ready:         {len(df_outreach):,} (Email={df_outreach['Primary_Verified_Email'].notna().sum():,}, Mobile={df_outreach['Primary_Mobile'].notna().sum():,})")
    print(f"  Dual_Channel_Gold:          {len(df_dual):,}")
    print(f"  Remediation_Quarantine_Log: {len(df_q):,}")
    print(f"  Tiers: {tier_counts}")
    print(f"  Outreach Email Verification Breakdown: {status_counts}")
    print("=" * 75)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", choices=["1", "2", "3", "all"], default="all")
    ap.add_argument("--workers", type=int, default=75)
    args = ap.parse_args()

    if args.phase in ("1", "all"):
        run_phase1()
    if args.phase in ("2", "all"):
        run_phase2(max_workers=args.workers)
    if args.phase in ("3", "all"):
        run_phase3()


if __name__ == "__main__":
    main()
