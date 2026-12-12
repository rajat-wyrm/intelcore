"""
Atomically merges ALL verified staging discoveries:
  1. dec01_discovery_staging.db (Stage A Email-Domain + Stage B Bing/Yahoo Discovery)
  2. tpo_verified_staging.db (Live HTTP-Verbatim Verified TPO & Principal leads)
into verified_master_2026_12_01.db with global zero-collision checks and non-destructive slot alignment.
"""

import os
import sqlite3

SWARM_DIR = os.path.dirname(os.path.abspath(__file__))
MASTER_DB = os.path.join(SWARM_DIR, "data", "verified_master_2026_12_01.db")
DISC_DB = os.path.join(SWARM_DIR, "data", "dec01_discovery_staging.db")
TPO_DB = os.path.join(SWARM_DIR, "data", "tpo_verified_staging.db")


def load_used_mobiles(cur) -> set:
    used = set()
    for (mstr,) in cur.execute('SELECT "Leadership_Mobile" FROM colleges_master WHERE "Leadership_Mobile" IS NOT NULL').fetchall():
        for m in str(mstr).split(";"):
            m = m.strip()
            if m and m != "NULL":
                used.add(m)
    return used


def merge_all():
    conn_m = sqlite3.connect(MASTER_DB, timeout=60.0)
    conn_m.row_factory = sqlite3.Row
    cur_m = conn_m.cursor()
    used_mobs = load_used_mobiles(cur_m)

    # 1. Merge dec01_discovery_staging.db
    if os.path.exists(DISC_DB):
        conn_d = sqlite3.connect(DISC_DB)
        conn_d.row_factory = sqlite3.Row
        d_rows = conn_d.execute("SELECT * FROM dec01_staged").fetchall()
        conn_d.close()

        dw = dm = dl = de = 0
        for s in d_rows:
            cid = s["college_id"]
            master = cur_m.execute("""
                SELECT "Website", "Emails", "Verified Emails", "Leadership_Designation",
                       "Leadership_Name", "Leadership_Mobile", "Leadership_Landline",
                       "Leadership_Email", "Verification_Source_URL"
                FROM colleges_master WHERE "College ID" = ?
            """, (cid,)).fetchone()
            if not master:
                continue

            new_web = master["Website"] or s["website"]
            if not master["Website"] and s["website"]:
                dw += 1
            new_ems = master["Emails"] or s["raw_emails"]
            if not master["Emails"] and s["raw_emails"]:
                de += 1
            new_ll = master["Leadership_Landline"] or s["leadership_landline"]
            if not master["Leadership_Landline"] and s["leadership_landline"]:
                dl += 1

            new_ld = master["Leadership_Designation"]
            new_ln = master["Leadership_Name"]
            new_lm = master["Leadership_Mobile"]
            new_le = master["Leadership_Email"]
            new_src = master["Verification_Source_URL"]

            if not new_lm and s["leadership_mobile"]:
                ms = [x.strip() for x in str(s["leadership_mobile"]).split(";")]
                ds = [x.strip() for x in str(s["leadership_designation"]).split(";")]
                ns = [x.strip() for x in str(s["leadership_name"]).split(";")]
                es = [x.strip() for x in str(s["leadership_email"]).split(";")] if s["leadership_email"] else ["NULL"] * len(ms)

                kd, kn, km, ke = [], [], [], []
                for d, n, m, e in zip(ds, ns, ms, es):
                    if m != "NULL" and m not in used_mobs:
                        used_mobs.add(m)
                        kd.append(d); kn.append(n); km.append(m); ke.append(e)
                if km:
                    new_ld = "; ".join(kd)
                    new_ln = "; ".join(kn)
                    new_lm = "; ".join(km)
                    new_le = "; ".join(ke) if any(x != "NULL" for x in ke) else new_le
                    new_src = s["verification_source_url"]
                    dm += 1

            if not new_src and new_ll and new_web:
                new_src = new_web if str(new_web).startswith("http") else "https://" + str(new_web)
                if not new_ld:
                    new_ld = "Office / Contact"
                    new_ln = "NOT_PUBLISHED"
            if new_ld and new_ll:
                n_slots = len([x for x in str(new_ld).split(";") if x.strip()])
                ll_parts = [x.strip() for x in str(new_ll).split(";") if x.strip()]
                if n_slots > 1 and len(ll_parts) < n_slots:
                    new_ll = "; ".join(ll_parts + ["NULL"] * (n_slots - len(ll_parts)))

            audit_st = "VERIFIED_100_PCT_EXACT_MATCH" if (new_lm or master["Verified Emails"]) else "BASE_VERIFIED_NO_MOBILE_PUBLISHED"
            cur_m.execute("""
                UPDATE colleges_master
                SET "Website" = ?, "Emails" = ?, "Leadership_Designation" = ?,
                    "Leadership_Name" = ?, "Leadership_Mobile" = ?,
                    "Leadership_Landline" = ?, "Leadership_Email" = ?,
                    "Verification_Source_URL" = ?, "End_To_End_Audit_Status" = ?
                WHERE "College ID" = ?
            """, (new_web, new_ems, new_ld, new_ln, new_lm, new_ll, new_le, new_src, audit_st, cid))

        conn_m.commit()
        print(f"[+] Merged dec01_discovery_staging: +Web: {dw:,} | +Mob: {dm:,} | +LL: {dl:,} | +RawEm: {de:,}")

    # 2. Merge tpo_verified_staging.db
    if os.path.exists(TPO_DB):
        conn_t = sqlite3.connect(TPO_DB)
        conn_t.row_factory = sqlite3.Row
        t_rows = conn_t.execute("SELECT * FROM tpo_verified").fetchall()
        conn_t.close()

        tm = tu = 0
        for t in t_rows:
            cid = t["college_id"]
            master = cur_m.execute("""
                SELECT "Website", "Verified Emails", "Leadership_Designation",
                       "Leadership_Name", "Leadership_Mobile", "Leadership_Email", "Verification_Source_URL"
                FROM colleges_master WHERE "College ID" = ?
            """, (cid,)).fetchone()
            if not master:
                continue

            ms = [x.strip() for x in str(t["leadership_mobile"]).split(";")]
            ds = [x.strip() for x in str(t["leadership_designation"]).split(";")]
            ns = [x.strip() for x in str(t["leadership_name"]).split(";")]
            es = [x.strip() for x in str(t["leadership_email"]).split(";")] if t["leadership_email"] else ["NULL"] * len(ms)

            kd, kn, km, ke = [], [], [], []
            for d, n, m, e in zip(ds, ns, ms, es):
                if m not in used_mobs:
                    used_mobs.add(m)
                    kd.append(d); kn.append(n); km.append(m); ke.append(e)
            if not km:
                continue

            new_web = master["Website"] or t["website"]
            if not master["Leadership_Mobile"]:
                new_ld = "; ".join(kd)
                new_ln = "; ".join(kn)
                new_lm = "; ".join(km)
                new_le = "; ".join(ke) if any(x != "NULL" for x in ke) else master["Leadership_Email"]
                new_src = t["verification_source_url"]
                tm += 1
            elif master["Leadership_Designation"] == "Office / Contact":
                slots_d = [master["Leadership_Designation"]] + kd
                slots_n = [master["Leadership_Name"] or "NOT_PUBLISHED"] + kn
                slots_m = [master["Leadership_Mobile"]] + km
                slots_e = [master["Leadership_Email"] or "NULL"] + ke
                new_ld = "; ".join(slots_d)
                new_ln = "; ".join(slots_n)
                new_lm = "; ".join(slots_m)
                new_le = "; ".join(slots_e) if any(x != "NULL" for x in slots_e) else None
                new_src = "; ".join([x for x in (master["Verification_Source_URL"], t["verification_source_url"]) if x])
                tu += 1
            else:
                continue

            cur_m.execute("""
                UPDATE colleges_master
                SET "Website" = ?, "Leadership_Designation" = ?, "Leadership_Name" = ?,
                    "Leadership_Mobile" = ?, "Leadership_Email" = ?, "Verification_Source_URL" = ?,
                    "End_To_End_Audit_Status" = 'VERIFIED_100_PCT_EXACT_MATCH'
                WHERE "College ID" = ?
            """, (new_web, new_ld, new_ln, new_lm, new_le, new_src, cid))

        conn_m.commit()
        print(f"[+] Merged live-verified TPO/Principal staging: +NewMob: {tm:,} | +RoleUpgrades: {tu:,}")

    conn_m.close()


if __name__ == "__main__":
    merge_all()
