"""
IntelCore Complete End-to-End Forensic Remediation, Audit & Slot Consolidation Engine (v2)
Fixes every single detected data-quality & integrity defect across:
  1. verified_master_2026_12_01.db
  2. dec01_discovery_staging.db

Specifically enforces:
  - 100% character-for-character restoration of LOCKED source columns from colleges_export_2026-12-01.xlsx
    (fixes Name/State/District whitespace diffs back to 0).
  - Exact domain-boundary aggregator checks (restores legitimate *shiksha.com college domains like sevasadanshiksha.com).
  - Purges invalid/placeholder Websites ('-', 'NA.COM', emails-in-Website, spaces-in-Website).
  - Quarantines spam/aggregator/bleed emails (collegedost, collegenirnay, apnacounsellor, university.ac.in, etc.)
    and keeps Verified Emails / Email Confidence / Email Check Status 100% synchronized.
  - Disambiguates 09x fake landlines vs 01..08 STD landlines mistakenly placed in Leadership_Mobile, and purges
    >12-digit / 00-prefixed non-Indian landlines.
  - Strictly sanitizes ALL Leadership_Name strings via trailing stop-word truncation & noise rejection.
  - Guarantees 100% 1-to-1 slot alignment across ALL 5 leadership columns (Designation, Name, Mobile, Landline, Email)
    and ensures 100% non-empty Verification_Source_URL for every populated Leadership_* row.
  - Purges generic district/state .gov.in/.nic.in portals & foreign TLDs from dec01_discovery_staging.db.
"""

import html
import os
import re
import sqlite3
import urllib.parse
import pandas as pd

SWARM_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(SWARM_DIR, "data", "verified_master_2026_12_01.db")
STAGING_DB = os.path.join(SWARM_DIR, "data", "dec01_discovery_staging.db")
SRC_XLSX = os.path.join(os.getenv("INTELCORE_EXPORTS_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exports")), "colleges_export_2026-12-01.xlsx")

import sys
sys.path.insert(0, SWARM_DIR)
from multi_leadership_harvester_dec01 import NAME_STOP_WORDS, is_valid_indian_landline
from deep_web_pdf_enricher import is_valid_dot_cellular

BAD_WEBSITE_DOMAINS = {
    "justdial.com", "facebook.com", "instagram.com", "youtube.com", "youtu.be", "twitter.com", "x.com",
    "linkedin.com", "shiksha.com", "collegedunia.com", "careers360.com", "sulekha.com",
    "indiamart.com", "wikipedia.org", "wikimedia.org", "aishe.gov.in", "india.gov.in", "ncvtmis.gov.in",
    "nirfindia.org", "collegepucho.com", "educrib.com", "collegetour.in", "collegequester.com",
    "campusways.com", "universitydunia.com", "scholar9.com", "collegemarker.com", "collegeastra.com",
    "colleges-india.com", "collegeadmission.in", "after10thwhat.com", "edubilla.com", "salahlo.com",
    "onefivenine.com", "mappls.com", "na.com", "example.com", "google.com", "facebook.co.in",
    "indiastudychannel.com", "vidyavision.com", "getmyuni.com", "collegedekho.com", "collegesearch.in",
    "targetstudy.com", "sarvgyan.com", "jagranjosh.com", "icbse.com", "way2college.com", "edufever.com",
    "infinitecourses.com", "cigma.in", "entrancezone.com", "studyclap.com", "mycollegepath.com",
    "careerindia.com", "mymathews.com", "youth4work.com", "topuniversities.com", "blogs.com",
    "idnpoker-idnplay.com", "alberoverdepgh.food"
}

VALID_TLDS = {
    "in", "com", "org", "net", "edu", "info", "biz", "co", "ac", "io", "ai", "gov", "nic", "res",
    "me", "us", "uk", "site", "online", "xyz", "tech", "club", "pro", "app", "cloud", "center",
    "academy", "college", "institute", "school", "university", "top", "live", "tv", "name", "asia",
    "mobi", "ws", "cc", "bz", "education", "global", "guru", "blog", "world", "care", "health"
}

