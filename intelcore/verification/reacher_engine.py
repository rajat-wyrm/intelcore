"""
IntelCore Verification Engine - Native Reacher Rust Core.
Bridges with the compiled check-if-email-exists Rust binary (reacher_rs)
for live SMTP socket probing, catch-all detection, and RFC 5322 validation.
"""

import subprocess
import json
import os
from typing import Dict, Any, List, Optional
from intelcore.config import resolve_reacher_bin
from intelcore.verification.disposable_detector import DisposableDetector
from intelcore.verification.dns_mx_resolver import DnsMxResolver

REACHER_BIN_DEFAULT = resolve_reacher_bin()

class ReacherEngine:
    def __init__(self, bin_path: Optional[str] = None):
        self.bin_path = bin_path or resolve_reacher_bin()
        self.dns = DnsMxResolver()
        self.disposable = DisposableDetector()
        self._cache: Dict[str, Dict[str, Any]] = {}

    def verify_email(self, email: str) -> Dict[str, Any]:
        """
        Executes Reacher email deliverability check.
        """
        if not email or '@' not in email:
            return {
                'email': email,
                'is_deliverable': False,
                'reacher_verdict': 'UNDELIVERABLE',
                'details': 'Invalid format'
            }

        email = email.strip().lower()
        if email in self._cache:
            return self._cache[email]

        domain = email.split('@')[1]
        is_disp = self.disposable.is_disposable(email)
        is_role = self.disposable.is_role_account(email)

        if is_disp:
            verdict = {
                'email': email,
                'is_deliverable': False,
                'is_reachable': 'invalid',
                'reacher_verdict': 'UNDELIVERABLE',
                'syntax_valid': True,
                'mx_accepts_mail': False,
                'is_disposable': True,
                'is_role_account': is_role,
                'details': 'Disposable email provider'
            }
            self._cache[email] = verdict
            return verdict

        # Run Rust reacher binary if present
        if os.path.exists(self.bin_path):
            try:
                proc = subprocess.run(
                    [self.bin_path],
                    input=f"{email}\n",
                    text=True,
                    capture_output=True,
                    timeout=5.0
                )
                if proc.returncode == 0 and proc.stdout.strip():
                    data = json.loads(proc.stdout.strip())
                    res = data.get('result', {})
                    syntax = res.get('syntax', {})
                    mx = res.get('mx', {})
                    smtp = res.get('smtp', {})
                    is_reach = res.get('is_reachable', 'unknown')
                    can_smtp = smtp.get('can_connect_smtp', False)
                    smtp_deliv = smtp.get('is_deliverable', False)
                    is_disabled = smtp.get('is_disabled', False)
                    accepts_mail = mx.get('accepts_mail', False)

                    # Strict deliverability: never mark 'invalid' or SMTP-rejected mailboxes as deliverable
                    if is_reach == 'invalid' or not accepts_mail or is_disabled:
                        is_deliverable = False
                    elif can_smtp:
                        is_deliverable = bool(smtp_deliv)
                    else:
                        is_deliverable = is_reach in ('safe', 'risky')

                    v = {
                        'email': email,
                        'is_deliverable': is_deliverable,
                        'is_reachable': is_reach,
                        'reacher_verdict': 'DELIVERABLE' if is_deliverable else ('BOUNCE_INVALID' if can_smtp or not accepts_mail else 'UNKNOWN_TIMEOUT'),
                        'syntax_valid': syntax.get('is_valid_syntax', False),
                        'mx_accepts_mail': accepts_mail,
                        'mx_records': mx.get('records', []),
                        'can_connect_smtp': can_smtp,
                        'smtp_is_deliverable': smtp_deliv,
                        'is_catch_all': smtp.get('is_catch_all', False),
                        'is_disposable': False,
                        'is_role_account': is_role
                    }
                    self._cache[email] = v
                    return v
            except Exception:
                pass

        # Python fallback check
        has_mx, mx_recs = self.dns.resolve_mx(domain)
        fallback = {
            'email': email,
            'is_deliverable': has_mx,
            'is_reachable': 'safe' if has_mx else 'invalid',
            'reacher_verdict': 'DELIVERABLE' if has_mx else 'UNDELIVERABLE',
            'syntax_valid': True,
            'mx_accepts_mail': has_mx,
            'mx_records': mx_recs,
            'can_connect_smtp': False,
            'is_catch_all': False,
            'is_disposable': False,
            'is_role_account': is_role
        }
        self._cache[email] = fallback
        return fallback
