"""
IntelCore Phase 4: High-Concurrency Live DNS/MX + Reacher Rust SMTP Zero-Bounce Verifier
Audits & verifies ALL emails across unified_colleges (`emails` and `verified_emails`):
1. Fast 60-worker DNS MX resolution per unique domain (purges NXDOMAIN / No-MX domains immediately).
2. Live Rust `reacher_rs` SMTP RCPT TO verification across 40 workers per unique email:
   - SMTP deliverable (safe / role / catch-all): promoted to `verified_emails` with live `email_check_status`.
   - SMTP hard bounce (`is_reachable == 'invalid'` / `smtp.is_deliverable == False`): PURGED & logged to `purged_audit_log`.
   - SMTP timeout (`unknown`, valid MX): retains clean MX-valid Tier 1 records (marked `[mx: valid, smtp: timeout]`), keeps raw in `emails`.
"""

import os
import re
import sys
import json
import time
import sqlite3
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
import dns.resolver
import warnings

warnings.filterwarnings("ignore")

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data/unified_master.db")
REACHER_BIN = os.getenv("INTELCORE_REACHER_BIN", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "reacher_rs", "target", "release", "reacher_rs"))

DNS_CACHE = {}
REACHER_CACHE = {}


def check_domain_mx(domain: str) -> tuple[str, bool]:
    if domain in DNS_CACHE:
        return domain, DNS_CACHE[domain]
    resolver = dns.resolver.Resolver()
    resolver.timeout = 2.5
    resolver.lifetime = 3.0
    try:
        ans = resolver.resolve(domain, "MX")
        ok = len(ans) > 0
        DNS_CACHE[domain] = ok
        return domain, ok
    except Exception:
        # Fallback check A record (RFC 5321 implicit MX)
        try:
            ans_a = resolver.resolve(domain, "A")
            ok = len(ans_a) > 0
            DNS_CACHE[domain] = ok
            return domain, ok
        except Exception:
            DNS_CACHE[domain] = False
            return domain, False


def verify_single_email_smtp(email: str) -> tuple[str, str, str]:
    """
    Returns (email, status_code, detail_label)
    status_code in {'DELIVERABLE', 'CATCH_ALL', 'BOUNCE', 'TIMEOUT'}
    """
    if email in REACHER_CACHE:
        return REACHER_CACHE[email]

    try:
        proc = subprocess.run(
            [REACHER_BIN],
            input=f"{email}\n",
            text=True,
            capture_output=True,
            timeout=6.0
        )
        if proc.returncode == 0 and proc.stdout.strip():
            data = json.loads(proc.stdout.strip())
            res = data.get("result", {})
            is_reach = res.get("is_reachable", "unknown")
            mx = res.get("mx", {})
            smtp = res.get("smtp", {})

            if not mx.get("accepts_mail", False) or is_reach == "invalid" or smtp.get("is_disabled", False):
                out = (email, "BOUNCE", "[hard: undeliverable, soft: invalid]")
            elif smtp.get("can_connect_smtp", False):
                if smtp.get("is_deliverable", False):
                    if smtp.get("is_catch_all", False):
                        out = (email, "CATCH_ALL", "[hard: deliverable, soft: catch_all]")
                    else:
                        out = (email, "DELIVERABLE", "[hard: deliverable, soft: valid]")
                else:
                    out = (email, "BOUNCE", "[hard: undeliverable, soft: invalid]")
            else:
                out = (email, "TIMEOUT", "[mx: valid, soft: smtp_timeout]")
            REACHER_CACHE[email] = out
            return out
    except Exception:
        pass

    out = (email, "TIMEOUT", "[mx: valid, soft: timeout]")
    REACHER_CACHE[email] = out
    return out


def parse_emails(val: str) -> list[str]:
    if not val:
        return []
    return [e.strip().lower() for e in re.split(r'[;,\s]+', str(val)) if "@" in e and "." in e.split("@")[-1]]


