"""
IntelCore Reverse Leadership Cellular Harvester (Wing B)
Crawls from highest college_id downwards (DESC).
Synchronizes with SQLite WAL dynamically, ensuring zero duplicate collision with Wing A.
Integrated with dynamic in-page contact link discovery and network circuit breaker.
"""

import os
import sys
import time
import sqlite3
from concurrent.futures import ThreadPoolExecutor, as_completed

SWARM_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SWARM_DIR)

from leadership_mobile_harvester import (
    DB_PATH, crawl_college, update_db, export_all, ensure_online
)

def run_reverse_harvester(batch_size: int = 100, workers: int = 20):
    print("[*] Launching Wing B Reverse Leadership Cellular Harvester...")
    ensure_online()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute("""
        SELECT * FROM unified_colleges
        WHERE website IS NOT NULL 
          AND trim(website) != ''
          AND primary_mobile IS NULL
        ORDER BY college_id DESC
    """)
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()

    total = len(rows)
    print(f"[*] Total target colleges for Wing B (Reverse): {total:,}")

    num_batches = (total + batch_size - 1) // batch_size
    total_found = 0

    for b in range(num_batches):
        batch = rows[b * batch_size : (b + 1) * batch_size]
        
        # Check SQLite to avoid re-crawling any ID processed by Wing A in the meantime
        conn_check = sqlite3.connect(DB_PATH)
        cur_check = conn_check.cursor()
        cids = [r["college_id"] for r in batch]
        placeholders = ",".join("?" * len(cids))
        cur_check.execute(f"SELECT college_id FROM unified_colleges WHERE college_id IN ({placeholders}) AND primary_mobile IS NOT NULL", cids)
        already_done = {r[0] for r in cur_check.fetchall()}
        conn_check.close()

        filtered_batch = [r for r in batch if r["college_id"] not in already_done]
        if not filtered_batch:
            continue

        start_time = time.time()
        print(f"\n[>] Wing B Harvester Batch {b + 1}/{num_batches} ({len(filtered_batch)} colleges)...")

        results = []
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {executor.submit(crawl_college, r): r for r in filtered_batch}
            for fut in as_completed(futures):
                try:
                    res = fut.result()
                    if res.get("primary_mobile"):
                        results.append(res)
                except Exception:
                    pass

        batch_found = len(results)
        total_found += batch_found
        if results:
            update_db(results)

        elapsed = time.time() - start_time
        print(f"[+] Wing B Batch completed in {elapsed:.1f}s | Cellular Leads Discovered: {batch_found} | Cumulative: {total_found:,}")

        if (b + 1) % 10 == 0:
            export_all()

if __name__ == "__main__":
    run_reverse_harvester()