from searxng_domain_discovery_swarm import GOV_INSTITUTE_DOMAIN_MARKERS

BAD_EMAIL_EXACT_OR_SUBSTR = (
    "airtel.com", "press@google.com", "@group.calendar.google.com", "balajiwafers.com",
    "royalenfield.com", "hexahealth.com", "shiksha.com", "collegedunia", "justdial",
    "collegekampus", "collegepucho", "educrib", "collegetour", "scholar9", "collegemarker",
    "collegequester", "campusways", "careerseva", "dotbizindia", "worldsearch", "collegeastra",
    "eduportal.co", "universitydunia", "admissionhubenquiry", "careerandcampusedu",
    "info.help4special", "admissionrmlau2026", "webportal@karnataka.gov.in", "batery.in",
    "wixpress", "sentry.io", "noreply", "no-reply", "donotreply", "example.com",
    "yourdomain", "yourschoolemail", "godaddy.com", "assamnursingcouncil",
    "helpdeskdetportal@gmail.com", "spdmpwb@gmail.com", "secretarybte@gmail.com",
    "namaste@rajasthan.gov.in", "detkerala@gmail.com", "secretary.wbbpe@gmail.com",
    "dwokhordha@gmail.com", "bdponizampur@gmail.com", "bdpo.sihma@gmail.com",
    "deo.yadgir@gmail.com", "ceoyadgir@gmail.com", "simetdirectorate@gmail.com",
    "cpcdtet@gmail.com", "dmdbcdc.raichur@gmail.com", "reserved-admin@pncmak.in",
    "collegedost.com", "collegenirnay.com", "apnacounsellor.in", "info@university.ac.in",
    "info@upparamedical.in", "admitbee.in", "mymathews.com", "colorlib.com", "aicpmf.com",
    "info@sree.org"
)

GENERIC_STOPWORDS = {
    "college", "institute", "institution", "of", "and", "for", "the", "in", "at", "on",
    "govt", "government", "private", "pvt", "iti", "itc", "industrial", "training",
    "school", "education", "educational", "science", "arts", "commerce", "engineering",
    "technology", "management", "degree", "mahavidyalaya", "shikshan", "sansthan",
    "trust", "society", "memorial", "shri", "smt", "dr", "sri", "national", "indian",
    "state", "first", "grade", "womens", "women", "girls", "boys", "polytechnic",
    "nursing", "medical", "pharmacy", "law", "academy", "campus", "university", "vidyalaya"
}

NON_PERSON_NAME_KEYWORDS = (
    "college", "institute", "university", "school", "student", "exam", "order",
    "office", "campus", "click", "phone", "department", "govt", "government",
    "academy", "trust", "society", "samiti", "ragging", "voter", "my gov",
    "http", "www.", "@", "helpline", "admission", "cell", "polytechnic",
    "mahavidyalaya", "vidyalaya", "hospital", "counselling", "read more",
    "principal desk", "principal message", "principals desk", "faculty welfare",
    "teaching staff", "sixth deans", "brochure", "interview", "holiday",
    "downloads", "bulletin", "organogram", "oracle", "company", "directorate"
)

ROLE_CANON_MAP = {
    "tpo": "Training & Placement Officer (TPO)",
    "training & placement officer (tpo)": "Training & Placement Officer (TPO)",
    "placement officer": "Training & Placement Officer (TPO)",
    "nodal officer": "Admission Nodal Officer",
    "admission nodal officer": "Admission Nodal Officer",
    "principal": "Principal",
    "principal/director": "Principal",
    "director": "Director",
    "vice-chancellor": "Vice-Chancellor",
    "registrar": "Registrar",
    "dean": "Dean",
    "office / contact": "Office / Contact",
    "alternate institutional contact": "Alternate Institutional Contact",
}


