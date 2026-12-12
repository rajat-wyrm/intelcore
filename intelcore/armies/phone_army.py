"""
IntelCore Armies - Phone Intelligence Army.
Specialized mobile number validation adhering to Department of Telecommunications (DoT):
- Parses via Google libphonenumber (python-phonenumbers)
- Enforces 10-digit mobile prefix (6, 7, 8, 9)
- Quarantines PBX landlines & toll-free numbers
- Formats to DoT standard E.164 (+91 XXXXX XXXXX)
"""

from typing import Dict, Any, Optional
from intelcore.verification.phone_validator import PhoneValidator

class PhoneArmy:
    def __init__(self):
        self.validator = PhoneValidator()

    def process_phone(self, raw_phone: str) -> Dict[str, Any]:
        """
        Validates, sanitizes, and categorizes an Indian telephone number.
        """
        res = self.validator.validate_and_format_mobile(raw_phone)
        return {
            'input': raw_phone,
            'is_valid_mobile': res['is_valid'],
            'formatted_e164': res.get('formatted_e164'),
            'carrier': res.get('carrier'),
            'circle': res.get('circle'),
            'confidence': res.get('confidence', 0.0),
            'quarantine_reason': res.get('reason')
        }
