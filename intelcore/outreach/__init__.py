"""
IntelCore Outreach Automation Subsystem.
Provides 0%-bounce gated campaign execution via:
- Universal Custom-Domain SMTP / SSL (Port 465 SSL & Port 587 STARTTLS with live DNS MX auto-detection)
- Microsoft Graph API (OAuth2 Device Code + Refresh Token for Outlook.com / M365)
Backed by persistent SQLite sent-tracking and suppression ledgers.
"""

from intelcore.outreach.outlook_graph import OutlookGraphClient
from intelcore.outreach.smtp_dispatcher import (
    OutlookSmtpClient,
    SmtpOutreachClient,
    detect_smtp_settings,
)
from intelcore.outreach.campaign_runner import (
    OutreachCampaignRunner,
    OutreachLedger,
    ZeroBounceGate,
)

__all__ = [
    "SmtpOutreachClient",
    "OutlookSmtpClient",
    "OutlookGraphClient",
    "OutreachCampaignRunner",
    "OutreachLedger",
    "ZeroBounceGate",
    "detect_smtp_settings",
]
