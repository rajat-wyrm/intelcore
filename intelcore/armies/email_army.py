"""
IntelCore Armies - Email Intelligence Army.
Handles end-to-end email discovery, syntax validation, MX resolution,
disposable domain filtering, and native Reacher live SMTP probing.
"""

from typing import Dict, Any, List, Optional
from intelcore.verification.reacher_engine import ReacherEngine
from intelcore.verification.disposable_detector import DisposableDetector

class EmailArmy:
    def __init__(self, reacher: Optional[ReacherEngine] = None):
        self.reacher = reacher or ReacherEngine()
        self.disposable = DisposableDetector()

    def process_email(self, email: str) -> Dict[str, Any]:
        """
        Executes complete verification pipeline for an email address.
        """
        if not email or '@' not in email:
            return {'email': email, 'is_valid': False, 'verdict': 'INVALID_SYNTAX'}

        clean_email = email.lower().strip()
        is_disp = self.disposable.is_disposable(clean_email)
        is_role = self.disposable.is_role_account(clean_email)

        if is_disp:
            return {
                'email': clean_email,
                'is_valid': False,
                'is_deliverable': False,
                'verdict': 'DISPOSABLE_BLACKLISTED',
                'is_role': is_role
            }

        reacher_res = self.reacher.verify_email(clean_email)
        return {
            'email': clean_email,
            'is_valid': reacher_res['syntax_valid'],
            'is_deliverable': reacher_res['is_deliverable'],
            'verdict': reacher_res['reacher_verdict'],
            'can_connect_smtp': reacher_res.get('can_connect_smtp', False),
            'mx_records': reacher_res.get('mx_records', []),
            'is_role': is_role
        }
