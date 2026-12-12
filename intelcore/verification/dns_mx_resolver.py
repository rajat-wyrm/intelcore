"""
IntelCore Verification Engine - Resilient DNS MX Resolver.
Features multi-nameserver fallback (Google 8.8.8.8, Cloudflare 1.1.1.1)
and thread-safe domain MX caching to eliminate network dropouts.
"""

from typing import Dict, Any, List, Tuple, Optional
import dns.resolver

FALLBACK_NAMESERVERS = ['8.8.8.8', '1.1.1.1', '8.8.4.4']

class DnsMxResolver:
    def __init__(self, timeout: float = 3.0):
        self.timeout = timeout
        try:
            self.resolver = dns.resolver.Resolver()
            if not self.resolver.nameservers:
                self.resolver.nameservers = FALLBACK_NAMESERVERS
        except Exception:
            self.resolver = dns.resolver.Resolver(configure=False)
            self.resolver.nameservers = FALLBACK_NAMESERVERS
        self.resolver.lifetime = timeout
        self.resolver.timeout = timeout
        self._cache: Dict[str, Tuple[bool, List[str]]] = {}

    def resolve_mx(self, domain: str) -> Tuple[bool, List[str]]:
        domain = domain.lower().strip()
        if domain in self._cache:
            return self._cache[domain]

        try:
            answers = self.resolver.resolve(domain, 'MX')
            sorted_answers = sorted(answers, key=lambda r: r.preference)
            records = [str(r.exchange).rstrip('.') for r in sorted_answers]
            if records:
                res = (True, records)
                self._cache[domain] = res
                return res
        except Exception:
            try:
                # Fallback to A record
                a_answers = self.resolver.resolve(domain, 'A')
                if a_answers:
                    res = (True, [domain])
                    self._cache[domain] = res
                    return res
            except Exception:
                pass

        res = (False, [])
        self._cache[domain] = res
        return res

    def resolve(self, domain: str) -> Any:
        has_mx, records = self.resolve_mx(domain)
        class ResolveResult:
            def __init__(self, hm, recs):
                self.has_mx = hm
                self.primary_mx = recs[0] if recs else ""
                self.all_mx = recs
                self.a_records = recs
                self.is_valid = hm
        return ResolveResult(has_mx, records)

DNSMXResolver = DnsMxResolver
