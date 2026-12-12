"""
IntelCore Storage & Analytics - DuckDB OLAP Analytical Engine.
Provides sub-millisecond local analytical queries, EDA summaries,
and Parquet exports for national institutional datasets.
"""

import os
import duckdb
from typing import Dict, Any, List, Optional
import pandas as pd
from intelcore.config import DUCKDB_PATH

DUCKDB_PATH_DEFAULT = DUCKDB_PATH

class DuckDbAnalyticsEngine:
    def __init__(self, db_path: str = DUCKDB_PATH_DEFAULT):
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self.db_path = db_path
        self.conn = duckdb.connect(db_path)
        self._init_analytics_views()

    def _init_analytics_views(self):
        """Initializes analytical tables in DuckDB."""
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS national_summary (
                state VARCHAR,
                district VARCHAR,
                total_institutions INTEGER,
                verified_tpos INTEGER,
                outreach_ready_percentage DOUBLE
            );
        """)

    def query(self, sql: str) -> pd.DataFrame:
        """Executes analytical SQL and returns Pandas DataFrame."""
        return self.conn.execute(sql).df()

    def sync_from_sqlite(self, sqlite_path: str):
        """Loads data from SQLite directly into DuckDB memory for rapid EDA."""
        self.conn.execute(f"ATTACH '{sqlite_path}' AS sqlite_db (TYPE SQLITE);")
        self.conn.execute("""
            CREATE OR REPLACE TABLE institutions_olap AS 
            SELECT * FROM sqlite_db.institutions;
        """)
        self.conn.execute("""
            CREATE OR REPLACE TABLE contacts_olap AS 
            SELECT * FROM sqlite_db.contacts;
        """)

    def get_state_metrics(self) -> pd.DataFrame:
        """Generates regional coverage metrics."""
        return self.conn.execute("""
            SELECT 
                state,
                count(distinct institution_id) as institutions_count,
                count(contact_id) as total_decision_makers,
                sum(case when outreach_eligibility = 'ELIGIBLE' then 1 else 0 end) as outreach_ready_contacts
            FROM contacts_olap c
            JOIN institutions_olap i ON c.institution_id = i.institution_id
            GROUP BY state
            ORDER BY institutions_count DESC
        """).df()
