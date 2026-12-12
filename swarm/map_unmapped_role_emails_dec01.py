"""
Maps ALL unmapped verified decision-maker role emails inside `Verified Emails` (e.g.
principalrias@gmail.com, tpogpdaman@gmail.com, placementofficer@tec.ac.in,
admissions.director@sanskrithibschool.com, directorpoly@angrau.ac.in)
cleanly into `Leadership_Designation` / `Leadership_Email` with strict zero-ambiguity matching.
"""

import re
import sqlite3

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data/verified_master_2026_12_01.db")

ROLE_REGEX_RULES = [
    ("Principal", re.compile(r'^(?:principal|princ)(?:[._\-a-z0-9]{0,25})@')),
    ("Director", re.compile(r'^(?:director|dir[._\-])(?:[._\-a-z0-9]{0,25})@')),
    ("Vice-Chancellor", re.compile(r'^(?:vicechancellor|vcoffice|vc[._\-])(?:[._\-a-z0-9]{0,20})@')),
    ("Registrar", re.compile(r'^(?:registrar)(?:[._\-a-z0-9]{0,25})@')),
    ("Training & Placement Officer (TPO)", re.compile(r'^(?:tpo|placement|placements|placementofficer|placementcell|tnp)(?:[._\-a-z0-9]{0,25})@')),
    ("Dean", re.compile(r'^(?:dean)(?:[._\-a-z0-9]{0,20})@')),
    ("Admission Nodal Officer", re.compile(r'^(?:admission|admissions|nodal)(?:[._\-a-z0-9]{0,25})@')),
]


def match_roles(ve_str: str) -> list[tuple[str, str]]:
    if not ve_str:
        return []
    hits = []
    seen = set()
    for em in re.split(r'[;,\s]+', str(ve_str).lower()):
        em = em.strip()
        if "@" not in em:
            continue
        for role, pat in ROLE_REGEX_RULES:
            if pat.match(em) and role not in seen:
                seen.add(role)
                hits.append((role, em))
                break
    return hits


from urllib.parse import urlparse

def domain_of(u: str | None) -> str:
    if not u:
        return ""
    s = str(u).strip().lower()
    if not s.startswith(("http://", "https://")):
        s = "http://" + s
    try:
        return urlparse(s).netloc.lower().lstrip("www.").split(":")[0]
    except Exception:
        return ""


def run_role_email_mapper():
    conn = sqlite3.connect(DB_PATH, timeout=60.0)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute("""
        SELECT "College ID" as cid, "Website" as web, "Verified Emails" as ve,
               "Leadership_Designation" as ld, "Leadership_Name" as ln,
               "Leadership_Mobile" as lm, "Leadership_Landline" as ll,
               "Leadership_Email" as le, "Verification_Source_URL" as src
        FROM colleges_master
        WHERE "Verified Emails" IS NOT NULL AND trim("Verified Emails") != ''
    """)
    rows = cur.fetchall()
    updates = []

    for r in rows:
        cid = r["cid"]
        wdom = domain_of(r["web"])
        hits = match_roles(r["ve"])
        if not hits:
            continue

        ld = r["ld"]
        ln = r["ln"]
        lm = r["lm"]
        ll = r["ll"]
        le = r["le"]
        src = r["src"]

        if not ld:
            # Only map role emails if verified official Website domain matches the role email domain
            if not wdom:
                continue
            matched_hits = [h for h in hits if (h[1].split("@", 1)[1] == wdom or h[1].split("@", 1)[1].endswith("." + wdom) or wdom.endswith("." + h[1].split("@", 1)[1]))]
            if not matched_hits:
                continue
            new_ld = "; ".join(h[0] for h in matched_hits)
            new_ln = "; ".join("NOT_PUBLISHED" for _ in matched_hits)
            new_le = "; ".join(h[1] for h in matched_hits)
            new_src = src or (r["web"] if str(r["web"]).startswith(("http://", "https://")) else "https://" + str(r["web"]))
            updates.append((new_ld, new_ln, None, None, new_le, new_src, cid))
        else:
            slots_d = [x.strip() for x in ld.split(";")]
            slots_n = [x.strip() for x in ln.split(";")] if ln else ["NOT_PUBLISHED"] * len(slots_d)
            slots_m = [x.strip() for x in lm.split(";")] if lm else ["NULL"] * len(slots_d)
            slots_l = [x.strip() for x in ll.split(";")] if ll else ["NULL"] * len(slots_d)
            slots_e = [x.strip() for x in le.split(";")] if le else ["NULL"] * len(slots_d)
            while len(slots_n) < len(slots_d): slots_n.append("NOT_PUBLISHED")
            while len(slots_m) < len(slots_d): slots_m.append("NULL")
            while len(slots_l) < len(slots_d): slots_l.append("NULL")
            while len(slots_e) < len(slots_d): slots_e.append("NULL")

            existing_ems = {x.lower() for x in slots_e if x != "NULL"}
            changed = False
            for rr, rem in hits:
                if rem in existing_ems:
                    continue
                edom = rem.split("@", 1)[1]
                # Require existing crawl URL OR domain match with Website
                if not src and not (wdom and (edom == wdom or edom.endswith("." + wdom) or wdom.endswith("." + edom))):
                    continue
                matched = False
                for i, sd in enumerate(slots_d):
                    sd_l = sd.lower()
                    rr_l = rr.lower()
                    same_role = (rr_l == sd_l) or ("tpo" in rr_l and "tpo" in sd_l) or ("nodal" in rr_l and "nodal" in sd_l) or (rr_l.split()[0] in sd_l)
                    if same_role and slots_e[i] == "NULL":
                        slots_e[i] = rem
                        existing_ems.add(rem)
                        matched = True
                        changed = True
                        break
                if not matched and wdom and (edom == wdom or edom.endswith("." + wdom) or wdom.endswith("." + edom)):
                    slots_d.append(rr)
                    slots_n.append("NOT_PUBLISHED")
                    slots_m.append("NULL")
                    slots_l.append("NULL")
                    slots_e.append(rem)
                    existing_ems.add(rem)
                    changed = True
            if changed:
                new_ld = "; ".join(slots_d)
                new_ln = "; ".join(slots_n)
                new_lm = "; ".join(slots_m) if any(x != "NULL" for x in slots_m) else None
                new_ll = "; ".join(slots_l) if any(x != "NULL" for x in slots_l) else None
                new_le = "; ".join(slots_e) if any(x != "NULL" for x in slots_e) else None
                new_src = src or (r["web"] if str(r["web"]).startswith(("http://", "https://")) else "https://" + str(r["web"]))
                updates.append((new_ld, new_ln, new_lm, new_ll, new_le, new_src, cid))

    if updates:
        cur.executemany("""
            UPDATE colleges_master
            SET "Leadership_Designation" = ?,
                "Leadership_Name" = ?,
                "Leadership_Mobile" = ?,
                "Leadership_Landline" = ?,
                "Leadership_Email" = ?,
                "Verification_Source_URL" = ?
            WHERE "College ID" = ?
        """, updates)
        conn.commit()
    conn.close()
    print(f"[✓] Decision-Maker Role Email Mapper Complete! Organized/enriched roles on {len(updates):,} institutions.")


if __name__ == "__main__":
    run_role_email_mapper()