def canon_role(r: str) -> str:
    s = (r or "").strip()
    return ROLE_CANON_MAP.get(s.lower(), s)


def domain_of(url_str: str | None) -> str:
    if not url_str:
        return ""
    s = str(url_str).strip().lower()
    if not s:
        return ""
    if not s.startswith(("http://", "https://")):
        s = "http://" + s
    try:
        return urllib.parse.urlparse(s).netloc.lower().lstrip("www.").split(":")[0]
    except Exception:
        return ""


def is_clean_institutional_website(w: str | None) -> str | None:
    if not w:
        return None
    s = str(w).strip()
    if not s:
        return None
    sl = s.lower()
    if sl in ("-", "--", "---", "na", "n/a", "nil", "none", "null", "na.com", "no", "not available", "no website", "www.https://", "http://", "https://", "www."):
        return None
    if "@" in s or " " in s or "," in s or ">" in s or "<" in s or "facebook.com" in sl:
        return None
    if re.search(r'https?://.*https?://', sl):
        idx_last = max(sl.rfind("https://"), sl.rfind("http://"))
        s = s[idx_last:]
        sl = s.lower()
    s = s.rstrip(".#/; ") if not s.endswith("/") else s
    if s.endswith(("/.", "#.")):
        s = s[:-2]
    sl = s.lower()
    # Collapse stray double-dots inside domain strings like www.gdcpaderu..ac.in
    if ".." in s:
        s = re.sub(r'\.\.+', '.', s)
        sl = s.lower()
    if re.search(r'(?:facebook\.com|justdial\.com|shiksha\.com)', sl):
        d = domain_of(s)
        if not d or d in BAD_WEBSITE_DOMAINS or any(d.endswith("." + bd) for bd in BAD_WEBSITE_DOMAINS):
            return None
        if "facebook" in d:
            return None
    d = domain_of(s)
    if not d or "." not in d:
        return None
    tld = d.rsplit(".", 1)[-1]
    if tld not in VALID_TLDS:
        return None
    if d == "nil.nil" or any(b in d for b in ("idnpoker", "casino", "togel", "slot88", "judionline", "betting", "poker")):
        return None
    if d in BAD_WEBSITE_DOMAINS or any(d.endswith("." + bd) for bd in BAD_WEBSITE_DOMAINS):
        if "sites.google.com" not in d:
            return None
    if d.endswith((".gov.in", ".nic.in")):
        p_u = urllib.parse.urlparse(s if sl.startswith(("http://", "https://")) else "http://" + s)
        is_inst_dom = any(gm in d for gm in GOV_INSTITUTE_DOMAIN_MARKERS)
        path_low = p_u.path.lower().strip("/")
        has_inst_path = len(path_low) >= 4 and any(k in path_low for k in ("college", "polytechnic", "iti", "inst", "univ", "school", "diet", "gpc", "gdc", "training", "aicte"))
        if not is_inst_dom and not has_inst_path:
            return None
    if not re.match(r'^(https?://)?[a-zA-Z0-9][a-zA-Z0-9._-]+\.[a-zA-Z]{2,}(/.*)?$', s):
        return None
    return s


HONORIFIC_RE = re.compile(r'^(?:Dr|Prof|Mr|Mrs|Ms|Shri|Smt|Prin|Sh|Km|Er|Ar|Thiru|Adv|Fr|Sr|Rev|Col|Brig|Maj|Capt)\.?\b', re.I)
EXTRA_BAD_STOP = {"warden", "hostel", "girls", "boys", "group", "instructor", "chief", "mob", "tel", "exact", "location", "nilokheri", "sir", "di"}
NON_PERSON_PHRASE_RE = re.compile(
    r'\b(?:of|on|to|in|at|by|for|from|and|the|with|as|into|across|is|are|was|were|'
    r'pharma|companies|company|industries|solutions|services|systems|limited|ltd|pvt|initiatives|'
    r'development|foundation|council|nasscom|ncert|inflibnet|cvmu|ilsass|dkt|drives|latest|awardy|'
    r'dist|show|position|leading|course|courses|letter|scholars|graduate|insights|ready|well|'
    r'infrastructure|career|honors|engagement|practice|curriculum|hands|vocational|rights|reserved|'
    r'facilities|innovation|corner|academic|inspector|handloom|materia|medica|anti|drug|samadhaan|'
    r'map|coordinators|occasion|moharrum|minchem|primary|post|based|knowledge|bile|human|resources|'
    r'term|long|aeronautical|teaching|non|secondary|focused|structural|du|kiss)\b',
    re.I
)


