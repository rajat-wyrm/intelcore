"""
IntelCore Outreach Automation Subsystem.
Provides 0%-bounce gated campaign execution via:
- Microsoft Graph API (OAuth2 Device Code + Refresh Token for Outlook.com / M365)
- Outlook / Microsoft 365 STARTTLS SMTP
Backed by persistent SQLite sent-tracking and suppression ledgers.
"""

from intelcore.outreach.outlook_graph import OutlookGraphClient
from intelcore.outreach.smtp_dispatcher import OutlookSmtpClient
from intelcore.outreach.campaign_runner import (
    OutreachCampaignRunner,
    OutreachLedger,
    ZeroBounceGate,
)

__all__ = [
    "OutlookGraphClient",
    "OutlookSmtpClient",
    "OutreachCampaignRunner",
    "OutreachLedger",
    "ZeroBounceGate",
]
