"""
IntelCore Outreach - Universal SMTP/SSL & STARTTLS Dispatcher.
Supports custom domains via DNS MX auto-detection:
- Namecheap Private Email (mail.privateemail.com:465 SSL)
- Zoho Mail (smtp.zoho.com / smtp.zoho.in:465 SSL)
- Hostinger (smtp.hostinger.com:465 SSL)
- Titan Email (smtp.titan.email:465 SSL)
- GoDaddy Workspace (smtpout.secureserver.net:465 SSL)
- Google Workspace / Gmail (smtp.gmail.com:465 SSL)
- Microsoft 365 / Outlook (smtp.office365.com:587 STARTTLS)
- Any self-hosted SMTP server
"""

from contextlib import contextmanager
import smtplib
from email.message import EmailMessage
from typing import Any, Dict, List, Optional

import dns.resolver

from intelcore.config import (
    SMTP_FROM_NAME,
    SMTP_HOST,
    SMTP_PASSWORD,
    SMTP_PORT,
    SMTP_USE_SSL,
    SMTP_USER,
)


class SmtpOutreachError(RuntimeError):
    """Raised when SMTP configuration, authentication, or delivery fails."""


# Backwards-compatible aliases
OutlookSmtpError = SmtpOutreachError

MX_PROVIDER_MAP = (
    ("privateemail.com", ("Namecheap Private Email", "mail.privateemail.com", 465, True, "mail.privateemail.com")),
    ("zoho.in", ("Zoho Mail India", "smtp.zoho.in", 465, True, "imap.zoho.in")),
    ("zoho.com", ("Zoho Mail", "smtp.zoho.com", 465, True, "imap.zoho.com")),
    ("hostinger.com", ("Hostinger Mail", "smtp.hostinger.com", 465, True, "imap.hostinger.com")),
    ("titan.email", ("Titan Email", "smtp.titan.email", 465, True, "imap.titan.email")),
    ("secureserver.net", ("GoDaddy Email", "smtpout.secureserver.net", 465, True, "imap.secureserver.net")),
    ("google.com", ("Google Workspace / Gmail", "smtp.gmail.com", 465, True, "imap.gmail.com")),
    ("googlemail.com", ("Google Workspace / Gmail", "smtp.gmail.com", 465, True, "imap.gmail.com")),
    ("protection.outlook.com", ("Microsoft 365", "smtp.office365.com", 587, False, "outlook.office365.com")),
)


def resolve_provider_from_mx(domain: str, mx_hosts: List[str]) -> Dict[str, Any]:
    """Maps a domain's MX hosts to known outgoing SMTP/IMAP server parameters."""
    joined = " ".join(h.lower().rstrip(".") for h in mx_hosts)
    for pattern, (label, smtp_host, port, use_ssl, imap_host) in MX_PROVIDER_MAP:
        if pattern in joined:
            return {
                "provider": label,
                "smtp_host": smtp_host,
                "smtp_port": port,
                "use_ssl": use_ssl,
                "imap_host": imap_host,
                "mx_records": mx_hosts,
            }
    fallback_host = f"mail.{domain}"
    return {
        "provider": "Custom Domain SMTP",
        "smtp_host": fallback_host,
        "smtp_port": 465,
        "use_ssl": True,
        "imap_host": fallback_host,
        "mx_records": mx_hosts,
    }


def detect_smtp_settings(email: str) -> Dict[str, Any]:
    """Queries live DNS MX records for an email domain and returns recommended SMTP settings."""
    if not email or "@" not in email:
        raise SmtpOutreachError(f"Invalid email address: {email!r}")
    domain = email.strip().lower().split("@", 1)[1]
    answers = dns.resolver.resolve(domain, "MX", lifetime=6.0)
    mx_hosts = [str(r.exchange).rstrip(".") for r in answers]
    return resolve_provider_from_mx(domain, mx_hosts)


