"""
IntelCore Discovery Engine - Official National Educational Registries.
Maps and queries India's statutory education portals:
1. AISHE (All India Survey on Higher Education)
2. AICTE (All India Council for Technical Education)
3. UGC (University Grants Commission)
4. NIRF (National Institutional Ranking Framework)
5. NAAC (National Assessment and Accreditation Council)
6. NBA (National Board of Accreditation)
7. NCS (National Career Service)
8. SWAYAM & Open Government Data (data.gov.in)
"""

import re
from typing import Dict, Any, List, Optional

REGISTRY_ENDPOINTS = {
    'AISHE': 'https://aishe.gov.in',
    'AICTE': 'https://www.aicte-india.org',
    'UGC': 'https://www.ugc.gov.in',
    'NIRF': 'https://www.nirfindia.org',
    'NAAC': 'https://www.naac.gov.in',
    'NBA': 'https://www.nbaind.org',
    'NCS': 'https://www.ncs.gov.in',
    'SWAYAM': 'https://swayam.gov.in',
    'MOE': 'https://www.education.gov.in',
    'INDIA_CODE': 'https://www.indiacode.nic.in',
    'NCTE': 'https://ncte.gov.in',
    'DATA_GOV': 'https://data.gov.in'
}

class EducationalRegistryValidator:
    @staticmethod
    def validate_aishe_id(aishe_id: str) -> bool:
        """AISHE IDs follow format C-XXXXX, U-XXXXX, S-XXXXX, etc."""
        if not aishe_id or not isinstance(aishe_id, str):
            return False
        return bool(re.match(r'^[CUS]-[0-9]{4,6}$', aishe_id.strip().upper()))

    @staticmethod
    def validate_aicte_id(aicte_id: str) -> bool:
        """AICTE Permanent Institute IDs follow 1-XXXXXXXXXX or numeric."""
        if not aicte_id or not isinstance(aicte_id, str):
            return False
        return bool(re.match(r'^(?:1-[0-9]{9,11}|[0-9]{6,12})$', aicte_id.strip()))

    @staticmethod
    def construct_mandatory_disclosure_query(inst_name: str, aicte_id: Optional[str] = None) -> str:
        """Generates precision query for official AICTE mandatory disclosure PDF."""
        if aicte_id:
            return f'"{aicte_id}" "mandatory disclosure" filetype:pdf'
        return f'"{inst_name}" aicte mandatory disclosure filetype:pdf'

    @staticmethod
    def construct_nirf_data_query(inst_name: str) -> str:
        """Generates precision query for NIRF submission document."""
        return f'"{inst_name}" nirf data filetype:pdf'

    @staticmethod
    def construct_naac_aqar_query(inst_name: str) -> str:
        """Generates query for NAAC Annual Quality Assurance Report."""
        return f'"{inst_name}" naac aqar report filetype:pdf'
