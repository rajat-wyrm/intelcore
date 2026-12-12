"""
IntelCore Outreach - Outlook / Microsoft 365 STARTTLS SMTP Dispatcher.
Supports smtp.office365.com:587 (M365) and smtp-mail.outlook.com:587 (Outlook.com)
using credentials loaded strictly from environment variables.
"""

import smtplib
from email.message import EmailMessage
from typing import Any, Dict, List, Optional

from intelcore.config import (
    SMTP_HOST,
    SMTP_PASSWORD,
    SMTP_PORT,
    SMTP_USER,
)


class OutlookSmtpError(RuntimeError):
    """Raised when Outlook SMTP configuration or delivery fails."""


class OutlookSmtpClient:
    """STARTTLS SMTP sender for Outlook / Microsoft 365 mailboxes."""

    def __init__(
        self,
        host: Optional[str] = None,
        port: Optional[int] = None,
        username: Optional[str] = None,
        password: Optional[str] = None,
        timeout: float = 20.0,
    ):
        self.host = (host or SMTP_HOST).strip() or "smtp.office365.com"
        self.port = int(port if port is not None else SMTP_PORT)
        self.username = (username or SMTP_USER).strip()
        self.password = password if password is not None else SMTP_PASSWORD
        self.timeout = timeout

    def is_configured(self) -> bool:
        return bool(self.host and self.username and self.password)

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
            raise OutlookSmtpError(
                "Outlook SMTP credentials missing. Set INTELCORE_SMTP_USER and INTELCORE_SMTP_PASSWORD in .env."
            )
        msg = EmailMessage()
        msg["From"] = f"{from_name} <{self.username}>" if from_name else self.username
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
        with smtplib.SMTP(self.host, self.port, timeout=self.timeout) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(self.username, self.password)
            server.send_message(msg)
        return {"status": "SENT", "provider": "outlook_smtp", "to": to_email, "host": self.host}
