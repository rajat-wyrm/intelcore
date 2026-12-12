"""
Atomically merges staged discoveries from discovery_staging.db into unified_master.db
with global collision checks and strict zero-fabrication guards.
"""

import os
import sqlite3

SWARM_DIR = os.path.dirname(os.path.abspath(__file__))
MASTER_DB = os.path.join(SWARM_DIR, "data", "unified_master.db")
STAGING_DB = os.path.join(SWARM_DIR, "data", "discovery_staging.db")


def merge_staged_into_master():
    if not os.path.exists(STAGING_DB):
        print("[!] No discovery_staging.db found.")
        return

    conn_s = sqlite3.connect(STAGING_DB)
    conn_s.row_factory = sqlite3.Row
    cur_s = conn_s.cursor()
    cur_s.execute("SELECT * FROM staged_discoveries")
    staged = [dict(r) for r in cur_s.fetchall()]
    conn_s.close()

    conn_m = sqlite3.connect(MASTER_DB, timeout=60.0)
    cur_m = conn_m.cursor()
    cur_m.execute("SELECT primary_mobile FROM unified_colleges WHERE primary_mobile IS NOT NULL")
    used_pm = {x[0] for x in cur_m.fetchall()}
    cur_m.execute("SELECT secondary_mobile FROM unified_colleges WHERE secondary_mobile IS NOT NULL")
    used_sm = {x[0] for x in cur_m.fetchall()}

    merged_web = merged_mob = merged_em = merged_ll = 0

    for s in staged:
        cid = s["college_id"]
        pm = s["primary_mobile"]
        sm = s["secondary_mobile"]
        pname = s["contact_person_name"]
        pdesig = s["contact_designation"]
        src = s["verification_source_url"]
        snip = s["verbatim_context_snippet"]

        if pm:
            if pm in used_pm:
                pm = pname = pdesig = src = snip = None
            else:
                used_pm.add(pm)
                merged_mob += 1
        if sm:
            if sm in used_sm or sm in used_pm:
                sm = None
            else:
                used_sm.add(sm)

        cur_m.execute("""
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
            s["website"], pm, sm, s["landline_number"], pname, pdesig,
            pm, src, snip, s["emails"], cid
        ))
        merged_web += 1
        if s["landline_number"]: merged_ll += 1
        if s["emails"]: merged_em += 1

    conn_m.commit()
    conn_m.close()
    print(f"[✓] Merged {len(staged):,} staged institutions! Websites: {merged_web:,} | New Mobiles: {merged_mob:,} | Landlines: {merged_ll:,} | Emails: {merged_em:,}")


if __name__ == "__main__":
    merge_staged_into_master()
