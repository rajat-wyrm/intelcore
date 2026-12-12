# IntelCore — Autonomous Web Intelligence & Zero-Bounce Verification Engine

[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![Rust reacher_rs](https://img.shields.io/badge/SMTP_Core-Rust_reacher__rs-orange.svg)](reacher_rs/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

**IntelCore** is a modular web intelligence, multi-source entity discovery, forensic data remediation, and **0%-bounce live verification** stack built with Python, Polars, DuckDB, RDFLib, SQLite WAL, and a native **Rust SMTP probe engine (`reacher_rs`)**.

---

## System Architecture

```mermaid
flowchart TD
    CLI["Unified CLI & Orchestrator (intelcore/cli.py)"] --> DISC["Discovery Layer: SearXNG, DuckDuckGo, Common Crawl, AISHE / Government Registries"]
    DISC --> ARMY["Acquisition Armies & Swarm Workers (intelcore/armies/, swarm/)"]
    ARMY --> CRAWL["Adaptive Crawlers & Parsers: curl_cffi TLS, Playwright SPA, PyMuPDF PDF"]
    CRAWL --> VERIFY["Verification & Guardrails: Rust reacher_rs Live SMTP + DNS MX + DoT E.164 Phone Validator"]
    VERIFY --> RESOLVE["Entity Resolution & Quality: RapidFuzz, Splink, OpenRefine Clustering, Presidio PII, Soda Auditor"]
    RESOLVE --> FABRIC["Data Fabric & Storage: Polars SIMD, DuckDB OLAP, RDFLib SPARQL KG, SQLite WAL Vault, Parquet"]
    FABRIC --> EXPORT["CRM-Ready Deliverables: Styled Multi-Tab Excel (@ text phones) & Parity CSVs"]
```

---

## Repository Structure

| Directory / File | Purpose |
| --- | --- |
| [`intelcore/`](intelcore/) | Core 20-layer Python package (`discovery`, `crawlers`, `osint`, `documents`, `verification`, `entity_resolution`, `fabric`, `outreach`, `scoring`, `storage`, `orchestration`, `pipeline`, `armies`) |
| [`swarm/`](swarm/) | High-concurrency enrichment, AISHE harvesting, SearXNG domain discovery, forensic phone/landline/email remediation, and SMTP zero-bounce swarm scripts |
| [`reacher_rs/`](reacher_rs/) | Native Rust live SMTP verification wrapper (`check-if-email-exists`) with JSON stdin/stdout pipeline streaming |
| [`tests/`](tests/) | Automated unit test suite covering verification, crawlers, NLP/entity linkage, Polars, DuckDB, RDFLib, and full-stack integration |
| [`docker-compose.searxng.yml`](docker-compose.searxng.yml) | Optional local SearXNG meta-search instance on `127.0.0.1:8888` |

---

## Key Capabilities

- **Zero-Bounce Live Email Verification ([`reacher_rs`](reacher_rs/src/main.rs) + [`reacher_engine.py`](intelcore/verification/reacher_engine.py)):** Multi-threaded DNS MX checks paired with Rust-based SMTP `RCPT TO` socket probing, catch-all domain detection, disposable-provider filtering, and quarantine separation of hard-bounces vs. unconfirmed timeouts.
- **Strict Indian Telecom Sanitization ([`phone_validator.py`](intelcore/verification/phone_validator.py)):** Validates 10-digit cellular numbers against DoT series (`^[6-9]\d{9}$`), isolates STD landlines (`011-`, `0120-`, `0129-`, `0141-`, etc.), rejects dummy/sequential numbers and disguised `+910xx` landline leaks, and formats Excel phone columns as plain `@` text (never scientific notation).
- **Zero-Fabrication Multi-Source Crawling ([`crawlers/`](intelcore/crawlers/), [`swarm/`](swarm/)):** TLS browser-impersonated crawling (`curl_cffi`), SPA JSON hydration (`__NEXT_DATA__`), PDF prospectus/mandatory-disclosure parsing (`pypdf`), and anti-aggregator / anti-parked-domain guardrails so unverified contacts are left cleanly blank rather than fabricated.
- **Data Fabric & Entity Resolution ([`fabric/`](intelcore/fabric/), [`entity_resolution/`](intelcore/entity_resolution/)):** Polars SIMD aggregations, DuckDB OLAP analytics, OpenRefine fingerprint clustering, RapidFuzz matching, RDFLib Turtle/SPARQL Knowledge Graph export, and SQLite WAL provenance vault.
- **0%-Bounce Universal Email Automation ([`outreach/`](intelcore/outreach/)):** Dispatches personalized outreach campaigns through **any Custom-Domain SMTP (`465 SSL` / `587 STARTTLS` with automatic DNS MX host detection — Private Email, Zoho, Hostinger, Titan, GoDaddy, Gmail, M365)** or **Microsoft Graph API (Outlook OAuth2)**, strictly gated by `Email_SMTP_Verification`, rate-limited with jitter, and backed by an idempotent SQLite sent & suppression ledger.

---

## Email Automation Setup (Custom Domain Mail, Outlook, or Workspace)

### Method A: Custom Domain / Private Email / Zoho / Hostinger / Workspace SMTP (`setup-smtp`)

IntelCore automatically inspects your domain's **DNS MX records** (for example, `mx1.privateemail.com` → `mail.privateemail.com:465 SSL`) and verifies your credentials live before saving locally to `.env` (git-ignored):

```bash
# Auto-detect SMTP server from DNS MX, verify live login (hidden password prompt), and save `.env`
intelcore setup-smtp you@yourdomain.com --from-name "Outreach Team"

# Re-verify saved credentials anytime
intelcore verify-smtp
```

### Method B: Outlook / Microsoft 365 via Microsoft Graph OAuth2 (Works with MFA/2FA)

1. Sign in to [Microsoft Entra / Azure Portal](https://entra.microsoft.com/) → **App registrations → New registration**.
2. Choose **Accounts in any organizational directory and personal Microsoft accounts** (supports both `@outlook.com`/`@hotmail.com` and M365).
3. Under **Authentication → Advanced settings**, set **Allow public client flows = Yes**.
4. Under **API permissions**, add **Microsoft Graph → Delegated**: `User.Read`, `Mail.Send`, `offline_access`.
5. Export your Application (client) ID in `.env` (`INTELCORE_OUTLOOK_CLIENT_ID=...`) and authorize once:

```bash
intelcore auth-outlook
```

### Running Campaigns Safely (Dry-Run First)

```bash
# Preview eligible recipients (skips bounces, timeouts, suppressions, duplicates)
intelcore send-outreach \
  --input exports/Verified_Leads.xlsx \
  --sheet All_Outreach_Ready \
  --campaign-id campus_drive_q1 \
  --provider smtp \
  --subject "Partnership Opportunity with {College_Name}" \
  --body "{Recipient_Greeting}\nWe would love to collaborate for your {Verified_Target_Courses} students."

# Execute live dispatch once preview looks clean (pass `--provider graph` for Outlook Graph OAuth2)
intelcore send-outreach ... --live --limit 30

# Monitor campaign ledger & manage opt-outs
intelcore outreach-status --campaign-id campus_drive_q1
intelcore suppress-email optout@domain.edu --reason unsubscribe
```

---

## Quick Start

### 1. Clone & Install Python Dependencies

```bash
git clone https://github.com/rajat-wyrm/intelcore.git
cd intelcore

python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
pip install -e .
```

### 2. Build the Native Rust SMTP Verifier (`reacher_rs`)

Requires [Rust / Cargo](https://rustup.rs/):

```bash
cd reacher_rs
cargo build --release
cd ..
```

`intelcore` automatically detects `reacher_rs/target/release/reacher_rs` (or override via `INTELCORE_REACHER_BIN`).

### 3. Optional: Configure Environment & Local SearXNG

```bash
cp .env.example .env
docker compose -f docker-compose.searxng.yml up -d
```

---

## CLI Usage

```bash
# Check SearXNG, Rust Reacher binary, and database status
intelcore status

# Live SMTP socket verification of an email address
intelcore verify-email admissions@example.edu.in

# Validate an Indian cellular / STD landline number
intelcore verify-phone "+91 98110-12345"

# Run Data Fabric engines
intelcore fabric-polars
intelcore fabric-cluster
intelcore fabric-audit
intelcore fabric-kg
```

---

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```

---

## License

MIT License — see [LICENSE](LICENSE). Built by **Rajat Kumar** ([`@rajat-wyrm`](https://github.com/rajat-wyrm)).