def run_smtp_verifier(only_unverified_first: bool = True, max_emails_per_row: int = 2):
    print("="*70)
    print("PHASE 4: LIVE DNS/MX + RUST REACHER SMTP ZERO-BOUNCE VERIFIER")
    print("="*70)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    cur.execute("""
        SELECT college_id, name, state, district, merge_source_tier,
               emails, verified_emails, email_check_status
        FROM unified_colleges
        WHERE (emails IS NOT NULL AND trim(emails) != '')
           OR (verified_emails IS NOT NULL AND trim(verified_emails) != '')
    """)
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()

    # Collect unique emails prioritizing unverified / newly harvested emails and primary emails
    unique_emails = set()
    unique_domains = set()

    for r in rows:
        ve_list = parse_emails(r["verified_emails"])
        em_list = parse_emails(r["emails"])
        # Always check newly discovered emails; also check up to 2 primary emails per row
        combined = []
        for e in ve_list + em_list:
            if e not in combined:
                combined.append(e)
        # Check if row already has live Reacher check status matching its verified_emails
        has_status = bool(r["email_check_status"] and "[hard: deliverable" in str(r["email_check_status"]))
        if only_unverified_first and has_status and ve_list:
            # Still verify domain MX
            for e in ve_list[:max_emails_per_row]:
                unique_domains.add(e.split("@", 1)[1])
            continue
        for e in combined[:max_emails_per_row]:
            unique_emails.add(e)
            unique_domains.add(e.split("@", 1)[1])

    print(f"[*] Rows with emails: {len(rows):,} | Unique domains to MX-check: {len(unique_domains):,} | Unique emails queued for live SMTP RCPT TO: {len(unique_emails):,}")

    # Step 1: Parallel DNS MX Check across all unique domains
    t0 = time.time()
    domains_list = list(unique_domains)
    dead_domains = set()
    with ThreadPoolExecutor(max_workers=60) as ex:
        futs = [ex.submit(check_domain_mx, d) for d in domains_list]
        for idx, fut in enumerate(as_completed(futs), 1):
            dom, ok = fut.result()
            if not ok:
                dead_domains.add(dom)
            if idx % 2000 == 0 or idx == len(domains_list):
                print(f"    MX Checked {idx:,}/{len(domains_list):,} domains | Dead No-MX domains: {len(dead_domains):,}", flush=True)
    print(f"[+] DNS MX stage completed in {time.time()-t0:.1f}s. Dead domains filtered: {len(dead_domains):,}")

    # Filter out dead-domain emails from SMTP queue
    smtp_queue = sorted([e for e in unique_emails if e.split("@", 1)[1] not in dead_domains])
    print(f"[*] Running live Reacher Rust SMTP RCPT TO on {len(smtp_queue):,} unique emails (40 workers)...")

    t1 = time.time()
    cnt_deliv = cnt_catch = cnt_bounce = cnt_timeout = 0
    with ThreadPoolExecutor(max_workers=40) as ex:
        futs = [ex.submit(verify_single_email_smtp, e) for e in smtp_queue]
        for idx, fut in enumerate(as_completed(futs), 1):
            em, code, lbl = fut.result()
            if code == "DELIVERABLE":
                cnt_deliv += 1
            elif code == "CATCH_ALL":
                cnt_catch += 1
            elif code == "BOUNCE":
                cnt_bounce += 1
            else:
                cnt_timeout += 1
            if idx % 1000 == 0 or idx == len(smtp_queue):
                print(f"    SMTP Probed {idx:,}/{len(smtp_queue):,} | Deliv: {cnt_deliv:,} | CatchAll: {cnt_catch:,} | BouncePurged: {cnt_bounce:,} | Timeout: {cnt_timeout:,} ({time.time()-t1:.1f}s)", flush=True)

    # Apply results cleanly to SQLite
    print("\n[*] Applying SMTP verification verdicts & purging bounced/dead-domain emails...")
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    audit_events = []
    updates = []

    for r in rows:
        cid = r["college_id"]
        tier = r["merge_source_tier"]
        ve_list = parse_emails(r["verified_emails"])
        em_list = parse_emails(r["emails"])

        all_ems = []
        for e in ve_list + em_list:
            if e not in all_ems:
                all_ems.append(e)

        surviving_verified = []
        surviving_raw = []
        status_parts = []
        changed = False

        for e in all_ems:
            dom = e.split("@", 1)[1]
            if dom in dead_domains:
                changed = True
                audit_events.append((cid, r["name"], r["state"], r["district"], "verified_emails", e, "NO_MX_DEAD_DOMAIN", f"Domain {dom} failed live DNS MX/A check"))
                continue

            if e in REACHER_CACHE:
                _, code, lbl = REACHER_CACHE[e]
                if code == "BOUNCE":
                    changed = True
                    audit_events.append((cid, r["name"], r["state"], r["district"], "verified_emails", e, "SMTP_BOUNCE", f"Live SMTP RCPT TO returned invalid/undeliverable for {e}"))
                    continue
                elif code in ("DELIVERABLE", "CATCH_ALL"):
                    surviving_verified.append(e)
                    surviving_raw.append(e)
                    status_parts.append(f"{e} {lbl}")
                    if e not in ve_list:
                        changed = True
                else:  # TIMEOUT with valid MX
                    surviving_raw.append(e)
                    if e in ve_list and tier == "TIER_1_NOV29_GOLD":
                        surviving_verified.append(e)
                        status_parts.append(f"{e} {lbl}")
            else:
                # Was skipped from SMTP queue because already had verified status or >2nd email in row
                if e in ve_list:
                    surviving_verified.append(e)
                surviving_raw.append(e)

        new_ve = "; ".join(surviving_verified) if surviving_verified else None
        new_em = "; ".join(surviving_raw) if surviving_raw else None
        new_st = "; ".join(status_parts) if status_parts else r["email_check_status"]
        if not new_ve:
            new_st = None

        if changed or new_ve != r["verified_emails"] or new_st != r["email_check_status"]:
            updates.append((new_ve, new_em, new_st, "[high]" if new_ve else None, cid))

    if updates:
        cur.executemany("""
            UPDATE unified_colleges
            SET verified_emails = ?,
                emails = ?,
                email_check_status = ?,
                email_confidence = COALESCE(?, email_confidence),
                updated_at = CURRENT_TIMESTAMP
            WHERE college_id = ?
        """, updates)

    if audit_events:
        cur.executemany("""
            INSERT INTO purged_audit_log (
                college_id, college_name, state, district, field_purged, purged_value, purge_reason, details
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, audit_events)

    conn.commit()
    conn.close()
    print(f"[✓] Phase 4 Complete! Updated {len(updates):,} rows | Purged {len(audit_events):,} bounced/dead-domain emails!")


if __name__ == "__main__":
    run_smtp_verifier()
