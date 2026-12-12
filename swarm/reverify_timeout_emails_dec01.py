"""
Gentle Rust Reacher SMTP retry pass targeting ONLY institutions whose Emails
timed out during high-concurrency port-25 bursts (@20 workers, 9.5s timeout).
"""

import os
import sqlite3
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import subprocess

SWARM_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SWARM_DIR)

from smtp_verify_dec01_master import check_domain_mx, parse_emails, DB_PATH, REACHER_BIN


def probe_gentle(email: str) -> tuple[str, str, str]:
    try:
        proc = subprocess.run(
            [REACHER_BIN],
            input=f"{email}\n",
            text=True,
            capture_output=True,
            timeout=9.5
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


def run_gentle_retry():
    print("=" * 75)
    print("GENTLE RUST REACHER SMTP RETRY ON TIMEOUT / UNVERIFIED INSTITUTIONS")
    print("=" * 75)
    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    conn.row_factory = sqlite3.Row
    rows = [
        dict(r)
        for r in conn.execute("""
            SELECT "College ID" as cid, "Emails" as emails
            FROM colleges_master
            WHERE "Emails" IS NOT NULL AND trim("Emails") != ''
              AND "Verified Emails" IS NULL
              AND ("Email Check Status" IS NULL OR "Email Check Status" LIKE '%timeout%')
        """).fetchall()
    ]
    conn.close()

    unique_ems = set()
    for r in rows:
        for e in parse_emails(r["emails"])[:3]:
            unique_ems.add(e)
    doms = list({e.split("@", 1)[1] for e in unique_ems})
    dead_doms = set()
    with ThreadPoolExecutor(max_workers=50) as ex:
        for f in as_completed([ex.submit(check_domain_mx, d) for d in doms]):
            d, ok = f.result()
            if not ok:
                dead_doms.add(d)

    queue = sorted([e for e in unique_ems if e.split("@", 1)[1] not in dead_doms])
    print(f"[*] Target rows: {len(rows):,} | Unique domains: {len(doms):,} (no-MX: {len(dead_doms):,}) | Gentle SMTP queue: {len(queue):,} (@20 workers)")
    if not queue:
        return

    results = {}
    for e in unique_ems:
        if e.split("@", 1)[1] in dead_doms:
            results[e] = ("BOUNCE", "[hard: undeliverable, no_mx]")

    t0 = time.time()
    dc = cc = bc = tc = 0
    with ThreadPoolExecutor(max_workers=20) as ex:
        futs = [ex.submit(probe_gentle, e) for e in queue]
        for idx, fut in enumerate(as_completed(futs), 1):
            em, code, tag = fut.result()
            results[em] = (code, tag)
            if code == "DELIVERABLE": dc += 1
            elif code == "CATCH_ALL": cc += 1
            elif code == "BOUNCE": bc += 1
            else: tc += 1
            if idx % 500 == 0 or idx == len(queue):
                print(f"    Gentle Probed {idx:,}/{len(queue):,} | Deliv: {dc:,} | CatchAll: {cc:,} | Bounced: {bc:,} | Timeout: {tc:,} ({time.time()-t0:.1f}s)", flush=True)

    conn = sqlite3.connect(DB_PATH, timeout=60.0)
    cur = conn.cursor()
    promoted = 0
    updates = []
    for r in rows:
        ems = parse_emails(r["emails"])[:3]
        deliv = [e for e in ems if results.get(e, ("", ""))[0] == "DELIVERABLE"]
        stats = [f"{e} {results[e][1]}" for e in ems if e in results]
        if deliv:
            promoted += 1
            updates.append((", ".join(deliv), "[high]", "; ".join(stats), "VERIFIED_100_PCT_EXACT_MATCH", r["cid"]))
        elif stats:
            updates.append((None, None, "; ".join(stats), None, r["cid"]))

    for ve, conf, st, aud, cid in updates:
        if ve:
            cur.execute("""
                UPDATE colleges_master
                SET "Verified Emails" = ?, "Email Confidence" = COALESCE("Email Confidence", ?),
                    "Email Check Status" = ?, "End_To_End_Audit_Status" = ?
                WHERE "College ID" = ?
            """, (ve, conf, st, aud, cid))
        else:
            cur.execute('UPDATE colleges_master SET "Email Check Status" = ? WHERE "College ID" = ?', (st, cid))
    conn.commit()
    conn.close()
    print(f"[✓] Gentle SMTP Recovery Complete! Newly Promoted Deliverable Institutions: +{promoted:,}")


if __name__ == "__main__":
    run_gentle_retry()