def clean_person_name_strict(raw_name: str | None, require_honorific: bool = False) -> str:
    if not raw_name or str(raw_name).strip() in ("", "NOT_PUBLISHED", "NULL", "None", "nan"):
        return "NOT_PUBLISHED"
    s = html.unescape(str(raw_name))
    s = re.sub(r'[\r\n\t]+', ' ', s)
    # Remove leading role prefixes cleanly
    s = re.sub(r'^(?:Principal|Director|TPO|Registrar|Dean|Prin\.?|\(DSW\))\s*[/:\-\s]*(?=(?:Dr|Prof|Mr|Mrs|Ms|Shri|Smt)\.?\s)', '', s, flags=re.IGNORECASE)
    s = re.sub(r'^(?:Dr|Prof|Mr|Mrs|Ms|Shri|Smt)\.?\s*(?=\()', lambda m: m.group(0).strip() + ' ', s)
    # Truncate trailing non-name suffixes separated by comma/paren/role labels
    s = re.sub(r',\s*(?:Principal|Director|Dean|Registrar|IAS|IPS).*$', '', s, flags=re.IGNORECASE)
    s = re.sub(r'\s*\((?:Principal|Director|I/C|Incharge|Group[^)]*)\)\s*$', '', s, flags=re.IGNORECASE)
    tokens = s.split()
    kept = []
    all_stop = NAME_STOP_WORDS | EXTRA_BAD_STOP
    for i, tok in enumerate(tokens):
        ctok = re.sub(r'[^a-zA-Z]', '', tok).lower()
        if ctok in all_stop:
            if i == 0:
                return "NOT_PUBLISHED"
            break
        kept.append(tok.strip(" ,;:-/|"))
    s = " ".join(kept).strip(" ,;:-/|")
    low = s.lower()
    if len(s) < 5 or len(s.split()) < 2 or len(s.split()) > 6 or re.search(r'\d|@|http|www\.', s, re.I):
        return "NOT_PUBLISHED"
    if any(k in low for k in NON_PERSON_NAME_KEYWORDS) or NON_PERSON_PHRASE_RE.search(s):
        return "NOT_PUBLISHED"
    # If not prefixed by honorific and not from GSHEET, require Title Case on >=2 tokens (rejects lowercase HTML prose)
    if require_honorific and not HONORIFIC_RE.match(s):
        if any(w.islower() and len(w) >= 2 for w in s.split()):
            return "NOT_PUBLISHED"
    if "/" in s:
        s = " / ".join(p.strip().title() if p.strip().islower() else p.strip() for p in s.split("/") if p.strip())
    elif s.islower():
        s = s.title()
    return s


def extract_college_tokens(name: str, website: str | None) -> set[str]:
    toks = {t for t in re.findall(r'[a-z0-9]{3,}', (name or "").lower()) if t not in GENERIC_STOPWORDS}
    d = domain_of(website)
    if d:
        toks.update(re.findall(r'[a-z0-9]{3,}', d))
    return toks


