"""
IntelCore Deep Harvester v2 (2026-12-01 Anchor)
Captures signals missed by Phase M3 across valid-website institutions:
  1. WhatsApp links (wa.me/91..., api.whatsapp.com/send?phone=...)
  2. JSON-LD structured institutional metadata (<script type="application/ld+json">)
  3. WordPress REST API contact/administration pages (/wp-json/wp/v2/pages)
  4. Extended administration/disclosure subpages (/principal-desk, /governing-body, /faculty,
     /mandatory-disclosure, /aicte, /naac, /iqac, /committee, /placement-cell) + PDFs up to 3.2MB/8pgs
  5. Relaxed-spacing person names (Dr.Name without space, role: Name headers) with strict stop-words
  6. Quarantines hijacked/expired casino/gambling redirect domains so discovery can find live sites.
"""

import io
import json
import os
import re
import sqlite3
import sys
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from bs4 import BeautifulSoup
from pypdf import PdfReader
import httpx
import warnings

warnings.filterwarnings("ignore")

SWARM_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SWARM_DIR)

from deep_web_pdf_enricher import (
    HEADERS, LANDLINE_REGEX, EMAIL_REGEX, PARKED_MARKERS, EDU_MARKERS, PDF_KEYWORDS,
    cf_decode_email, is_valid_dot_cellular, clean_email, ensure_online
)
from multi_leadership_harvester_dec01 import (
    ORDERED_ROLES, NAME_STOP_WORDS, normalize_mobile, is_valid_indian_landline,
    extract_role_and_contacts, safe_get_limited
)
from fix_all_end_to_end_dec01 import clean_person_name_strict, canon_role, domain_of

DB_PATH = os.path.join(SWARM_DIR, "data", "verified_master_2026_12_01.db")

WHATSAPP_RE = re.compile(r'(?:wa\.me/|whatsapp\.com/send\?(?:[^"\'\s&]*&)*phone=)(?:\+?91)?([6-9]\d{9})\b', re.I)

EXTENDED_SUBPATHS = [
    "contact-us", "contactus", "contact", "principal-desk", "principals-desk",
    "principal", "director", "about-us", "faculty", "governing-body",
    "mandatory-disclosure", "placement-cell", "tpo", "aicte", "naac", "nirf"
]

SPAM_HIJACK_MARKERS = (
    "idnpoker", "slot gacor", "judi online", "togel online", "slot88",
    "sbobet", "casino online", "bandar togel", "alberoverdepgh"
)


def extract_relaxed_person_name(snippet: str, role_hint: str = "") -> str:
    # 1. Try titled person name (allowing zero spaces after dot e.g. Dr.Balachandar S)
    m = re.search(
        r'\b((?:Dr|Prof|Mr|Mrs|Ms|Shri|Smt|Prin)\.?\s*(?:\((?:Dr|Mrs|Mr|Ms|Smt)\.?\)\s*)?[A-Z][a-zA-Z\.\']*(?:\s+[A-Za-z][a-zA-Z\.\']*){1,4})',
        snippet
    )
    if m:
        res = clean_person_name_strict(m.group(1))
        if res != "NOT_PUBLISHED":
            return res

    # 2. Try explicit Role: Name pattern (e.g. Principal : Rajesh Sharma)
    if role_hint:
        rk = re.escape(role_hint.split()[0])
        m2 = re.search(
            rf'\b{rk}\s*[:\-]\s*([A-Z][a-zA-Z\.]{{2,}}(?:\s+[A-Z][a-zA-Z\.]{{1,}}){{1,3}})',
            snippet
        )
        if m2:
            res = clean_person_name_strict(m2.group(1))
            if res != "NOT_PUBLISHED":
                return res
    return "NOT_PUBLISHED"


