"""
IntelCore Outreach - Zero-Bounce Gated Campaign Runner & Idempotent Sent Ledger.
Ensures only live-verified deliverable addresses are emailed, prevents duplicate sends
via SQLite tracking, honors suppression/unsubscribe entries, and enforces safe rate jitter.
"""

from contextlib import closing
import os
import random
import sqlite3
import time
from datetime import datetime, timezone
from string import Formatter
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from intelcore.config import SQLITE_VAULT_PATH
from intelcore.outreach.outlook_graph import OutlookGraphClient
from intelcore.outreach.smtp_dispatcher import OutlookSmtpClient
from intelcore.verification.reacher_engine import ReacherEngine


class SafeDict(dict):
    """Returns empty string cleanly when an optional merge column is absent."""

    def __missing__(self, key: str) -> str:
        return ""


class OutreachLedger:
    """SQLite WAL ledger tracking sent outreach & suppression/opt-out addresses."""

    def __init__(self, db_path: str = SQLITE_VAULT_PATH):
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self.db_path = db_path
        self._init_tables()

    def _conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.db_path, timeout=30.0)
        c.execute("PRAGMA journal_mode=WAL")
        return c

    def _init_tables(self) -> None:
        with closing(self._conn()) as conn, conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS outreach_sent_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    campaign_id TEXT NOT NULL,
                    recipient_email TEXT NOT NULL,
                    college_name TEXT,
                    provider TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    status TEXT NOT NULL,
                    error_detail TEXT,
                    sent_at TEXT NOT NULL,
                    UNIQUE(campaign_id, recipient_email)
                );

                CREATE TABLE IF NOT EXISTS outreach_suppressions (
                    target TEXT PRIMARY KEY,
                    reason TEXT,
                    created_at TEXT NOT NULL
                );
                """
            )

    def is_sent(self, campaign_id: str, email: str) -> bool:
        with closing(self._conn()) as conn:
            cur = conn.execute(
                "SELECT 1 FROM outreach_sent_log WHERE campaign_id = ? AND recipient_email = ? AND status = 'SENT'",
                (campaign_id, email.strip().lower()),
            )
            return cur.fetchone() is not None

    def is_suppressed(self, email: str) -> bool:
        el = email.strip().lower()
        dom = el.split("@", 1)[1] if "@" in el else ""
        with closing(self._conn()) as conn:
            cur = conn.execute(
                "SELECT 1 FROM outreach_suppressions WHERE target = ? OR target = ?",
                (el, dom),
            )
            return cur.fetchone() is not None

    def add_suppression(self, email_or_domain: str, reason: str = "opt_out") -> None:
        now = datetime.now(timezone.utc).isoformat()
        with closing(self._conn()) as conn, conn:
            conn.execute(
                "INSERT OR REPLACE INTO outreach_suppressions (target, reason, created_at) VALUES (?, ?, ?)",
                (email_or_domain.strip().lower(), reason, now),
            )

    def record_send(
        self,
        campaign_id: str,
        email: str,
        college_name: str,
        provider: str,
        subject: str,
        status: str,
        error_detail: Optional[str] = None,
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with closing(self._conn()) as conn, conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO outreach_sent_log
                (campaign_id, recipient_email, college_name, provider, subject, status, error_detail, sent_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (campaign_id, email.strip().lower(), college_name, provider, subject, status, error_detail, now),
            )

    def get_stats(self, campaign_id: Optional[str] = None) -> Dict[str, Any]:
        with closing(self._conn()) as conn:
            if campaign_id:
                rows = conn.execute(
                    "SELECT status, count(*) FROM outreach_sent_log WHERE campaign_id = ? GROUP BY status",
                    (campaign_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT status, count(*) FROM outreach_sent_log GROUP BY status"
                ).fetchall()
            sup_cnt = conn.execute("SELECT count(*) FROM outreach_suppressions").fetchone()[0]
        return {
            "by_status": {st: cnt for st, cnt in rows},
            "suppressed_targets": sup_cnt,
        }


class ZeroBounceGate:
    """Enforces 0%-bounce deliverability checks before queueing any outreach recipient."""

    EMAIL_COLS = ("Primary_Verified_Email", "Email_Address", "email", "Official_Email")
    STATUS_COLS = ("Email_SMTP_Verification", "SMTP_Status", "reacher_verdict")

    def __init__(self, allow_catch_all: bool = False, live_verify_untagged: bool = True):
        self.allow_catch_all = allow_catch_all
        self.live_verify_untagged = live_verify_untagged
        self._reacher: Optional[ReacherEngine] = None

    @staticmethod
    def extract_email_and_status(row: Dict[str, Any]) -> Tuple[Optional[str], Optional[str]]:
        email = None
        for col in ZeroBounceGate.EMAIL_COLS:
            val = row.get(col)
            if val and isinstance(val, str) and "@" in val:
                email = val.strip().lower()
                break
        status = None
        for scol in ZeroBounceGate.STATUS_COLS:
            sv = row.get(scol)
            if sv and isinstance(sv, str) and sv.strip():
                status = sv.strip().lower()
                break
        return email, status

    def is_deliverable(self, email: Optional[str], status_tag: Optional[str]) -> Tuple[bool, str]:
        if not email or "@" not in email:
            return False, "MISSING_OR_INVALID_EMAIL"

        if status_tag:
            if any(bad in status_tag for bad in ("undeliverable", "bounce", "invalid", "no_mx", "timeout", "unconfirmed")):
                return False, f"REJECTED_TAG:{status_tag}"
            if "catch_all" in status_tag and not self.allow_catch_all:
                return False, "SKIPPED_CATCH_ALL"
            if "deliverable" in status_tag or "soft: valid" in status_tag:
                return True, status_tag

        if not self.live_verify_untagged:
            return False, "UNVERIFIED_TAG_MISSING"

        if self._reacher is None:
            self._reacher = ReacherEngine()
        ver = self._reacher.verify_email(email)
        if not ver.get("is_deliverable"):
            return False, f"LIVE_CHECK_FAILED:{ver.get('reacher_verdict')}"
        if ver.get("is_catch_all") and not self.allow_catch_all:
            return False, "SKIPPED_LIVE_CATCH_ALL"
        return True, str(ver.get("reacher_verdict", "DELIVERABLE"))


class OutreachCampaignRunner:
    """Loads verified CRM sheets, renders templates, applies safety gates, and sends via Outlook."""

    def __init__(
        self,
        provider: str = "graph",
        ledger: Optional[OutreachLedger] = None,
        gate: Optional[ZeroBounceGate] = None,
        graph_client: Optional[OutlookGraphClient] = None,
        smtp_client: Optional[OutlookSmtpClient] = None,
    ):
        self.provider = provider.lower()
        if self.provider not in ("graph", "smtp"):
            raise ValueError(f"Unsupported provider '{provider}'. Choose 'graph' or 'smtp'.")
        self.ledger = ledger or OutreachLedger()
        self.gate = gate or ZeroBounceGate()
        self.graph_client = graph_client or OutlookGraphClient()
        self.smtp_client = smtp_client or OutlookSmtpClient()

    @staticmethod
    def load_records(input_path: str, sheet_name: Optional[str] = None) -> List[Dict[str, Any]]:
        if input_path.lower().endswith((".xlsx", ".xls")):
            df = pd.read_excel(input_path, sheet_name=sheet_name or 0, dtype=str)
        else:
            df = pd.read_csv(input_path, dtype=str)
        return df.where(pd.notna(df), "").to_dict(orient="records")

    @staticmethod
    def render_template(template_str: str, row: Dict[str, Any]) -> str:
        ctx = SafeDict({k: ("" if v is None else str(v).strip()) for k, v in row.items()})
        if not ctx.get("Decision_Maker_Name"):
            ctx["Decision_Maker_Name"] = "Admissions & Placement Team"
        if not ctx.get("Recipient_Greeting"):
            dm = ctx["Decision_Maker_Name"]
            ctx["Recipient_Greeting"] = f"Dear {dm},"
        # Validate placeholder syntax safely
        _ = list(Formatter().parse(template_str))
        return template_str.format_map(ctx)

    def send_batch(
        self,
        input_path: str,
        campaign_id: str,
        subject_template: str,
        body_template: str,
        sheet_name: Optional[str] = None,
        limit: int = 25,
        dry_run: bool = True,
        is_html: bool = False,
        delay_range: Tuple[float, float] = (8.0, 18.0),
        reply_to: Optional[str] = None,
    ) -> Dict[str, Any]:
        rows = self.load_records(input_path, sheet_name=sheet_name)
        seen_in_batch = set()
        report: Dict[str, Any] = {
            "campaign_id": campaign_id,
            "provider": self.provider,
            "dry_run": dry_run,
            "total_rows": len(rows),
            "sent": 0,
            "would_send": 0,
            "skipped_bounced_or_unverified": 0,
            "skipped_duplicate": 0,
            "skipped_suppressed": 0,
            "failed": 0,
            "preview": [],
        }

        sender = self.graph_client if self.provider == "graph" else self.smtp_client

        for row in rows:
            if (report["sent"] + report["would_send"]) >= limit:
                break

            email, status_tag = self.gate.extract_email_and_status(row)
            ok, reason = self.gate.is_deliverable(email, status_tag)
            if not ok or not email:
                report["skipped_bounced_or_unverified"] += 1
                continue

            if email in seen_in_batch or self.ledger.is_sent(campaign_id, email):
                report["skipped_duplicate"] += 1
                continue
            seen_in_batch.add(email)

            if self.ledger.is_suppressed(email):
                report["skipped_suppressed"] += 1
                continue

            subject = self.render_template(subject_template, row)
            body = self.render_template(body_template, row)
            college_name = str(row.get("College_Name") or row.get("Organization_Name") or "").strip()

            if dry_run:
                report["would_send"] += 1
                if len(report["preview"]) < 5:
                    report["preview"].append({
                        "to": email,
                        "college": college_name,
                        "subject": subject,
                        "body_excerpt": body[:200],
                        "verification": reason,
                    })
                continue

            try:
                sender.send_email(
                    to_email=email,
                    subject=subject,
                    body=body,
                    is_html=is_html,
                    reply_to=reply_to,
                )
                self.ledger.record_send(campaign_id, email, college_name, self.provider, subject, "SENT")
                report["sent"] += 1
                lo, hi = delay_range
                if hi > 0 and (report["sent"] < limit):
                    time.sleep(random.uniform(lo, hi))
            except Exception as exc:
                self.ledger.record_send(
                    campaign_id, email, college_name, self.provider, subject, "FAILED", str(exc)
                )
                report["failed"] += 1

        return report
