"""
IntelCore Discovery Engine - State Educational Directorates.
Provides discovery routes and affiliation verifiers for Priority 1 & 2 states:
- Gujarat (DTE Gujarat, GTU)
- Uttar Pradesh (AKTU, BTEUP, DTE UP)
- Tamil Nadu (DOTE TN, Anna University)
- Bihar (AKU, BCECEB)
- Maharashtra (DTE Maharashtra, MSBTE)
- Rajasthan (DTE Rajasthan, RTU Kota)
- Karnataka (VTU, DTE Karnataka)
"""

from typing import Dict, Any, List, Optional

STATE_DIRECTORATES = {
    'Gujarat': {
        'dte_portal': 'https://dte.gujarat.gov.in',
        'affiliating_univs': ['Gujarat Technological University', 'Gujarat University', 'Nirma University', 'MSU Baroda'],
        'official_tld_suffixes': ['.ac.in', '.edu.in', '.cteguj.in', '.gujarat.gov.in']
    },
    'Uttar Pradesh': {
        'dte_portal': 'https://dte.up.gov.in',
        'affiliating_univs': ['Dr. A.P.J. Abdul Kalam Technical University (AKTU)', 'HBTU Kanpur', 'MMMUT Gorakhpur'],
        'official_tld_suffixes': ['.ac.in', '.edu.in', '.aktu.ac.in', '.up.gov.in']
    },
    'Tamil Nadu': {
        'dte_portal': 'https://dte.tn.gov.in',
        'affiliating_univs': ['Anna University Chennai', 'Madras University', 'Bharathiar University'],
        'official_tld_suffixes': ['.ac.in', '.edu.in', '.annauniv.edu', '.tn.gov.in']
    },
    'Maharashtra': {
        'dte_portal': 'https://dtemaharashtra.gov.in',
        'affiliating_univs': ['Savitribai Phule Pune University', 'Mumbai University', 'DBATU Lonere'],
        'official_tld_suffixes': ['.ac.in', '.edu.in', '.dtemaharashtra.gov.in']
    },
    'Karnataka': {
        'dte_portal': 'https://dtek.karnataka.gov.in',
        'affiliating_univs': ['Visvesvaraya Technological University (VTU)', 'Bangalore University'],
        'official_tld_suffixes': ['.ac.in', '.edu.in', '.vtu.ac.in']
    },
    'Rajasthan': {
        'dte_portal': 'https://hte.rajasthan.gov.in',
        'affiliating_univs': ['Rajasthan Technical University (RTU)', 'BTU Bikaner'],
        'official_tld_suffixes': ['.ac.in', '.edu.in', '.rtu.ac.in']
    },
    'Bihar': {
        'dte_portal': 'https://bceceboard.bihar.gov.in',
        'affiliating_univs': ['Aryabhatta Knowledge University (AKU) Patna', 'Patna University'],
        'official_tld_suffixes': ['.ac.in', '.edu.in', '.bihar.gov.in']
    },
    'Haryana': {
        'dte_portal': 'https://highereduhry.ac.in',
        'affiliating_univs': ['Kurukshetra University', 'Maharshi Dayanand University (MDU) Rohtak', 'JC Bose UST YMCA'],
        'official_tld_suffixes': ['.ac.in', '.edu.in', '.highereduhry.ac.in']
    }
}

class StateDirectorateDiscovery:
    @staticmethod
    def get_directorate_info(state: str) -> Optional[Dict[str, Any]]:
        return STATE_DIRECTORATES.get(state)

    @staticmethod
    def is_state_affiliated_domain(url: str, state: str) -> bool:
        info = STATE_DIRECTORATES.get(state)
        if not info:
            return False
        url_lower = url.lower()
        return any(suf in url_lower for suf in info['official_tld_suffixes'])
