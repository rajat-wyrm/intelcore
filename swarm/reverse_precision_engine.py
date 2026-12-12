"""
IntelCore Reverse Precision Swarm Daemon (Wing B)
Runs from tail (college_id descending) towards the center simultaneously
with Forward Precision Swarm (Wing A).
Features:
- Full humanized browser profile rotation (Chrome 131, Firefox 133, Safari on macOS)
- Dynamic Client Hints (Sec-Ch-Ua, Sec-Ch-Ua-Platform, Sec-Ch-Ua-Mobile)
- Optimal human micro-jitter (120ms to 350ms)
- Precision domain discovery via local SearXNG (127.0.0.1:8888)
- Zero duplicate bleed over SQLite WAL
"""

import os
import re
import sys
import time
import json
import sqlite3
import random
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
import httpx
from bs4 import BeautifulSoup

SWARM_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, SWARM_DIR)

from precision_engine import (
    process_institution, update_db, UNIFIED_DB,
    get_humanized_headers, WORKERS
)

def run_reverse_precision():
    print("[*] Launching Wing B Reverse Humanized Precision Swarm...")
    conn = sqlite3.connect(UNIFIED_DB)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    # Reverse order: college_id DESC
    cur.execute("SELECT * FROM unified_colleges WHERE primary_mobile IS NULL ORDER BY college_id DESC")
    pending = [dict(r) for r in cur.fetchall()]
    conn.close()

    total = len(pending)
    print(f"[*] [WING B] Total reverse queue: {total:,}")

    batch_size = 150
    for i in range(0, total, batch_size):
        # Refresh dynamic state to prevent overlap with Wing A
        conn = sqlite3.connect(UNIFIED_DB)
        cur = conn.cursor()
        cur.execute("SELECT college_id FROM unified_colleges WHERE primary_mobile IS NOT NULL")
        finished_ids = {r[0] for r in cur.fetchall()}
        conn.close()

        chunk = [r for r in pending[i : i + batch_size] if r["college_id"] not in finished_ids]
        if not chunk:
            continue

        start = time.time()
        print(f"\n[>] [WING B] Reverse Batch {i//batch_size + 1}/{(total+batch_size-1)//batch_size} ({len(chunk)} colleges)...")

        results = []
        with ThreadPoolExecutor(max_workers=WORKERS) as executor:
            futures = {executor.submit(process_institution, dict(r)): r for r in chunk}
            for fut in as_completed(futures):
                try:
                    results.append(fut.result())
                except Exception:
                    pass

        update_db(results)
        mobiles_found = sum(1 for r in results if r.get("primary_mobile"))
        elapsed = time.time() - start
        print(f"[+] [WING B] Batch completed in {elapsed:.1f}s. Mobiles discovered: {mobiles_found}")

if __name__ == "__main__":
    run_reverse_precision()
