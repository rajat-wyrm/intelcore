"""
IntelCore Swarm Autonomous Sharded Daemon
Runs continuously in background across all 85,472 rows:
- Shards partitioned by chunks of 250 rows
- Multi-threaded workers per shard (16 concurrent threads)
- Checkpoints directly to SQLite WAL progress database
- Continuous sync to exports/Final_Sorted_Master_College_Intelligence_85k.xlsx
"""

import os
import sys
import time
import sqlite3
import pandas as pd
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed

SWARM_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, SWARM_DIR)

from swarm_runner import process_single_row, save_batch_to_sqlite, init_db, DB_PATH

RAW_PARQUET = os.path.join(SWARM_DIR, "data", "colleges_raw.parquet")
SHARD_DIR = os.path.join(SWARM_DIR, "shards")
EXCEL_OUTPUT = os.path.join(os.getenv("INTELCORE_EXPORTS_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exports")), "Final_Sorted_Master_College_Intelligence_85k.xlsx")
CSV_OUTPUT = os.path.join(os.getenv("INTELCORE_EXPORTS_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exports")), "Final_Sorted_Master_College_Intelligence_85k.csv")

SHARD_SIZE = 250
WORKERS = 32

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

def export_master_deliverables():
    conn = sqlite3.connect(DB_PATH)
    df = pd.read_sql_query("SELECT * FROM enriched_colleges ORDER BY college_id ASC", conn)
    conn.close()
    
    if len(df) == 0:
        return
        
    df.to_csv(CSV_OUTPUT, index=False)
    with pd.ExcelWriter(EXCEL_OUTPUT, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="Master Enriched Intelligence", index=False)
        # Tab for mobile-rich outreach
        mobile_df = df[df["primary_mobile"].notna()]
        if len(mobile_df) > 0:
            mobile_df.to_excel(writer, sheet_name="Direct Mobile Leads", index=False)
            
    print(f"[*] [SYNC] Refreshed master Excel & CSV with {len(df):,} processed institutions.")

def run_continuous_swarm():
    init_db()
    os.makedirs(SHARD_DIR, exist_ok=True)
    
    print("[*] Loading master dataset from Parquet...")
    full_df = pd.read_parquet(RAW_PARQUET)
    total_records = len(full_df)
    print(f"[*] Total master records: {total_records:,}")
    
    processed_ids = get_processed_ids()
    print(f"[*] Already completed records: {len(processed_ids):,}")
    
    # Filter pending records
    pending_df = full_df[~full_df["College ID"].isin(processed_ids)]
    print(f"[*] Remaining records to enrich: {len(pending_df):,}")
    
    pending_records = pending_df.to_dict(orient="records")
    total_shards = (len(pending_records) + SHARD_SIZE - 1) // SHARD_SIZE
    
    for shard_idx in range(total_shards):
        shard_data = pending_records[shard_idx * SHARD_SIZE : (shard_idx + 1) * SHARD_SIZE]
        shard_start_time = time.time()
        print(f"\n[>] Launching Shard {shard_idx + 1}/{total_shards} ({len(shard_data)} colleges) with {WORKERS} threads...")
        
        shard_results = []
        with ThreadPoolExecutor(max_workers=WORKERS) as executor:
            futures = {executor.submit(process_single_row, row): row for row in shard_data}
            for future in as_completed(futures):
                try:
                    res = future.result()
                    shard_results.append(res)
                except Exception as e:
                    print(f"[!] Worker exception: {e}")
                    
        # Persist shard to SQLite WAL
        save_batch_to_sqlite(shard_results)
        
        # Save Parquet shard file
        shard_df = pd.DataFrame(shard_results)
        shard_file = os.path.join(SHARD_DIR, f"shard_{shard_idx+1:05d}.parquet")
        shard_df.to_parquet(shard_file, index=False)
        
        shard_elapsed = time.time() - shard_start_time
        print(f"[+] Completed Shard {shard_idx + 1}/{total_shards} in {shard_elapsed:.1f}s ({len(shard_results)} colleges).")
        
        # Continuous master Excel/CSV sync every 2 shards
        if (shard_idx + 1) % 2 == 0 or (shard_idx + 1) == total_shards:
            export_master_deliverables()

if __name__ == "__main__":
    run_continuous_swarm()
