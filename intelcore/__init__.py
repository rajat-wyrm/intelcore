"""
IntelCore: Autonomous Web Intelligence & Data Acquisition Engine.
Sales Operating System Core Subsystem.
"""

__version__ = "2.1.0"
__author__ = "Rajat Kumar (rajat-wyrm)"

from intelcore.pipeline.master_data_engineering_pipeline import MasterDataEngineeringPipeline
from intelcore.pipeline.orchestrator import IntelCoreOrchestrator
from intelcore.pipeline.daemon import IntelCoreDaemon
from intelcore.pipeline.exporter import MasterExporter
from intelcore.discovery.searxng_engine import SearxngEngine
from intelcore.verification.reacher_engine import ReacherEngine
from intelcore.verification.phone_validator import PhoneValidator
from intelcore.outreach import (
    OutlookGraphClient,
    OutlookSmtpClient,
    OutreachCampaignRunner,
    SmtpOutreachClient,
)

__all__ = [
    "MasterDataEngineeringPipeline",
    "IntelCoreOrchestrator",
    "IntelCoreDaemon",
    "MasterExporter",
    "SearxngEngine",
    "ReacherEngine",
    "PhoneValidator",
    "SmtpOutreachClient",
    "OutlookSmtpClient",
    "OutlookGraphClient",
    "OutreachCampaignRunner",
]