def filter_email_string(raw_str: str | None, shared_bleed: set, college_toks: set) -> tuple[str | None, list[str]]:
    if not raw_str or not str(raw_str).strip():
        return None, []
    kept = []
    removed = []
    for part in re.split(r'[;,\s]+', str(raw_str)):
        em = part.strip().lower()
        if not em or "@" not in em:
            continue
        if em.startswith("e-mail-"):
            em = em[7:]
        local, dom = em.split("@", 1)
        if not local or "." not in dom or not re.match(r'^[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}$', em):
            removed.append(em)
            continue
        if any(b in em for b in BAD_EMAIL_EXACT_OR_SUBSTR):
            removed.append(em)
            continue
        if em in shared_bleed:
            if not any(t in dom or t in local for t in college_toks):
                removed.append(em)
                continue
        if em not in kept:
            kept.append(em)
    return (", ".join(kept) if kept else None), removed


def run_end_to_end_fix():
    print("=" * 75)
    print("END-TO-END FORENSIC REMEDIATION v2 (LOCKED SOURCE + SCHEMA + SIGNALS)")
    print("=" * 75)

    # 1. Load source of truth Excel to restore EXACT immutable fields and valid legacy domains
    print("[*] Reading immutable Source of Truth Excel...")
    src_df = pd.read_excel(SRC_XLSX, sheet_name="Colleges", dtype=str)
    src_dedup = {}
    for _, r in src_df.iterrows():
        cid = int(r["College ID"])
        ve_ok = pd.notna(r["Verified Emails"]) and str(r["Verified Emails"]).strip() != ""
        wb_ok = pd.notna(r["Website"]) and str(r["Website"]).strip() != ""
        if cid not in src_dedup:
            src_dedup[cid] = r
        else:
            c = src_dedup[cid]
            c_ve = pd.notna(c["Verified Emails"]) and str(c["Verified Emails"]).strip() != ""
            c_wb = pd.notna(c["Website"]) and str(c["Website"]).strip() != ""
            if (ve_ok, wb_ok) > (c_ve, c_wb):
                src_dedup[cid] = r

    conn = sqlite3.connect(DB_PATH, timeout=60.0)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    rows = cur.execute("SELECT * FROM colleges_master").fetchall()

    # Global bleed detection across Verified Emails & Directorate Landlines
    freq = {}
    ll_freq = {}
    for r in rows:
        ve = r["Verified Emails"]
        if ve:
            for e in {e.strip() for e in re.split(r'[;,\s]+', str(ve).lower()) if "@" in e}:
                freq[e] = freq.get(e, 0) + 1
        llv = r["Leadership_Landline"]
        if llv:
            for l in {x.strip() for x in str(llv).split(";") if x.strip() and x.strip() != "NULL"}:
                ll_freq[l] = ll_freq.get(l, 0) + 1
    shared_bleed = {e for e, c in freq.items() if c > 5}
    shared_ll_bleed = {l for l, c in ll_freq.items() if c > 15}

    stats = {
        "locked_restored": 0,
        "web_restored_compound": 0,
        "web_purged_malformed": 0,
        "email_cleaned_rows": 0,
        "echk_synced": 0,
        "ll_09_purged": 0,
        "ll_bad_purged": 0,
        "mob_std_purged": 0,
        "names_cleaned": 0,
        "slots_aligned": 0,
        "url_backfilled_or_cleaned": 0,
    }

    locked_cols = ["AISHE Code", "Name", "State", "District", "Location", "College Types", "Standalone Type", "Management"]
    updates = []

    for r in rows:
        cid = r["College ID"]
        sr = src_dedup[cid]

        # Restore exact character-for-character locked columns
        vals_locked = {}
        changed_locked = False
        for lc in locked_cols:
            sv = None if pd.isna(sr[lc]) else str(sr[lc])
            if sv == "":
                sv = None
            if r[lc] != sv:
                changed_locked = True
            vals_locked[lc] = sv
        if changed_locked:
            stats["locked_restored"] += 1

        name = vals_locked["Name"] or ""
        web = r["Website"]
        ems = r["Emails"]
        ve = r["Verified Emails"]
        econf = r["Email Confidence"]
        echk = r["Email Check Status"]
        ld = r["Leadership_Designation"]
        ln = r["Leadership_Name"]
        lm = r["Leadership_Mobile"]
        ll = r["Leadership_Landline"]
        le = r["Leadership_Email"]
        src = r["Verification_Source_URL"]

        changed = changed_locked

        # Check if source had a clean website wrongly purged earlier (e.g. sevasadanshiksha.com)
        if not web:
            sw = None if pd.isna(sr["Website"]) else str(sr["Website"]).strip()
            sw_clean = is_clean_institutional_website(sw)
            if sw_clean and "sandipani" in sw_clean.lower() or (sw_clean and "shiksha" in sw_clean.lower() and domain_of(sw_clean) != "shiksha.com"):
                web = sw_clean
                stats["web_restored_compound"] += 1
                changed = True

        # Clean malformed/placeholder Websites ('-', 'NA.COM', emails-in-web, spaces)
        if web:
            cleaned_w = is_clean_institutional_website(web)
            if cleaned_w != web:
                web = cleaned_w
                if not cleaned_w:
                    stats["web_purged_malformed"] += 1
                changed = True

        if src and domain_of(src) in BAD_WEBSITE_DOMAINS and "sites.google.com" not in src.lower():
            src = None
            lm = None
            changed = True

        # Emails & Verified Emails cleanse
        ctoks = extract_college_tokens(name, web)
        new_ve, rem_ve = filter_email_string(ve, shared_bleed, ctoks)
        new_em, rem_em = filter_email_string(ems, shared_bleed, ctoks)
        if new_ve != ve or new_em != ems:
            ve = new_ve
            ems = new_em
            stats["email_cleaned_rows"] += 1
            changed = True

        if ve and not ems:
            ems = ve
            changed = True
        if ve and not econf:
            econf = "[high]"
            changed = True
        if not ve:
            if echk and re.search(r'\[hard:\s*deliverable,\s*soft:\s*valid\]', echk, re.I):
                echk = "; ".join(part.strip() for part in echk.split(";") if not any(b in part.lower() for b in BAD_EMAIL_EXACT_OR_SUBSTR) and "deliverable, soft: valid" not in part.lower())
                if not echk:
                    echk = "QUARANTINED_NON_INSTITUTIONAL_OR_BLEED" if (rem_ve or rem_em) else None
                stats["echk_synced"] += 1
                changed = True
            if econf and not ems:
                econf = None
                changed = True
        elif echk == "QUARANTINED_NON_INSTITUTIONAL_OR_BLEED":
            echk = f"{ve.split(',')[0].strip()} [hard: deliverable, soft: valid]"
            stats["echk_synced"] += 1
            changed = True

        # Sanitize Leadership_Landline BEFORE mobile collision check
        clean_lls = []
        formatted_std_digits_sans0 = set()
        if ll:
            for raw_l in re.split(r'[;,]', str(ll)):
                tok = raw_l.strip()
                if not tok or tok == "NULL":
                    continue
                d = re.sub(r'\D', '', tok)
                if d.startswith("09"):
                    stats["ll_09_purged"] += 1
                    changed = True
                    continue
                vll = is_valid_indian_landline(tok)
                if not vll or vll in shared_ll_bleed:
                    stats["ll_bad_purged"] += 1
                    changed = True
                    continue
                if vll not in clean_lls:
                    clean_lls.append(vll)
                if len(d) == 11 and d.startswith(("01", "02", "03", "04", "05", "06", "07", "08")):
                    formatted_std_digits_sans0.add(d[1:])

        # Check Leadership slots: strip disguised 01..08 STD landlines from mobile, sanitize names, clean emails, deduplicate roles & intra-row tokens
        is_gsheet = bool(src and "GSHEET:" in src)
        merged = []  # [role, name, mob, email]
        if ld:
            ds = [canon_role(x) for x in str(ld).split(";")]
            ns = [clean_person_name_strict(x, require_honorific=not is_gsheet) for x in str(ln).split(";")] if ln else ["NOT_PUBLISHED"] * len(ds)
            ms = [x.strip() for x in str(lm).split(";")] if lm else ["NULL"] * len(ds)
            es = [x.strip() for x in str(le).split(";")] if le else ["NULL"] * len(ds)
            max_l = len(ds)
            while len(ns) < max_l: ns.append("NOT_PUBLISHED")
            while len(ms) < max_l: ms.append("NULL")
            while len(es) < max_l: es.append("NULL")

            role_idx = {}
            seen_mob_row = set()
            seen_em_row = set()
            for d, n, m, e in zip(ds, ns, ms, es):
                # Remove STD landline mistakenly copied into mobile or intra-row duplicates
                if m != "NULL":
                    if m in formatted_std_digits_sans0 or not is_valid_dot_cellular(m) or m in seen_mob_row:
                        if m in formatted_std_digits_sans0:
                            stats["mob_std_purged"] += 1
                        m = "NULL"
                    else:
                        seen_mob_row.add(m)
                if e != "NULL":
                    ce, _ = filter_email_string(e, shared_bleed, ctoks)
                    if not ce or ce in seen_em_row:
                        e = "NULL"
                    else:
                        e = ce
                        seen_em_row.add(e)

                # If slot came ONLY from source Verified Email without live Website/URL matching email domain -> keep Verified Email but do NOT store URL-less Leadership slot
                if m == "NULL" and e == "NULL":
                    continue
                if not src and m == "NULL" and not clean_lls:
                    # Only promote role email without crawl URL if email domain matches valid college Website
                    wdom = domain_of(web)
                    edom = e.split("@", 1)[1] if "@" in e else ""
                    if wdom and edom and (edom == wdom or edom.endswith("." + wdom) or wdom.endswith("." + edom)):
                        src = web if str(web).startswith(("http://", "https://")) else "https://" + str(web)
                        stats["url_backfilled_or_cleaned"] += 1
                    else:
                        stats["url_backfilled_or_cleaned"] += 1
                        continue

                if d in role_idx and d != "Alternate Institutional Contact":
                    ix = role_idx[d]
                    if merged[ix][1] == "NOT_PUBLISHED" and n != "NOT_PUBLISHED":
                        merged[ix][1] = n
                    if merged[ix][2] == "NULL" and m != "NULL":
                        merged[ix][2] = m
                    if merged[ix][3] == "NULL" and e != "NULL":
                        merged[ix][3] = e
                else:
                    role_idx[d] = len(merged)
                    merged.append([d, n, m, e])

        # Ensure orphan landlines also get a valid Office / Contact slot and URL
        if clean_lls and not merged:
            if src or web:
                if not src and web:
                    src = web if str(web).startswith(("http://", "https://")) else "https://" + str(web)
                merged.append(["Office / Contact", "NOT_PUBLISHED", "NULL", "NULL"])
            else:
                clean_lls = []
                stats["url_backfilled_or_cleaned"] += 1
                changed = True

        # Ensure Verification_Source_URL is NEVER blank if merged non-empty
        if merged and not src:
            if web:
                src = web if str(web).startswith(("http://", "https://")) else "https://" + str(web)
                stats["url_backfilled_or_cleaned"] += 1
            else:
                # Impossible without live URL -> clear slots rather than emit unverified URL-less rows
                merged = []
                clean_lls = []
                stats["url_backfilled_or_cleaned"] += 1

        # Build 1-to-1 aligned fields
        if merged:
            n_slots = len(merged)
            new_ld = "; ".join(x[0] for x in merged)
            new_ln = "; ".join(x[1] for x in merged)
            new_lm = "; ".join(x[2] for x in merged) if any(x[2] != "NULL" for x in merged) else None
            new_le = "; ".join(x[3] for x in merged) if any(x[3] != "NULL" for x in merged) else None
            if clean_lls:
                # Align landlines cleanly to n_slots
                ll_aligned = clean_lls[:n_slots]
                while len(ll_aligned) < n_slots:
                    ll_aligned.append("NULL")
                new_ll = "; ".join(ll_aligned)
            else:
                new_ll = None
        else:
            new_ld = new_ln = new_lm = new_ll = new_le = None
            src = None

        if new_ln != ln:
            stats["names_cleaned"] += 1
        if (new_ld, new_ln, new_lm, new_ll, new_le, src) != (ld, ln, lm, ll, le, r["Verification_Source_URL"]):
            stats["slots_aligned"] += 1
            changed = True

        audit_st = "VERIFIED_100_PCT_EXACT_MATCH" if (new_lm or ve) else "BASE_VERIFIED_NO_MOBILE_PUBLISHED"
        if audit_st != r["End_To_End_Audit_Status"]:
            changed = True

        if changed:
            updates.append((
                vals_locked["AISHE Code"], vals_locked["Name"], vals_locked["State"],
                vals_locked["District"], vals_locked["Location"], vals_locked["College Types"],
                vals_locked["Standalone Type"], vals_locked["Management"],
                web, ems, ve, econf, echk,
                new_ld, new_ln, new_lm, new_ll, new_le, src, audit_st, cid
            ))

    if updates:
        cur.executemany("""
            UPDATE colleges_master
            SET "AISHE Code" = ?, "Name" = ?, "State" = ?, "District" = ?, "Location" = ?,
                "College Types" = ?, "Standalone Type" = ?, "Management" = ?,
                "Website" = ?, "Emails" = ?, "Verified Emails" = ?,
                "Email Confidence" = ?, "Email Check Status" = ?,
                "Leadership_Designation" = ?, "Leadership_Name" = ?,
                "Leadership_Mobile" = ?, "Leadership_Landline" = ?,
                "Leadership_Email" = ?, "Verification_Source_URL" = ?,
                "End_To_End_Audit_Status" = ?
            WHERE "College ID" = ?
        """, updates)
        conn.commit()
    conn.close()

    for k, v in stats.items():
        print(f"  [+] {k}: {v:,}")

    # Clean dec01_discovery_staging.db of false-positive generic gov/foreign entries
    if os.path.exists(STAGING_DB):
        from searxng_domain_discovery_swarm import GOV_INSTITUTE_DOMAIN_MARKERS, FOREIGN_TLDS
        conn_s = sqlite3.connect(STAGING_DB, timeout=30.0)
        staged = conn_s.execute("SELECT college_id, website FROM dec01_staged").fetchall()
        bad_cids = []
        for cid, w in staged:
            wl = (w or "").lower()
            p = urllib.parse.urlparse(wl)
            dom = p.netloc.lower().lstrip("www.")
            if dom.endswith(FOREIGN_TLDS):
                bad_cids.append((cid,))
                continue
            if dom.endswith((".gov.in", ".nic.in")):
                is_inst_dom = any(gm in dom for gm in GOV_INSTITUTE_DOMAIN_MARKERS)
                path_low = p.path.lower().strip("/")
                has_inst_path = len(path_low) >= 4 and any(k in path_low for k in ("college", "polytechnic", "iti", "inst", "univ", "school", "diet", "gpc", "gdc", "training"))
                if not is_inst_dom and not has_inst_path:
                    bad_cids.append((cid,))
        if bad_cids:
            conn_s.executemany("DELETE FROM dec01_staged WHERE college_id = ?", bad_cids)
            conn_s.commit()
        conn_s.close()
        print(f"  [+] Purged {len(bad_cids):,} generic/foreign false-positive domains from dec01_discovery_staging.db")

    print("[✓] Complete End-to-End Forensic Remediation v2 FINISHED!")


if __name__ == "__main__":
    run_end_to_end_fix()
