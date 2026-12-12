"""
IntelCore OSINT Army - SpiderFoot Multi-Source Correlator.
Correlates domain intelligence, MX records, TLS certificate issuer,
and IP hosting infrastructure to verify institutional authenticity.
"""

import socket
import ssl
from typing import Dict, Any, List, Optional
import dns.resolver

class SpiderfootCorrelator:
    def __init__(self, timeout: float = 3.0):
        self.timeout = timeout
        self.resolver = dns.resolver.Resolver()
        self.resolver.nameservers = ['8.8.8.8', '1.1.1.1', '8.8.4.4']
        self.resolver.lifetime = timeout
        self.resolver.timeout = timeout

    def correlate_target(self, domain: str) -> Dict[str, Any]:
        """
        Runs passive infrastructure correlation on an educational domain.
        """
        clean_domain = domain.lower().replace('www.', '').strip('/')
        ip_addresses = []
        mx_records = []
        cert_issuer = None

        # 1. DNS A record lookup
        try:
            answers = self.resolver.resolve(clean_domain, 'A')
            ip_addresses = [str(r) for r in answers]
        except Exception:
            pass

        # 2. DNS MX lookup
        try:
            answers = self.resolver.resolve(clean_domain, 'MX')
            mx_records = [str(r.exchange).rstrip('.') for r in answers]
        except Exception:
            pass

        # 3. TLS Certificate inspection
        try:
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            with socket.create_connection((clean_domain, 443), timeout=self.timeout) as sock:
                with ctx.wrap_socket(sock, server_hostname=clean_domain) as ssock:
                    cert = ssock.getpeercert()
                    if cert:
                        cert_issuer = str(cert.get('issuer', ''))
        except Exception:
            pass

        return {
            'domain': clean_domain,
            'ip_addresses': ip_addresses,
            'mx_records': mx_records,
            'tls_active': bool(cert_issuer),
            'has_mail_infrastructure': len(mx_records) > 0,
            'is_authoritative_educational_domain': any(clean_domain.endswith(suf) for suf in ['.ac.in', '.edu.in', '.gov.in'])
        }

SpiderFootCorrelator = SpiderfootCorrelator
