"""
intelcore.osint
~~~~~~~~~~~~~~~
OSINT Reconnaissance, Footprint Correlation & Tech Fingerprinting.
"""

from intelcore.osint.theharvester_adapter import TheHarvesterAdapter
from intelcore.osint.spiderfoot_correlator import SpiderfootCorrelator, SpiderFootCorrelator
from intelcore.osint.deep_recon import (
    AmassDomainIntelligence,
    AccountOSINTCorrelator,
    WebTechFingerprinter,
    AwesomeOSINTCatalog
)
from intelcore.osint.infrastructure_recon import InfrastructureRecon
from intelcore.osint.profile_discovery import ProfileDiscoveryEngine

ProfileDiscovery = ProfileDiscoveryEngine

__all__ = [
    "TheHarvesterAdapter",
    "SpiderfootCorrelator",
    "SpiderFootCorrelator",
    "AmassDomainIntelligence",
    "AccountOSINTCorrelator",
    "WebTechFingerprinter",
    "AwesomeOSINTCatalog",
    "InfrastructureRecon",
    "ProfileDiscoveryEngine",
    "ProfileDiscovery"
]
