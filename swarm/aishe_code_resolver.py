"""
IntelCore Direct AISHE Code Resolver
Queries the live official endpoint `search-institute-by-aishe-or-name`
for all institutions missing Website that have standard AISHE codes (C-*, S-*, U-*).
Updates `aishe_official_registry` and `unified_colleges` in real-time.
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

def query_aishe_direct(acode: str) -> dict:
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE

    enc = encrypt_aishe(acode)
    url = f"https://pdf.aishe.nic.in/aisheinstitutemanagement/apis/search-institute-by-aishe-or-name?searchText={urllib.parse.quote(enc)}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0.0.0 Safari/537.36",
        "Origin": "https://dashboard.aishe.gov.in",
        "Referer": "https://dashboard.aishe.gov.in/"
    }

    req = urllib.request.Request(url, headers=headers)
    for attempt in range(2):
        try:
            resp = urllib.request.urlopen(req, context=ctx, timeout=6)
            data = json.loads(resp.read().decode("utf-8"))
            items = data.get("masterResponse", [])
            for it in items:
                if it.get("aisheCode", "").strip() == acode.strip():
                    raw_w = it.get("website") or ""
                    # If multiple URLs separated by spaces, take the first valid one
                    tokens = [t.strip() for t in raw_w.split() if "." in t]
                    clean_w = tokens[0] if tokens else None
                    if clean_w and not clean_w.startswith("http"):
                        clean_w = "http://" + clean_w
                    return {
                        "aishe_code": acode.strip(),
                        "name": it.get("name"),
                        "website": clean_w,
                        "address": it.get("address"),
                        "state": it.get("state"),
                        "district": it.get("district")
                    }
        except Exception:
            time.sleep(0.3)
    return None

def run_resolver(batch_size: int = 100, workers: int = 16):
    print("[*] Launching Direct AISHE Code Resolver for Missing Websites...")
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("""
        SELECT aishe_code FROM unified_colleges
        WHERE (website IS NULL OR trim(website) = '')
          AND (aishe_code LIKE 'C-%' OR aishe_code LIKE 'S-%' OR aishe_code LIKE 'U-%')
        GROUP BY aishe_code
    """)
    codes = [r[0] for r in cur.fetchall()]
    conn.close()

    total = len(codes)
    print(f"[*] Total un-resolved standard AISHE codes: {total:,}")

    num_batches = (total + batch_size - 1) // batch_size
    resolved_count = 0

    for b in range(num_batches):
        batch = codes[b * batch_size : (b + 1) * batch_size]
        start_time = time.time()
        
        results = []
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {executor.submit(query_aishe_direct, acode): acode for acode in batch}
            for fut in as_completed(futures):
                try:
                    res = fut.result()
                    if res and res.get("website"):
                        results.append(res)
                except Exception:
                    pass

        batch_resolved = len(results)
        resolved_count += batch_resolved

        if results:
            conn = sqlite3.connect(DB_PATH)
            cur = conn.cursor()
            for r in results:
                cur.execute("""
                    UPDATE unified_colleges
                    SET website = COALESCE(?, website)
                    WHERE aishe_code = ? AND (website IS NULL OR trim(website) = '')
                """, (r["website"], r["aishe_code"]))
            conn.commit()
            conn.close()

        elapsed = time.time() - start_time
        print(f"[+] Resolver Batch {b + 1}/{num_batches} | Websites Resolved: {batch_resolved} | Cumulative: {resolved_count:,} ({elapsed:.1f}s)")

    print(f"[✓] Direct Resolver Finished! Total New Websites: {resolved_count:,}")

if __name__ == "__main__":
    run_resolver()
