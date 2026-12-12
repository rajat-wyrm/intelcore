"""
IntelCore Storage - SQLite Transactional Vault.
Local high-concurrency WAL database for persistent caching:
- search_queries: Raw JSON results per query
- crawled_pages: Clean text & Markdown per URL
- extracted_proofs: Proven decision-makers & evidence
- audit_log: Verifiable timestamped event history
"""

import os
import sqlite3
import hashlib
import json
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional
from intelcore.config import SQLITE_VAULT_PATH

VAULT_PATH_DEFAULT = SQLITE_VAULT_PATH

class SqliteVault:
    def __init__(self, db_path: str = VAULT_PATH_DEFAULT):
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self.db_path = db_path
        self._init_db()

    def _get_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    def _init_db(self):
        with self._get_conn() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS search_queries (
                    query_hash TEXT PRIMARY KEY,
                    record_id TEXT NOT NULL,
                    query_text TEXT NOT NULL,
                    engine_used TEXT NOT NULL,
                    raw_results_json TEXT NOT NULL,
                    result_count INTEGER NOT NULL,
                    fetched_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS crawled_pages (
                    url_hash TEXT PRIMARY KEY,
                    url TEXT NOT NULL,
                    record_id TEXT NOT NULL,
                    http_status INTEGER NOT NULL,
                    title TEXT,
                    text_content TEXT NOT NULL,
                    markdown_content TEXT,
                    discovered_links_json TEXT,
                    fetched_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS extracted_proofs (
                    proof_id TEXT PRIMARY KEY,
                    record_id TEXT NOT NULL,
                    person_name TEXT NOT NULL,
                    designation TEXT NOT NULL,
                    seniority_level TEXT NOT NULL,
                    email TEXT,
                    mobile TEXT,
                    confidence_score INTEGER DEFAULT 0,
                    source_url TEXT NOT NULL,
                    evidence_excerpt TEXT NOT NULL,
                    proof_timestamp TEXT NOT NULL,
                    judgment_status TEXT NOT NULL,
                    rejection_reason TEXT
                );

                CREATE INDEX IF NOT EXISTS idx_v_queries ON search_queries(record_id);
                CREATE INDEX IF NOT EXISTS idx_v_pages ON crawled_pages(record_id);
                CREATE INDEX IF NOT EXISTS idx_v_proofs ON extracted_proofs(record_id);
            """)

    @staticmethod
    def hash_str(text: str) -> str:
        return hashlib.sha256(text.strip().lower().encode('utf-8')).hexdigest()

    def get_search(self, query: str) -> Optional[List[Dict[str, Any]]]:
        q_hash = self.hash_str(query)
        with self._get_conn() as conn:
            cur = conn.cursor()
            cur.execute("SELECT raw_results_json FROM search_queries WHERE query_hash = ?", (q_hash,))
            row = cur.fetchone()
            if row:
                try:
                    return json.loads(row[0])
                except Exception:
                    pass
        return None

    def save_search(self, record_id: str, query: str, engine: str, results: List[Dict[str, Any]]):
        q_hash = self.hash_str(query)
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._get_conn() as conn:
            conn.execute("""
                INSERT OR REPLACE INTO search_queries 
                (query_hash, record_id, query_text, engine_used, raw_results_json, result_count, fetched_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (q_hash, record_id, query, engine, json.dumps(results), len(results), now_iso))

    def get_page(self, url: str) -> Optional[Dict[str, Any]]:
        u_hash = self.hash_str(url)
        with self._get_conn() as conn:
            cur = conn.cursor()
            cur.execute("""
                SELECT url, record_id, http_status, title, text_content, markdown_content, discovered_links_json, fetched_at
                FROM crawled_pages WHERE url_hash = ?
            """, (u_hash,))
            row = cur.fetchone()
            if row:
                return {
                    'url': row[0],
                    'record_id': row[1],
                    'http_status': row[2],
                    'title': row[3],
                    'text_content': row[4],
                    'markdown_content': row[5],
                    'discovered_links': json.loads(row[6]) if row[6] else [],
                    'fetched_at': row[7]
                }
        return None

    def save_page(self, record_id: str, url: str, status: int, title: str, text: str, md: str, links: List[str]):
        u_hash = self.hash_str(url)
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._get_conn() as conn:
            conn.execute("""
                INSERT OR REPLACE INTO crawled_pages
                (url_hash, url, record_id, http_status, title, text_content, markdown_content, discovered_links_json, fetched_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (u_hash, url, record_id, status, title, text, md, json.dumps(links), now_iso))

    def save_proof(self, proof: Dict[str, Any]):
        p_id = proof.get('proof_id') or hashlib.md5(f"{proof['record_id']}_{proof['person_name']}_{proof['source_url']}".encode()).hexdigest()
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._get_conn() as conn:
            conn.execute("""
                INSERT OR REPLACE INTO extracted_proofs
                (proof_id, record_id, person_name, designation, seniority_level, email, mobile,
                 confidence_score, source_url, evidence_excerpt, proof_timestamp, judgment_status, rejection_reason)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                p_id,
                proof['record_id'],
                proof['person_name'],
                proof['designation'],
                proof.get('seniority_level', 'LEVEL_A_TPO'),
                proof.get('email'),
                proof.get('mobile'),
                proof.get('confidence_score', 0),
                proof['source_url'],
                proof['evidence_excerpt'],
                now_iso,
                proof.get('judgment_status', 'PROVEN'),
                proof.get('rejection_reason')
            ))
