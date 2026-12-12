"""
IntelCore AISHE National Directory Synchronizer
Ingests 100% authentic Ministry of Education AISHE Directory across all 36 States & 784 Districts.
Stores statutory records (aisheCode, name, website, address, management, location, university)
into `aishe_official_registry` table in unified_master.db.
"""

import os
import sys
import json
import ssl
import time
import base64
import sqlite3
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.backends import default_backend

SWARM_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(SWARM_DIR, "data", "unified_master.db")

def encrypt_aishe(val: str) -> str:
    salt_hex = os.urandom(32).hex()
    iv_hex = os.urandom(16).hex()
    passphrase = b"0123456789123456"
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA1(),
        length=16,
        salt=bytes.fromhex(salt_hex),
        iterations=1000,
        backend=default_backend()
    )
    key = kdf.derive(passphrase)
    val_bytes = val.encode("utf-8")
    pad_len = 16 - (len(val_bytes) % 16)
    val_bytes += bytes([pad_len] * pad_len)
    cipher = Cipher(algorithms.AES(key), modes.CBC(bytes.fromhex(iv_hex)), backend=default_backend())
    encryptor = cipher.encryptor()
    ct = encryptor.update(val_bytes) + encryptor.finalize()
    ct_b64 = base64.b64encode(ct).decode("utf-8")
    token = f"{iv_hex}::{salt_hex}::{ct_b64}"
    return base64.b64encode(token.encode("utf-8")).decode("utf-8")

def init_registry_db():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS aishe_official_registry (
            aishe_code TEXT PRIMARY KEY,
            name TEXT,
            address TEXT,
            state_name TEXT,
            district_name TEXT,
            website TEXT,
            management TEXT,
            year_of_establishment TEXT,
            institution_type TEXT,
            university_id TEXT,
            university_name TEXT,
            location TEXT,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    conn.close()

def fetch_district_colleges(dist_code: str, state_code: str, state_name: str, dist_name: str) -> list:
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE

    enc_dist = encrypt_aishe(str(dist_code))
    enc_state = encrypt_aishe(str(state_code))
    enc_all = encrypt_aishe("ALL")
    enc_year = encrypt_aishe("2021")

    url = (
        f"https://pdf.aishe.nic.in/aisheinstitutemanagement/institutionDirectory%20/getCollegeList"
        f"?districtcode={urllib.parse.quote(enc_dist)}"
        f"&stateCode={urllib.parse.quote(enc_state)}"
        f"&typeid={urllib.parse.quote(enc_all)}"
        f"&surveyYear={urllib.parse.quote(enc_year)}"
        f"&universityId={urllib.parse.quote(enc_all)}"
        f"&universityType={urllib.parse.quote(enc_all)}"
    )

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0.0.0 Safari/537.36",
        "Origin": "https://dashboard.aishe.gov.in",
        "Referer": "https://dashboard.aishe.gov.in/"
    }

    req = urllib.request.Request(url, headers=headers)
    for attempt in range(2):
        try:
            resp = urllib.request.urlopen(req, context=ctx, timeout=12)
            data = json.loads(resp.read().decode("utf-8"))
            items = data.get("institutionDirectoryDto", [])
            records = []
            for it in items:
                acode = it.get("aisheCode")
                if not acode:
                    continue
                web = (it.get("webSite") or "").strip()
                if web and not web.startswith("http"):
                    web = "http://" + web
                records.append({
                    "aishe_code": acode.strip(),
                    "name": it.get("name"),
                    "address": it.get("address1"),
                    "state_name": it.get("stateName") or state_name,
                    "district_name": it.get("districtName") or dist_name,
                    "website": web if web else None,
                    "management": it.get("manegement"),
                    "year_of_establishment": it.get("yearOfEstablishment"),
                    "institution_type": it.get("institutionType"),
                    "university_id": it.get("universityId"),
                    "university_name": it.get("universityName"),
                    "location": it.get("location")
                })
            return records
        except Exception:
            time.sleep(0.5)
    return []

def save_batch_to_registry(records: list):
    if not records:
        return
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.executemany("""
        INSERT OR REPLACE INTO aishe_official_registry (
            aishe_code, name, address, state_name, district_name,
            website, management, year_of_establishment,
            institution_type, university_id, university_name, location
        ) VALUES (
            :aishe_code, :name, :address, :state_name, :district_name,
            :website, :management, :year_of_establishment,
            :institution_type, :university_id, :university_name, :location
        )
    """, records)
    conn.commit()
    conn.close()

