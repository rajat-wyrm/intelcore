"""
IntelCore Outreach - Microsoft Graph API Client (Outlook.com & Microsoft 365).
Implements OAuth2 Device Code authentication, automatic refresh-token renewal,
and throttled Mail.Send dispatch with zero plaintext password storage.
"""

import json
import os
import time
from typing import Any, Dict, List, Optional

import httpx

from intelcore.config import (
    OUTLOOK_CLIENT_ID,
    OUTLOOK_TENANT_ID,
    OUTLOOK_TOKEN_PATH,
)

GRAPH_BASE = "https://graph.microsoft.com/v1.0"
DEFAULT_SCOPES = "offline_access User.Read Mail.Send"


class OutlookGraphError(RuntimeError):
    """Raised on Microsoft OAuth2 or Graph API dispatch failure."""


class OutlookGraphClient:
    """
    OAuth2 + Microsoft Graph client supporting both personal (@outlook.com / @hotmail.com)
    and organizational Microsoft 365 mailboxes via tenant='common' (default).
    """

    def __init__(
        self,
        client_id: Optional[str] = None,
        tenant_id: Optional[str] = None,
        token_path: Optional[str] = None,
        timeout: float = 15.0,
    ):
        self.client_id = (client_id or OUTLOOK_CLIENT_ID).strip()
        self.tenant_id = (tenant_id or OUTLOOK_TENANT_ID).strip() or "common"
        self.token_path = token_path or OUTLOOK_TOKEN_PATH
        self.timeout = timeout

    def _oauth_url(self, endpoint: str) -> str:
        return f"https://login.microsoftonline.com/{self.tenant_id}/oauth2/v2.0/{endpoint}"

    def _save_tokens(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        expires_in = int(payload.get("expires_in", 3600))
        record = {
            "access_token": payload["access_token"],
            "refresh_token": payload.get("refresh_token", ""),
            "expires_at": int(time.time()) + expires_in - 60,
            "scope": payload.get("scope", DEFAULT_SCOPES),
            "tenant_id": self.tenant_id,
        }
        os.makedirs(os.path.dirname(os.path.abspath(self.token_path)), exist_ok=True)
        with open(self.token_path, "w", encoding="utf-8") as f:
            json.dump(record, f, indent=2)
        try:
            os.chmod(self.token_path, 0o600)
        except OSError:
            pass
        return record

    def _load_tokens(self) -> Optional[Dict[str, Any]]:
        if not os.path.exists(self.token_path):
            return None
        with open(self.token_path, encoding="utf-8") as f:
            return json.load(f)

    def is_authenticated(self) -> bool:
        tok = self._load_tokens()
        return bool(tok and (tok.get("refresh_token") or tok.get("access_token")))

    def authenticate_device_code(self, scopes: str = DEFAULT_SCOPES) -> Dict[str, Any]:
        """Interactive Microsoft OAuth2 Device Code sign-in (works with MFA/2FA)."""
        if not self.client_id:
            raise OutlookGraphError(
                "INTELCORE_OUTLOOK_CLIENT_ID is not set. Create a free Azure App Registration "
                "(Public client / mobile & desktop flows enabled) and export INTELCORE_OUTLOOK_CLIENT_ID."
            )

        with httpx.Client(timeout=self.timeout) as client:
            r = client.post(
                self._oauth_url("devicecode"),
                data={"client_id": self.client_id, "scope": scopes},
            )
            if r.status_code != 200:
                raise OutlookGraphError(f"Device code request failed ({r.status_code}): {r.text}")
            dc = r.json()

            print("\n=== Microsoft Outlook OAuth2 Authorization ===")
            print(dc.get("message") or f"Open {dc['verification_uri']} and enter code: {dc['user_code']}")
            print("==============================================\n")

            interval = int(dc.get("interval", 5))
            deadline = time.time() + int(dc.get("expires_in", 900))
            while time.time() < deadline:
                time.sleep(interval)
                tr = client.post(
                    self._oauth_url("token"),
                    data={
                        "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                        "client_id": self.client_id,
                        "device_code": dc["device_code"],
                    },
                )
                body = tr.json()
                if tr.status_code == 200 and "access_token" in body:
                    return self._save_tokens(body)
                err = body.get("error", "")
                if err == "authorization_pending":
                    continue
                if err == "slow_down":
                    interval += 5
                    continue
                raise OutlookGraphError(f"OAuth token polling failed: {body}")

        raise OutlookGraphError("Outlook device code authorization timed out.")

    def get_access_token(self) -> str:
        """Returns a valid access token, automatically refreshing when expired."""
        tok = self._load_tokens()
        if not tok:
            raise OutlookGraphError(
                f"No Outlook token cache found at {self.token_path}. Run `intelcore auth-outlook` first."
            )
        if int(time.time()) < int(tok.get("expires_at", 0)) and tok.get("access_token"):
            return tok["access_token"]

        refresh_tok = tok.get("refresh_token")
        if not refresh_tok or not self.client_id:
            raise OutlookGraphError("Outlook access token expired and cannot refresh. Run `intelcore auth-outlook`.")

        with httpx.Client(timeout=self.timeout) as client:
            r = client.post(
                self._oauth_url("token"),
                data={
                    "client_id": self.client_id,
                    "grant_type": "refresh_token",
                    "refresh_token": refresh_tok,
                    "scope": DEFAULT_SCOPES,
                },
            )
            if r.status_code != 200:
                raise OutlookGraphError(f"Token refresh failed ({r.status_code}): {r.text}")
            updated = r.json()
            if "refresh_token" not in updated:
                updated["refresh_token"] = refresh_tok
            saved = self._save_tokens(updated)
            return saved["access_token"]

    def get_profile(self) -> Dict[str, Any]:
        """Fetches the signed-in Outlook user profile (`/me`)."""
        token = self.get_access_token()
        with httpx.Client(timeout=self.timeout) as client:
            r = client.get(f"{GRAPH_BASE}/me", headers={"Authorization": f"Bearer {token}"})
            if r.status_code != 200:
                raise OutlookGraphError(f"Graph /me failed ({r.status_code}): {r.text}")
            return r.json()

    def send_email(
        self,
        to_email: str,
        subject: str,
        body: str,
        is_html: bool = False,
        cc: Optional[List[str]] = None,
        reply_to: Optional[str] = None,
        save_to_sent: bool = True,
    ) -> Dict[str, Any]:
        """Dispatches a single email through Microsoft Graph `/me/sendMail`."""
        token = self.get_access_token()
        message: Dict[str, Any] = {
            "subject": subject,
            "body": {
                "contentType": "HTML" if is_html else "Text",
                "content": body,
            },
            "toRecipients": [{"emailAddress": {"address": to_email}}],
        }
        if cc:
            message["ccRecipients"] = [{"emailAddress": {"address": addr}} for addr in cc if addr]
        if reply_to:
            message["replyTo"] = [{"emailAddress": {"address": reply_to}}]

        payload = {"message": message, "saveToSentItems": bool(save_to_sent)}
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

        with httpx.Client(timeout=self.timeout) as client:
            for attempt in range(3):
                r = client.post(f"{GRAPH_BASE}/me/sendMail", headers=headers, json=payload)
                if r.status_code in (200, 202):
                    return {"status": "SENT", "provider": "outlook_graph", "to": to_email, "http_status": r.status_code}
                if r.status_code == 429 and attempt < 2:
                    wait_s = min(int(r.headers.get("Retry-After", "5")), 30)
                    time.sleep(wait_s)
                    continue
                raise OutlookGraphError(f"Graph sendMail failed ({r.status_code}): {r.text}")

        raise OutlookGraphError("Graph sendMail exceeded retry budget.")