class SmtpOutreachClient:
    """Universal SSL (port 465) and STARTTLS (port 587) SMTP client for outreach."""

    def __init__(
        self,
        host: Optional[str] = None,
        port: Optional[int] = None,
        username: Optional[str] = None,
        password: Optional[str] = None,
        use_ssl: Optional[bool] = None,
        from_name: Optional[str] = None,
        timeout: float = 20.0,
    ):
        self.host = (host or SMTP_HOST).strip()
        self.port = int(port if port is not None else SMTP_PORT)
        self.use_ssl = bool(use_ssl if use_ssl is not None else (self.port == 465 or SMTP_USE_SSL))
        self.username = (username or SMTP_USER).strip()
        self.password = password if password is not None else SMTP_PASSWORD
        self.from_name = (from_name if from_name is not None else SMTP_FROM_NAME).strip()
        self.timeout = timeout

    def is_configured(self) -> bool:
        return bool(self.host and self.username and self.password)

    @contextmanager
    def _open_connection(self):
        if self.use_ssl:
            with smtplib.SMTP_SSL(self.host, self.port, timeout=self.timeout) as srv:
                srv.ehlo()
                yield srv
        else:
            with smtplib.SMTP(self.host, self.port, timeout=self.timeout) as srv:
                srv.ehlo()
                srv.starttls()
                srv.ehlo()
                yield srv

    def verify_connection(self) -> Dict[str, Any]:
        """Verifies live TLS/SSL handshake and SMTP AUTH credentials without sending email."""
        if not self.is_configured():
            raise SmtpOutreachError(
                "SMTP credentials missing. Run `intelcore setup-smtp <email>` or configure INTELCORE_SMTP_* in .env."
            )
        with self._open_connection() as server:
            server.login(self.username, self.password)
        return {
            "status": "AUTHENTICATED",
            "host": self.host,
            "port": self.port,
            "use_ssl": self.use_ssl,
            "username": self.username,
        }

    def build_message(
        self,
        to_email: str,
        subject: str,
        body: str,
        is_html: bool = False,
        cc: Optional[List[str]] = None,
        reply_to: Optional[str] = None,
        from_name: Optional[str] = None,
    ) -> EmailMessage:
        if not self.is_configured():
            raise SmtpOutreachError(
                "SMTP credentials missing. Run `intelcore setup-smtp <email>` or configure INTELCORE_SMTP_* in .env."
            )
        sender_name = from_name if from_name is not None else self.from_name
        msg = EmailMessage()
        msg["From"] = f"{sender_name} <{self.username}>" if sender_name else self.username
        msg["To"] = to_email
        msg["Subject"] = subject
        if cc:
            clean_cc = [c.strip() for c in cc if c and "@" in c]
            if clean_cc:
                msg["Cc"] = ", ".join(clean_cc)
        if reply_to:
            msg["Reply-To"] = reply_to
        if is_html:
            msg.set_content("This email requires an HTML-compatible client.")
            msg.add_alternative(body, subtype="html")
        else:
            msg.set_content(body)
        return msg

    def send_email(
        self,
        to_email: str,
        subject: str,
        body: str,
        is_html: bool = False,
        cc: Optional[List[str]] = None,
        reply_to: Optional[str] = None,
        from_name: Optional[str] = None,
    ) -> Dict[str, Any]:
        msg = self.build_message(
            to_email=to_email,
            subject=subject,
            body=body,
            is_html=is_html,
            cc=cc,
            reply_to=reply_to,
            from_name=from_name,
        )
        with self._open_connection() as server:
            server.login(self.username, self.password)
            server.send_message(msg)
        return {
            "status": "SENT",
            "provider": "smtp_ssl" if self.use_ssl else "smtp_starttls",
            "to": to_email,
            "host": self.host,
            "port": self.port,
        }


# Backwards-compatible alias
OutlookSmtpClient = SmtpOutreachClient