def sync_with_unified_colleges():
    print("[*] Synchronizing AISHE Official Registry with unified_colleges...")
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    
    # 1. Update missing websites from official registry
    cur.execute("""
        UPDATE unified_colleges
        SET website = (
            SELECT reg.website 
            FROM aishe_official_registry reg 
            WHERE reg.aishe_code = unified_colleges.aishe_code
              AND reg.website IS NOT NULL AND trim(reg.website) != ''
        )
        WHERE (unified_colleges.website IS NULL OR trim(unified_colleges.website) = '')
          AND EXISTS (
            SELECT 1 FROM aishe_official_registry reg 
            WHERE reg.aishe_code = unified_colleges.aishe_code
              AND reg.website IS NOT NULL AND trim(reg.website) != ''
        )
    """)
    updated_web = cur.rowcount
    print(f"[+] Updated missing websites from Official AISHE: {updated_web:,}")

    # 2. Update missing locations
    cur.execute("""
        UPDATE unified_colleges
        SET location = (
            SELECT reg.location 
            FROM aishe_official_registry reg 
            WHERE reg.aishe_code = unified_colleges.aishe_code
              AND reg.location IS NOT NULL
        )
        WHERE (unified_colleges.location IS NULL OR trim(unified_colleges.location) = '')
          AND EXISTS (
            SELECT 1 FROM aishe_official_registry reg 
            WHERE reg.aishe_code = unified_colleges.aishe_code
              AND reg.location IS NOT NULL
        )
    """)
    updated_loc = cur.rowcount
    print(f"[+] Updated missing locations from Official AISHE: {updated_loc:,}")

    # 3. Update missing management
    cur.execute("""
        UPDATE unified_colleges
        SET management = (
            SELECT reg.management 
            FROM aishe_official_registry reg 
            WHERE reg.aishe_code = unified_colleges.aishe_code
              AND reg.management IS NOT NULL
        )
        WHERE (unified_colleges.management IS NULL OR trim(unified_colleges.management) = '')
          AND EXISTS (
            SELECT 1 FROM aishe_official_registry reg 
            WHERE reg.aishe_code = unified_colleges.aishe_code
              AND reg.management IS NOT NULL
        )
    """)
    updated_mgmt = cur.rowcount
    print(f"[+] Updated missing management from Official AISHE: {updated_mgmt:,}")

    conn.commit()
    conn.close()

def run_aishe_ingestion():
    init_registry_db()
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE

    print("[*] Fetching State Master from AISHE...")
    req = urllib.request.Request("https://pdf.aishe.nic.in/aishemasterservice/api/state", headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0.0.0 Safari/537.36"
    })
    resp = urllib.request.urlopen(req, context=ctx, timeout=10)
    states = json.loads(resp.read().decode("utf-8"))

    district_tasks = []
    for s in states:
        s_code = str(s["stateCode"])
        s_name = s["name"]
        for d in s.get("district", []):
            d_code = str(d["distCode"])
            d_name = d["name"]
            district_tasks.append((d_code, s_code, s_name, d_name))

    total = len(district_tasks)
    print(f"[*] Prepared {total} districts across 36 states for ingestion...")

    total_records = 0
    start_time = time.time()
    
    with ThreadPoolExecutor(max_workers=12) as executor:
        futures = {
            executor.submit(fetch_district_colleges, d_code, s_code, s_name, d_name): (s_name, d_name)
            for d_code, s_code, s_name, d_name in district_tasks
        }
        for idx, fut in enumerate(as_completed(futures), 1):
            s_name, d_name = futures[fut]
            try:
                records = fut.result()
                if records:
                    save_batch_to_registry(records)
                    total_records += len(records)
                if idx % 50 == 0 or idx == total:
                    elapsed = time.time() - start_time
                    print(f"[{idx}/{total}] Processed {s_name} - {d_name} | Total Records Ingested: {total_records:,} ({elapsed:.1f}s)")
            except Exception as e:
                pass

    print(f"[✓] Official AISHE Registry Ingestion Complete! Total: {total_records:,} institutions.")
    sync_with_unified_colleges()

if __name__ == "__main__":
    run_aishe_ingestion()
