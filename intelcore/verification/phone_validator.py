"""
IntelCore Verification Engine - Phone Number Validator.
Integrates Google libphonenumber (python-phonenumbers) with
India Department of Telecommunications (DoT) National Numbering Plan rules:
- Strictly enforces 10-digit mobile series starting with 6, 7, 8, or 9
- Quarantines PBX landlines, STD code switches, and toll-free numbers (Rule 9)
- Formats strictly as DoT E.164: +91 XXXXX XXXXX
"""

import re
from typing import Dict, Any, Optional
import phonenumbers
from phonenumbers import geocoder, carrier

INDIAN_MOBILE_REGEX = re.compile(r'(?:(?:\+91|91|0)[-.\s]?)?([6-9]\d{4}[-.\s]?\d{5})\b')

class PhoneValidator:
    @staticmethod
    def validate_and_format_mobile(raw_phone: str) -> Dict[str, Any]:
        """
        Parses and validates an Indian mobile number using Google libphonenumber & DoT series rules.
        """
        if not raw_phone or not isinstance(raw_phone, str):
            return {'is_valid': False, 'formatted_e164': None, 'reason': 'Empty or invalid type'}

        # 1. Quick rule: Check toll-free quarantine
        digits = re.sub(r'\D', '', raw_phone)
        if digits.startswith(('1800', '1860', '011', '022', '033', '044', '079', '080')):
            return {'is_valid': False, 'formatted_e164': None, 'reason': 'Quarantined landline or toll-free PBX'}

        # 2. Try parsing with Google libphonenumber
        try:
            parsed = phonenumbers.parse(raw_phone, "IN")
            if phonenumbers.is_valid_number(parsed):
                num_type = phonenumbers.number_type(parsed)
                # Ensure it is a mobile number
                if num_type in [phonenumbers.PhoneNumberType.MOBILE, phonenumbers.PhoneNumberType.FIXED_LINE_OR_MOBILE]:
                    nat_num = str(parsed.national_number)
                    if len(nat_num) == 10 and nat_num[0] in '6789':
                        formatted = f"+91 {nat_num[:5]} {nat_num[5:]}"
                        car_name = carrier.name_for_number(parsed, "en") or "Indian Telecom"
                        geo_loc = geocoder.description_for_number(parsed, "en") or "India"
                        return {
                            'is_valid': True,
                            'formatted_e164': formatted,
                            'national_number': nat_num,
                            'carrier': car_name,
                            'circle': geo_loc,
                            'confidence': 1.0
                        }
        except Exception:
            pass

        # 3. Fallback regex for standard 10-digit format
        m = INDIAN_MOBILE_REGEX.search(raw_phone)
        if m:
            clean_digits = re.sub(r'\D', '', m.group(1))
            if len(clean_digits) == 10 and clean_digits[0] in '6789':
                formatted = f"+91 {clean_digits[:5]} {clean_digits[5:]}"
                return {
                    'is_valid': True,
                    'formatted_e164': formatted,
                    'national_number': clean_digits,
                    'carrier': 'Indian Mobile Operator',
                    'circle': 'India',
                    'confidence': 0.95
                }

        return {'is_valid': False, 'formatted_e164': None, 'reason': 'Non-conforming Indian mobile number'}