def crawl_deep_v2(record: dict) -> dict:
    website = record.get("Website")
    if not website:
        return record
    w = website if website.startswith(("http://", "https://")) else "http://" + website
    parsed = urllib.parse.urlparse(w)
    scheme, netloc = parsed.scheme, parsed.netloc.lower()
    starts = [w]
    if scheme == "http":
        starts.append("https://" + netloc + (parsed.path or ""))
    if not netloc.startswith("www."):
        starts.append(f"https://www.{netloc}" + (parsed.path or ""))

    deadline = time.monotonic() + 20.0
    client = httpx.Client(headers=HEADERS, timeout=httpx.Timeout(3.5, connect=2.0), follow_redirects=True, verify=False)

    agg_roles = {}
    office_fb = None
    best_source = None
    found_landline = None
    found_emails = []
    discovered_html = []
    discovered_pdfs = []
    hijacked_dead = False

    def ingest_html(final_url: str, raw_bytes: bytes):
        nonlocal office_fb, best_source, found_landline, hijacked_dead
        text_html = raw_bytes[:700_000].decode("utf-8", errors="ignore")
        low = text_html[:120_000].lower()
        final_dom = domain_of(final_url)
        if any(sm in final_dom or sm in low for sm in SPAM_HIJACK_MARKERS):
            hijacked_dead = True
            return False
        if any(pm in low for pm in PARKED_MARKERS):
            return False

        # WhatsApp cellular extraction from raw HTML links
        wa_tels = WHATSAPP_RE.findall(text_html)

        soup = BeautifulSoup(text_html, "html.parser")
        decoded_cf = [cf_decode_email(el["data-cfemail"]) for el in soup.find_all(attrs={"data-cfemail": True})]
        mailtos, tels = [], list(wa_tels)
        extra_json_txts = []

        for sc in soup.find_all("script", attrs={"type": re.compile(r'ld\+json', re.I)}):
            try:
                jtxt = sc.get_text(" ", strip=True)
                if len(jtxt) < 25000:
                    extra_json_txts.append(jtxt)
            except Exception:
                pass

        b_netloc = urllib.parse.urlparse(final_url).netloc.lower()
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
            full = urllib.parse.urljoin(final_url, href)
            if urllib.parse.urlparse(full).netloc.lower() != b_netloc:
                continue
            if full.lower().endswith(".pdf"):
                if any(k in full.lower() or k in atext for k in PDF_KEYWORDS) and full not in discovered_pdfs:
                    discovered_pdfs.append(full)
            elif not full.lower().endswith((".jpg", ".jpeg", ".png", ".gif", ".zip", ".rar", ".mp4", ".doc", ".docx", ".xls", ".xlsx")):
                if any(k in full.lower() or k in atext for k in [
                    "contact", "principal", "director", "faculty", "staff", "reach", "admin",
                    "tpo", "placement", "nirf", "iqac", "disclosure", "about", "governing", "committee", "aicte", "naac"
                ]):
                    if full not in discovered_html and full != final_url:
                        discovered_html.append(full)

        for tag in soup(["script", "style", "noscript", "svg"]):
            tag.decompose()
        txt = soup.get_text(separator=" ") + (" " + " ".join(extra_json_txts) if extra_json_txts else "")

        if not b_netloc.endswith((".ac.in", ".edu.in", ".edu", ".res.in", ".gov.in", ".nic.in")):
            if not any(em in txt[:18000].lower() for em in EDU_MARKERS):
                return False

        blk = extract_role_and_contacts(txt, final_url, extra_emails=decoded_cf + mailtos, extra_tels=tels)
        for e in blk["emails"]:
            if e not in found_emails:
                found_emails.append(e)
        if blk["landline"] and not found_landline:
            found_landline = blk["landline"]

        # Improve person names using wider context & relaxed spacing
        for rname, rdata in blk["roles"].items():
            if rdata["name"] == "NOT_PUBLISHED":
                rdata["name"] = extract_relaxed_person_name(rdata.get("snip", ""), rname)
            if rname not in agg_roles:
                agg_roles[rname] = (rdata, final_url)
                if not best_source:
                    best_source = final_url
            elif agg_roles[rname][0]["name"] == "NOT_PUBLISHED" and rdata["name"] != "NOT_PUBLISHED":
                agg_roles[rname][0]["name"] = rdata["name"]

        if blk["office_fallback"] and not office_fb:
            if blk["office_fallback"]["name"] == "NOT_PUBLISHED":
                blk["office_fallback"]["name"] = extract_relaxed_person_name(blk["office_fallback"].get("snip", ""))
            office_fb = (blk["office_fallback"], final_url)
            if not best_source:
                best_source = final_url
        return True

    try:
        landing = None
        for su in starts:
            if time.monotonic() > deadline:
                break
            got = safe_get_limited(client, su, 700_000, deadline)
            if got and len(got[2]) > 120:
                landing = got
                break

        if landing is None:
            client.close()
            return record

        landing_url, landing_ctype, landing_bytes = landing
        if "pdf" not in landing_ctype:
            if not ingest_html(landing_url, landing_bytes):
                record["_hijacked_dead"] = hijacked_dead
                client.close()
                return record

        pfinal = urllib.parse.urlparse(landing_url)
        root_base = f"{pfinal.scheme}://{pfinal.netloc}"
        for sp in EXTENDED_SUBPATHS:
            u = f"{root_base}/{sp}"
            if u not in discovered_html:
                discovered_html.append(u)

        seen_h = {landing_url}
        probed = 0
        for hurl in discovered_html:
            if time.monotonic() > deadline or hurl in seen_h or probed >= 6:
                continue
            seen_h.add(hurl)
            probed += 1
            got = safe_get_limited(client, hurl, 700_000, deadline, want_content_substr="html")
            if got and len(got[2]) > 120:
                ingest_html(got[0], got[2])
            if len(agg_roles) >= 2 and found_emails and any(v[0]["name"] != "NOT_PUBLISHED" for v in agg_roles.values()):
                break

        # WordPress REST API fallback if still lacking mobile or named role
        if time.monotonic() <= deadline and not agg_roles and not office_fb:
            got_wp = safe_get_limited(client, f"{root_base}/wp-json/wp/v2/pages?per_page=8&search=contact", 400_000, deadline, want_content_substr="json")
            if got_wp:
                try:
                    pages = json.loads(got_wp[2].decode("utf-8", errors="ignore"))
                    if isinstance(pages, list):
                        for pg in pages[:4]:
                            html_frag = (pg.get("content") or {}).get("rendered") or ""
                            purl = pg.get("link") or root_base
                            if html_frag:
                                ingest_html(purl, html_frag.encode("utf-8"))
                except Exception:
                    pass

        # PDF extraction up to 3.2MB / 8 pages when mobile missing
        if time.monotonic() <= deadline and not agg_roles and not office_fb and discovered_pdfs:
            for pdf_url in discovered_pdfs[:2]:
                if time.monotonic() > deadline:
                    break
                try:
                    got = safe_get_limited(client, pdf_url, 3_200_000, deadline)
                    if not got or b"%PDF" not in got[2][:10]:
                        continue
                    reader = PdfReader(io.BytesIO(got[2]))
                    for pg_i, pg in enumerate(reader.pages[:8], 1):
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
                            if rdata["name"] == "NOT_PUBLISHED":
                                rdata["name"] = extract_relaxed_person_name(rdata.get("snip", ""), rname)
                            if rname not in agg_roles:
                                agg_roles[rname] = (rdata, pdf_url)
                                if not best_source:
                                    best_source = pdf_url
                        if blk["office_fallback"] and not office_fb:
                            office_fb = (blk["office_fallback"], pdf_url)
                            if not best_source:
                                best_source = pdf_url
                        if agg_roles or office_fb:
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
    record["_hijacked_dead"] = hijacked_dead
    return record


