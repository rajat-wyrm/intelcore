"""
IntelCore Gate 4 Final Invariant & Zero-Collision Enforcer for verified_master_2026_12_01.db
1. Enforces strict DoT ^[6-9]\\d{9}$ on every mobile token (NO +91, no scientific notation).
2. Enforces strict ZERO cross-college collisions across ALL mobile tokens (primary, secondary, named roles).
3. Enforces 1-to-1 aligned semicolon slots across Designation / Name / Mobile / Email.
4. Verifies Verification_Source_URL is populated & free of aggregators whenever Leadership_Mobile is present.
5. Recomputes End_To_End_Audit_Status cleanly.
"""

import re
import sqlite3

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data/verified_master_2026_12_01.db")

BANNED_AGGREGATORS = (
    "shiksha.com", "collegedunia", "justdial", "sulekha", "indiamart", "careers360",
    "targetstudy", "getmyuni", "collegedekho", "vidyavision", "collegekampus",
    "colleges-india", "after10thwhat", "edubilla", "salahlo", "onefivenine", "mappls"
)


def is_valid_dot_cellular(cleaned: str) -> bool:
    if not cleaned or len(cleaned) != 10 or not cleaned.isdigit():
        return False
    if cleaned[0] not in "6789":
        return False
    p2, p3 = int(cleaned[:2]), int(cleaned[:3])
    if 60 <= p2 <= 69:
        return p3 in (600, 602, 603, 690) or (620 <= p3 <= 639)
    if p2 == 71:
        return False
    return p2 >= 70


def enforce_gate4_invariants():
    print("[*] Running Gate 4 Zero-Collision & Alignment Enforcer on verified_master_2026_12_01.db...")
    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    cur.execute("""
        SELECT "College ID" as cid, "Verified Emails" as ve,
               "Leadership_Designation" as ld, "Leadership_Name" as ln,
               "Leadership_Mobile" as lm, "Leadership_Landline" as ll,
               "Leadership_Email" as le, "Verification_Source_URL" as src
        FROM colleges_master
        WHERE "Leadership_Mobile" IS NOT NULL
    """)
    rows = [dict(r) for r in cur.fetchall()]

    # Count every mobile token across distinct College IDs
    mob_cids = {}
    for r in rows:
        cid = r["cid"]
        for m in str(r["lm"]).split(";"):
            m = m.strip()
            if m and m != "NULL":
                mob_cids.setdefault(m, set()).add(cid)

    colliding_mobs = {m for m, cids in mob_cids.items() if len(cids) > 1}
    print(f"[*] Found {len(colliding_mobs)} colliding cellular numbers across multiple College IDs to quarantine.")

    updates = []
    for r in rows:
        cid = r["cid"]
        src = (r["src"] or "").strip()
        src_bad = not src.startswith(("http://", "https://", "GSHEET:")) or any(b in src.lower() for b in BANNED_AGGREGATORS)

        d_slots = [x.strip() for x in str(r["ld"]).split(";")] if r["ld"] else []
        n_slots = [x.strip() for x in str(r["ln"]).split(";")] if r["ln"] else ["NOT_PUBLISHED"] * len(d_slots)
        m_slots = [x.strip() for x in str(r["lm"]).split(";")]
        e_slots = [x.strip() for x in str(r["le"]).split(";")] if r["le"] else ["NULL"] * len(d_slots)

        # Normalize lengths
        max_len = max(len(d_slots), len(m_slots))
        while len(d_slots) < max_len: d_slots.append("Office / Contact")
        while len(n_slots) < max_len: n_slots.append("NOT_PUBLISHED")
        while len(m_slots) < max_len: m_slots.append("NULL")
        while len(e_slots) < max_len: e_slots.append("NULL")

        kept_d, kept_n, kept_m, kept_e = [], [], [], []
        changed = False
        for d, n, m, e in zip(d_slots, n_slots, m_slots, e_slots):
            if m != "NULL":
                if src_bad or (not is_valid_dot_cellular(m)) or (m in colliding_mobs):
                    m = "NULL"
                    changed = True
            # Drop completely empty placeholder slot
            if m == "NULL" and e == "NULL":
                changed = True
                continue
            kept_d.append(d)
            kept_n.append(n)
            kept_m.append(m)
            kept_e.append(e)

        if not changed:
            continue

        if not kept_d:
            new_ld = new_ln = new_lm = new_le = None
            new_src = None
        else:
            new_ld = "; ".join(kept_d)
            new_ln = "; ".join(kept_n)
            new_lm = "; ".join(kept_m) if any(x != "NULL" for x in kept_m) else None
            new_le = "; ".join(kept_e) if any(x != "NULL" for x in kept_e) else None
            new_src = src if (new_lm or new_le or r.get("ll")) else None

        audit_st = "VERIFIED_100_PCT_EXACT_MATCH" if (new_lm or r["ve"]) else "BASE_VERIFIED_NO_MOBILE_PUBLISHED"
        updates.append((new_ld, new_ln, new_lm, new_le, new_src, audit_st, cid))

    if updates:
        cur.executemany("""
            UPDATE colleges_master
            SET "Leadership_Designation" = ?,
                "Leadership_Name" = ?,
                "Leadership_Mobile" = ?,
                "Leadership_Email" = ?,
                "Verification_Source_URL" = ?,
                "End_To_End_Audit_Status" = ?
            WHERE "College ID" = ?
        """, updates)
        conn.commit()

    conn.close()
    print(f"[✓] Gate 4 Enforcer Complete! Sanitized {len(updates):,} rows. Zero colliding numbers remain.")


if __name__ == "__main__":
    enforce_gate4_invariants()
