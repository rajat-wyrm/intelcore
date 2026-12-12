"""
IntelCore Global Configuration.
Centralized settings for discovery engines, crawlers, native Rust SMTP verification,
multi-provider email outreach (Custom SMTP/SSL, Namecheap Private Email, Outlook Graph),
storage databases, exports, and rate-limiting thresholds.
Automatically loads `.env` from the repository root if present.
"""

import os
import shutil

PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(PACKAGE_DIR)


def _load_dotenv(env_path: str) -> None:
    """Loads key=value pairs from local .env without overriding already-set env vars."""
    if not os.path.exists(env_path):
        return
    with open(env_path, encoding="utf-8") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            key = k.strip()
            val = v.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val


_load_dotenv(os.getenv("INTELCORE_ENV_FILE", os.path.join(REPO_ROOT, ".env")))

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

# Generic Custom-Domain & Workspace SMTP / IMAP (Private Email, Zoho, Hostinger, M365, Gmail)
SMTP_HOST = os.getenv("INTELCORE_SMTP_HOST", "mail.privateemail.com")
SMTP_PORT = int(os.getenv("INTELCORE_SMTP_PORT", "465"))
SMTP_USE_SSL = os.getenv("INTELCORE_SMTP_SSL", str(SMTP_PORT == 465)).lower() in ("1", "true", "yes")
SMTP_USER = os.getenv("INTELCORE_SMTP_USER", "")
SMTP_PASSWORD = os.getenv("INTELCORE_SMTP_PASSWORD", "")
SMTP_FROM_NAME = os.getenv("INTELCORE_SMTP_FROM_NAME", "")
IMAP_HOST = os.getenv("INTELCORE_IMAP_HOST", SMTP_HOST)
IMAP_PORT = int(os.getenv("INTELCORE_IMAP_PORT", "993"))

# Outlook / Microsoft 365 Graph OAuth2 (Optional)
OUTLOOK_CLIENT_ID = os.getenv("INTELCORE_OUTLOOK_CLIENT_ID", "")
OUTLOOK_TENANT_ID = os.getenv("INTELCORE_OUTLOOK_TENANT_ID", "common")
OUTLOOK_TOKEN_PATH = os.getenv(
    "INTELCORE_OUTLOOK_TOKEN_PATH",
    os.path.join(DATA_DIR, "outlook_tokens.json"),
)

# Operational Thresholds
DEFAULT_TIMEOUT = float(os.getenv("INTELCORE_TIMEOUT", "6.0"))
MAX_CONCURRENT_WORKERS = int(os.getenv("INTELCORE_WORKERS", "4"))
RATE_LIMIT_JITTER_MIN = float(os.getenv("INTELCORE_JITTER_MIN", "1.0"))
RATE_LIMIT_JITTER_MAX = float(os.getenv("INTELCORE_JITTER_MAX", "2.0"))
CONFIDENCE_THRESHOLD_OUTREACH = int(os.getenv("INTELCORE_CONFIDENCE_THRESHOLD", "75"))