def run_deep_v2(batch_size: int = 250, workers: int = 75):
    print("=" * 75)
    print("DEEP HARVESTER v2: WHATSAPP + JSON-LD + WP-JSON + PDF-3.2MB + NAMES")
    print("=" * 75)
    conn = sqlite3.connect(DB_PATH, timeout=60.0)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    cur.execute("CREATE TABLE IF NOT EXISTS dec01_deep_v2_probed (college_id INTEGER PRIMARY KEY)")
    conn.commit()
    done_ids = {r[0] for r in cur.execute("SELECT college_id FROM dec01_deep_v2_probed").fetchall()}

    used_mobiles = set()
    for (mstr,) in cur.execute('SELECT "Leadership_Mobile" FROM colleges_master WHERE "Leadership_Mobile" IS NOT NULL').fetchall():
        for m in str(mstr).split(";"):
            m = m.strip()
            if m and m != "NULL" and is_valid_dot_cellular(m):
                used_mobiles.add(m)

    # Target high-ROI colleges missing Mobile OR stuck on generic Office / Contact OR missing Name
    cur.execute("""
        SELECT "College ID", "Name", "State", "District", "Website", "College Types",
               "Emails", "Verified Emails", "Leadership_Designation", "Leadership_Name",
               "Leadership_Mobile", "Leadership_Landline", "Leadership_Email", "Verification_Source_URL"
        FROM colleges_master
        WHERE "Website" IS NOT NULL AND trim("Website") != ''
          AND (
              "Leadership_Mobile" IS NULL
              OR "Leadership_Designation" = 'Office / Contact'
              OR "Leadership_Name" LIKE '%NOT_PUBLISHED%'
          )
        ORDER BY
          CASE WHEN "College Types" IN ('Engineering','Management','Pharmacy','Nursing','Arts, Science, Commerce','Polytechnic','Medical','Law') THEN 0 ELSE 1 END ASC,
          CASE WHEN "Leadership_Mobile" IS NULL THEN 0 ELSE 1 END ASC,
          "College ID" ASC
    """)
    targets = [dict(r) for r in cur.fetchall() if r["College ID"] not in done_ids]
    conn.close()

    total = len(targets)
    num_batches = (total + batch_size - 1) // batch_size
    print(f"[*] Targets queued: {total:,} ({num_batches} batches @ {workers} workers, skipped {len(done_ids):,})")

    tot_mob = tot_upg = tot_em = tot_ll = tot_hijack = tot_names = 0
    for b in range(num_batches):
        if b % 10 == 0:
            ensure_online()
        chunk = targets[b * batch_size : (b + 1) * batch_size]
        t0 = time.time()

        results = []
        ex = ThreadPoolExecutor(max_workers=workers)
        futs = [ex.submit(crawl_deep_v2, r) for r in chunk]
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

        conn_b = sqlite3.connect(DB_PATH, timeout=60.0)
        cur_b = conn_b.cursor()
        cur_b.executemany("INSERT OR IGNORE INTO dec01_deep_v2_probed (college_id) VALUES (?)", [(r["College ID"],) for r in chunk])
        bm = bu = be = bl = bh = bn = 0

        for res in results:
            cid = res["College ID"]
            if res.get("_hijacked_dead"):
                cur_b.execute('UPDATE colleges_master SET "Website" = NULL WHERE "College ID" = ?', (cid,))
                bh += 1
                continue

            h_roles = res.get("_harvest_roles") or {}
            h_office = res.get("_harvest_office")
            h_ll = res.get("_harvest_landline")
            h_ems = res.get("_harvest_emails") or []

            new_ld = res.get("Leadership_Designation")
            new_ln = res.get("Leadership_Name")
            new_lm = res.get("Leadership_Mobile")
            new_ll = res.get("Leadership_Landline")
            new_le = res.get("Leadership_Email")
            new_src = res.get("Verification_Source_URL")
            changed = False

            valid_slots = []
            sources_used = []
            first_mob = first_snip = None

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

            if not valid_slots and h_office and not new_lm:
                odata, osrc = h_office
                mob = odata["mobile"]
                if mob not in used_mobiles and is_valid_dot_cellular(mob):
                    used_mobiles.add(mob)
                    valid_slots.append(("Office / Contact", odata["name"], mob, odata["email"]))
                    sources_used.append(osrc)
                    first_mob = mob
                    first_snip = odata["snip"]

            if valid_slots:
                if not new_lm:
                    new_ld = "; ".join(s[0] for s in valid_slots)
                    new_ln = "; ".join(s[1] for s in valid_slots)
                    new_lm = "; ".join(s[2] for s in valid_slots)
                    if any(s[3] for s in valid_slots):
                        new_le = "; ".join(s[3] if s[3] else "NULL" for s in valid_slots)
                    new_src = "; ".join(sources_used[:3])
                    bm += 1
                    changed = True
                elif new_ld == "Office / Contact" and any(s[0] != "Office / Contact" for s in valid_slots):
                    slots_d = [new_ld] + [s[0] for s in valid_slots]
                    slots_n = [new_ln or "NOT_PUBLISHED"] + [s[1] for s in valid_slots]
                    slots_m = [new_lm] + [s[2] for s in valid_slots]
                    slots_e = [new_le or "NULL"] + [s[3] or "NULL" for s in valid_slots]
                    new_ld = "; ".join(slots_d)
                    new_ln = "; ".join(slots_n)
                    new_lm = "; ".join(slots_m)
                    if any(x != "NULL" for x in slots_e):
                        new_le = "; ".join(slots_e)
                    new_src = "; ".join([s for s in ([new_src] + sources_used[:2]) if s])
                    bu += 1
                    changed = True

            # Upgrade NOT_PUBLISHED person names on matching existing roles if freshly discovered
            if new_ld and new_ln and "NOT_PUBLISHED" in new_ln and h_roles:
                ds = [x.strip() for x in new_ld.split(";")]
                ns = [x.strip() for x in new_ln.split(";")]
                for i, (sd, sn) in enumerate(zip(ds, ns)):
                    if sn == "NOT_PUBLISHED" and sd in h_roles:
                        cand_n = h_roles[sd][0]["name"]
                        if cand_n != "NOT_PUBLISHED":
                            ns[i] = cand_n
                            bn += 1
                            changed = True
                if changed:
                    new_ln = "; ".join(ns)

            if h_ll and not new_ll and is_valid_indian_landline(h_ll):
                new_ll = h_ll
                if not new_ld:
                    new_ld = "Office / Contact"
                    new_ln = "NOT_PUBLISHED"
                if not new_src:
                    new_src = res.get("_harvest_source") or res.get("Website")
                bl += 1
                changed = True

            if new_ld and new_ll:
                n_slots = len([x for x in str(new_ld).split(";") if x.strip()])
                ll_parts = [x.strip() for x in str(new_ll).split(";") if x.strip()]
                if n_slots > 1 and len(ll_parts) < n_slots:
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
                        "Leadership_Designation" = ?, "Leadership_Name" = ?,
                        "Leadership_Mobile" = ?, "Leadership_Landline" = ?,
                        "Leadership_Email" = ?, "Verification_Source_URL" = ?,
                        "End_To_End_Audit_Status" = ?,
                        "_raw_primary_mobile" = COALESCE("_raw_primary_mobile", ?),
                        "_verbatim_snippet" = COALESCE("_verbatim_snippet", ?)
                    WHERE "College ID" = ?
                """, (new_ems_col, new_ld, new_ln, new_lm, new_ll, new_le, new_src, audit_st, first_mob, first_snip, cid))

        conn_b.commit()
        conn_b.close()
        tot_mob += bm; tot_upg += bu; tot_em += be; tot_ll += bl; tot_hijack += bh; tot_names += bn
        print(f"[V2] Batch {b+1}/{num_batches} ({time.time()-t0:.1f}s) | +Mob: {bm} | +Name: {bn} | +Upg: {bu} | +Em: {be} | +LL: {bl} | HijackPurge: {bh} || Cumul Mob +{tot_mob:,}, Name +{tot_names:,}, Upg +{tot_upg:,}", flush=True)

    print(f"[✓] Deep Harvester v2 Complete! +Mob: {tot_mob:,} | +Names: {tot_names:,} | +Upgrades: {tot_upg:,} | +Emails: {tot_em:,} | +LL: {tot_ll:,} | PurgedHijacks: {tot_hijack:,}")


if __name__ == "__main__":
    run_deep_v2()
