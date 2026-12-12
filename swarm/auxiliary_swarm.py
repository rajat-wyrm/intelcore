"""
IntelCore Reverse-Batch Auxiliary Engine (Worker Wing B)
Processes master dataset backwards (from row 85,472 towards the center)
while Worker Wing A processes forward (from row 1 onwards).
Double throughput, zero lock contention, SQLite WAL concurrent writes.
"""

import os
import sys
import time
import sqlite3
import pandas as pd
from concurrent.futures import ThreadPoolExecutor, as_completed

SWARM_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, SWARM_DIR)

from swarm_runner import process_single_row, save_batch_to_sqlite, init_db, DB_PATH

RAW_PARQUET = os.path.join(SWARM_DIR, "data", "colleges_raw.parquet")
SHARD_DIR = os.path.join(SWARM_DIR, "shards")

SHARD_SIZE = 250
WORKERS = 16

def get_processed_ids() -> set:
    if not os.path.exists(DB_PATH):
        return set()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    try:
        cur.execute("SELECT college_id FROM enriched_colleges")
        ids = {r[0] for r in cur.fetchall()}
    except Exception:
        ids = set()
    conn.close()
    return ids

def run_reverse_swarm():
    init_db()
    full_df = pd.read_parquet(RAW_PARQUET)
    
    # Reverse slice
    reversed_df = full_df.iloc[::-1].reset_index(drop=True)
    
    processed_ids = get_processed_ids()
    pending_df = reversed_df[~reversed_df["College ID"].isin(processed_ids)]
    print(f"[*] [WING B - REVERSE SWARM] Remaining records from tail: {len(pending_df):,}")
    
    pending_records = pending_df.to_dict(orient="records")
    total_shards = (len(pending_records) + SHARD_SIZE - 1) // SHARD_SIZE
    
    for shard_idx in range(total_shards):
        # Refresh processed_ids dynamically so Wing B never re-processes anything Wing A finished
        processed_ids = get_processed_ids()
        shard_slice = [r for r in pending_records[shard_idx * SHARD_SIZE : (shard_idx + 1) * SHARD_SIZE] if r["College ID"] not in processed_ids]
        
        if not shard_slice:
            continue
            
        print(f"\n[>] [WING B] Processing Reverse Shard {shard_idx + 1}/{total_shards} ({len(shard_slice)} colleges) with {WORKERS} threads...")
        shard_start_time = time.time()
        
        shard_results = []
        with ThreadPoolExecutor(max_workers=WORKERS) as executor:
            futures = {executor.submit(process_single_row, row): row for row in shard_slice}
            for future in as_completed(futures):
                try:
                    res = future.result()
                    shard_results.append(res)
                except Exception as e:
                    pass
                    
        save_batch_to_sqlite(shard_results)
        shard_elapsed = time.time() - shard_start_time
        print(f"[+] [WING B] Completed Reverse Shard {shard_idx + 1}/{total_shards} in {shard_elapsed:.1f}s.")

if __name__ == "__main__":
    run_reverse_swarm()
