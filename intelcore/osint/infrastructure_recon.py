"""
IntelCore OSINT Army - Web-Check & Infrastructure Recon.
Identifies server technologies, CMS, frameworks, and web headers
(reNgine / WhatWeb / Web-Check methodology) for legitimate institutional targets.
"""

from typing import Dict, Any, List, Optional
import httpx

class InfrastructureRecon:
    def __init__(self, timeout: float = 4.0):
        self.client = httpx.Client(timeout=timeout, follow_redirects=True, verify=False)

    def analyze_web_stack(self, url: str) -> Dict[str, Any]:
        """
        Inspects HTTP response headers and DOM signatures to detect web stack and CMS.
        """
        techs = []
        server_header = ""
        powered_by = ""

        try:
            resp = self.client.get(url)
            server_header = resp.headers.get('server', '')
            powered_by = resp.headers.get('x-powered-by', '')

            if server_header:
                techs.append(f"Server: {server_header}")
            if powered_by:
                techs.append(f"Framework: {powered_by}")

            body_sample = resp.text[:15000].lower()
            if 'wp-content' in body_sample:
                techs.append("CMS: WordPress")
            elif 'drupal' in body_sample:
                techs.append("CMS: Drupal")
            elif '__next_data__' in body_sample:
                techs.append("Frontend: Next.js (SPA)")
            elif 'react' in body_sample:
                techs.append("Frontend: React")
        except Exception:
            pass

        return {
            'url': url,
            'server': server_header,
            'powered_by': powered_by,
            'detected_technologies': techs
        }
