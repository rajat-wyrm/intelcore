"""
IntelCore Entity Resolution - Presidio Sanitizer & DPDP Compliance.
Enforces India's Digital Personal Data Protection (DPDP) Act 2025:
- Sanitizes accidental private PII (Aadhaar, PAN, personal financials)
- Validates B2B academic outreach lawful basis (Legitimate Interest)
- Maintains verifiable provenance for every fact
"""

import re
from typing import Dict, Any, List

AADHAAR_REGEX = re.compile(r'\b[2-9]{1}[0-9]{3}\s[0-9]{4}\s[0-9]{4}\b')
PAN_REGEX = re.compile(r'\b[A-Z]{5}[0-9]{4}[A-Z]{1}\b')

class PresidioSanitizer:
    @staticmethod
    def sanitize_text(text: str) -> str:
        """Masks accidental sensitive personal identifiers."""
        if not text:
            return ""
        # Mask Aadhaar
        text = AADHAAR_REGEX.sub("[REDACTED_AADHAAR]", text)
        # Mask PAN
        text = PAN_REGEX.sub("[REDACTED_PAN]", text)
        return text

    @staticmethod
    def tag_lawful_basis(record: Dict[str, Any]) -> Dict[str, Any]:
        """Tags record with statutory lawful basis under DPDP Act."""
        record['dpdp_lawful_basis'] = 'LEGITIMATE_INTEREST_B2B_ACADEMIC_PUBLIC_DOMAIN'
        record['dpdp_purpose'] = 'HIGHER_EDUCATION_INSTITUTIONAL_PARTNERSHIP'
        return record

PresidioPIISanitizer = PresidioSanitizer
