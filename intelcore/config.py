"""
IntelCore Global Configuration.
Centralized settings for discovery engines, crawlers, native Rust SMTP verification,
Outlook outreach automation, storage databases, exports, and rate-limiting thresholds.
All paths default relative to the repository root and can be overridden via environment variables.
"""

import os
import shutil

PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(PACKAGE_DIR)
BASE_DIR = os.getenv("INTELCORE_BASE_DIR", REPO_ROOT)
DATA_DIR = os.getenv("INTELCORE_DATA_DIR", os.path.join(BASE_DIR, "data"))
EXPORTS_DIR = os.getenv("INTELCORE_EXPORTS_DIR", os.path.join(BASE_DIR, "exports"))

# Database Paths
SQLITE_VAULT_PATH = os.getenv("INTELCORE_VAULT_PATH", os.path.join(DATA_DIR, "intelcore_vault.db"))
DUCKDB_PATH = os.getenv("INTELCORE_DUCKDB_PATH", os.path.join(DATA_DIR, "intelcore_analytics.duckdb"))
AUTHORITATIVE_DB_PATH = os.getenv("INTELCORE_DB_PATH", os.path.join(DATA_DIR, "college_intelligence.db"))

# Engine Endpoints & Binaries
SEARXNG_ENDPOINT = os.getenv("INTELCORE_SEARXNG_URL", "http://127.0.0.1:8888/search")


def resolve_reacher_bin() -> str:
    """Resolve the native Rust reacher_rs binary path from env, repo target, or PATH."""
    candidates = [
        os.getenv("INTELCORE_REACHER_BIN", ""),
        os.path.join(REPO_ROOT, "reacher_rs", "target", "release", "reacher_rs"),
        shutil.which("reacher_rs") or "",
    ]
    for path in candidates:
        if path and os.path.exists(path):
            return path
    return os.path.join(REPO_ROOT, "reacher_rs", "target", "release", "reacher_rs")


REACHER_RUST_BIN = resolve_reacher_bin()

# Outlook / Microsoft 365 Outreach Automation
OUTLOOK_CLIENT_ID = os.getenv("INTELCORE_OUTLOOK_CLIENT_ID", "")
OUTLOOK_TENANT_ID = os.getenv("INTELCORE_OUTLOOK_TENANT_ID", "common")
OUTLOOK_TOKEN_PATH = os.getenv(
    "INTELCORE_OUTLOOK_TOKEN_PATH",
    os.path.join(DATA_DIR, "outlook_tokens.json"),
)

# Outlook SMTP Fallback (smtp.office365.com or smtp-mail.outlook.com)
SMTP_HOST = os.getenv("INTELCORE_SMTP_HOST", "smtp.office365.com")
SMTP_PORT = int(os.getenv("INTELCORE_SMTP_PORT", "587"))
SMTP_USER = os.getenv("INTELCORE_SMTP_USER", "")
SMTP_PASSWORD = os.getenv("INTELCORE_SMTP_PASSWORD", "")

# Operational Thresholds
DEFAULT_TIMEOUT = float(os.getenv("INTELCORE_TIMEOUT", "6.0"))
MAX_CONCURRENT_WORKERS = int(os.getenv("INTELCORE_WORKERS", "4"))
RATE_LIMIT_JITTER_MIN = float(os.getenv("INTELCORE_JITTER_MIN", "1.0"))
RATE_LIMIT_JITTER_MAX = float(os.getenv("INTELCORE_JITTER_MAX", "2.0"))
CONFIDENCE_THRESHOLD_OUTREACH = int(os.getenv("INTELCORE_CONFIDENCE_THRESHOLD", "75"))
