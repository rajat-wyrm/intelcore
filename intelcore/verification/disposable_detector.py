"""
IntelCore Verification Engine - Disposable Email & Role Account Detector.
Maintains comprehensive MailChecker lists of temporary domains
and institutional generic mailboxes (enforcing Rule 5 quarantine).
"""

from typing import Set

DISPOSABLE_DOMAINS: Set[str] = {
    'mailinator.com', 'tempmail.com', '10minutemail.com', 'guerrillamail.com',
    'throwawaymail.com', 'sharklasers.com', 'getairmail.com', 'yopmail.com',
    'temp-mail.org', 'trashmail.com', 'dispostable.com', 'maildrop.cc',
    'inboxkitten.com', 'fakeinbox.com', 'burnermail.io', 'mytemp.email'
}

GENERIC_ROLE_PREFIXES: Set[str] = {
    'info', 'contact', 'support', 'admissions', 'admission', 'admin',
    'enquiry', 'query', 'office', 'helpdesk', 'principal_office', 'general',
    'registrar_office', 'director_office', 'feedback', 'careers', 'jobs',
    'billing', 'sales', 'marketing', 'press', 'media', 'webmaster', 'noreply'
}

class DisposableDetector:
    @staticmethod
    def is_disposable(email: str) -> bool:
        if not email or '@' not in email:
            return False
        domain = email.split('@')[1].lower().strip()
        return domain in DISPOSABLE_DOMAINS

    @staticmethod
    def is_role_account(email: str) -> bool:
        if not email or '@' not in email:
            return False
        local = email.split('@')[0].lower().strip()
        clean = "".join(c for c in local if c.isalpha())
        return clean in GENERIC_ROLE_PREFIXES or any(local.startswith(p + '.') or local.startswith(p + '_') for p in GENERIC_ROLE_PREFIXES)
