"""
IntelCore Armies - OSINT Intelligence Army.
Correlates external public indicators to confirm institution authenticity:
- theHarvester domain and public email reconnaissance
- SpiderFoot DNS and TLS certificate correlation
- Web-Check infrastructure header analysis
- Sherlock / Maigret public professional profile discovery
"""

from typing import Dict, Any, List, Optional
from intelcore.osint.theharvester_adapter import TheHarvesterAdapter
from intelcore.osint.spiderfoot_correlator import SpiderfootCorrelator
from intelcore.osint.infrastructure_recon import InfrastructureRecon
from intelcore.osint.profile_discovery import ProfileDiscoveryEngine

class OsintArmy:
    def __init__(self):
        self.harvester = TheHarvesterAdapter()
        self.correlator = SpiderfootCorrelator()
        self.recon = InfrastructureRecon()
        self.profiles = ProfileDiscoveryEngine()

    def profile_target(self, domain: str, lead_person: Optional[str] = None, inst_name: Optional[str] = None) -> Dict[str, Any]:
        """
        Runs comprehensive OSINT profiling on a domain and associated contact.
        """
        infra_data = self.correlator.correlate_target(domain)
        tech_data = self.recon.analyze_web_stack(f"https://{domain}")

        social_profiles = {}
        if lead_person and inst_name:
            social_profiles = self.profiles.discover_professional_profiles(lead_person, inst_name)

        return {
            'domain': domain,
            'infrastructure': infra_data,
            'web_technology': tech_data,
            'social_profiles': social_profiles,
            'is_authoritative': infra_data.get('is_authoritative_educational_domain', False)
        }

OSINTArmy = OsintArmy
