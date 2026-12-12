"""
IntelCore Swarm Core Engine
Multi-threaded, multi-source harvester & verifier for Indian College Intelligence.
Strict Zero-Fabrication, Strict No +91 Mobile extraction, Real-Time Reacher SMTP validation.
"""

import os
import re
import sys
import json
import time
import socket
import sqlite3
import urllib.parse
from typing import Dict, Any, List, Optional, Tuple
from bs4 import BeautifulSoup
import httpx

# IntelCore verification imports
from intelcore.verification.phone_validator import PhoneValidator
from intelcore.verification.reacher_engine import ReacherEngine

PHONE_VALIDATOR = PhoneValidator()
REACHER_ENGINE = ReacherEngine()

import random

HUMAN_USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:132.0) Gecko/20100101 Firefox/132.0",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Edge/130.0.0.0 Safari/537.36"
]

def get_human_headers() -> Dict[str, str]:
    return {
        "User-Agent": random.choice(HUMAN_USER_AGENTS),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9,hi;q=0.8",
        "Accept-Encoding": "gzip, deflate",
        "DNT": "1",
        "Connection": "keep-alive",
        "Upgrade-Insecure-Requests": "1",
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "none",
        "Sec-Fetch-User": "?1"
    }

ROLE_KEYWORDS = {
    "Principal": ["principal", "head of institute", "principal office"],
    "Director": ["director", "director general", "dean"],
    "TPO": ["tpo", "training and placement", "placement officer", "placement cell", "training & placement"],
    "Registrar": ["registrar", "administrative officer", "admin officer"],
    "Nodal Officer": ["nodal officer", "aishe coordinator", "admission incharge", "admission officer"]
}

# Comprehensive Indian Mobile Regex: handles 98147-99222, 98147 99222, 9814799222, +91-9814799222
CLEAN_MOBILE_REGEX = re.compile(r'(?:\+91[\s\-]?)?(?:0)?([6-9]\d{4}[\s\-]?\d{5}|[6-9]\d{9})')
LANDLINE_REGEX = re.compile(r'\b(0\d{2,4}[\s\-]?[1-9]\d{5,7})\b')
EMAIL_REGEX = re.compile(r'[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+')

def cf_decode_email(cf_hex: str) -> Optional[str]:
    """Decodes Cloudflare email protection tokens."""
    try:
        k = int(cf_hex[:2], 16)
        return ''.join(chr(int(cf_hex[i:i+2], 16) ^ k) for i in range(2, len(cf_hex), 2))
    except Exception:
        return None

def normalize_mobile(raw_phone: str) -> Optional[str]:
    """
    Extracts strictly a 10-digit Indian mobile number verbatim (NO +91).
    Starts with 6, 7, 8, or 9.
    """
    if not raw_phone:
        return None
    digits = re.sub(r'\D', '', str(raw_phone))
    if len(digits) == 12 and digits.startswith('91'):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith('0'):
        digits = digits[1:]
        
    if len(digits) == 10 and digits[0] in '6789':
        # Filter obvious repeating dummy numbers
        if len(set(digits)) > 2 and not digits.startswith(('1800', '1860')):
            return digits
    return None

def extract_contacts_from_html(html_text: str, source_url: str) -> Dict[str, Any]:
    """
    Parses HTML content to extract direct contact person, designation, 10-digit mobile, landline, and emails.
    Zero fabrication - verbatim extraction only.
    """
    res = {
        "contact_name": None,
        "contact_designation": None,
        "primary_mobile": None,
        "secondary_mobile": None,
        "landline": None,
        "emails": [],
        "role_email_mapping": [],
        "source_url": source_url
    }
    
    soup = BeautifulSoup(html_text, 'html.parser')
    
    # 1. Cloudflare protected email decoding
    decoded_emails = []
    for cf_elem in soup.find_all(attrs={'data-cfemail': True}):
        em = cf_decode_email(cf_elem['data-cfemail'])
        if em and '@' in em:
            decoded_emails.append(em.lower())
            
    text = soup.get_text(separator=' ')
    
    # Extract plain emails
    found_emails = list(set(EMAIL_REGEX.findall(text) + decoded_emails))
    valid_emails = [e.lower() for e in found_emails if not any(e.lower().endswith(ext) for ext in ['.png', '.jpg', '.jpeg', '.gif', '.webp', '.svg'])]
    
    # Extract STD Landlines verbatim
    landline_matches = LANDLINE_REGEX.findall(text)
    if landline_matches and not res["landline"]:
        res["landline"] = landline_matches[0].strip()
        
    # Extract 10-digit mobiles verbatim (including hyphenated)
    raw_mobiles = CLEAN_MOBILE_REGEX.findall(text)
    unique_mobiles = []
    for m in raw_mobiles:
        m_clean = normalize_mobile(m)
        if m_clean and m_clean not in unique_mobiles:
            unique_mobiles.append(m_clean)
                
    # Search structured tables for Principal / Director / TPO
    for tr in soup.find_all('tr'):
        tr_text = tr.get_text(separator=' | ')
        tr_lower = tr_text.lower()
        for role, kws in ROLE_KEYWORDS.items():
            if any(kw in tr_lower for kw in kws):
                # Check for mobile in this row
                row_m = CLEAN_MOBILE_REGEX.findall(tr_text)
                for rm in row_m:
                    rm_clean = normalize_mobile(rm)
                    if rm_clean:
                        res["primary_mobile"] = rm_clean
                        res["contact_designation"] = role
                        # Try finding person name
                        parts = [p.strip() for p in tr_text.split('|') if p.strip()]
                        for p in parts:
                            if any(t in p.lower() for t in ['dr.', 'prof.', 'mr.', 'mrs.', 'shri', 'smt']) and len(p.split()) <= 4:
                                res["contact_name"] = p
                                break
                        break
            if res["primary_mobile"]:
                break
        if res["primary_mobile"]:
            break
            
    if not res["primary_mobile"] and len(unique_mobiles) >= 1:
        res["primary_mobile"] = unique_mobiles[0]
    if len(unique_mobiles) >= 2 and not res["secondary_mobile"]:
        res["secondary_mobile"] = unique_mobiles[1] if unique_mobiles[1] != res["primary_mobile"] else None
        
    res["emails"] = valid_emails
    return res

def crawl_college_website(base_url: str) -> Optional[Dict[str, Any]]:
    """
    Crawls home page and prioritizes /contact, /contacts, /staff, /faculty, /tpo, /placement.
    """
    if not base_url:
        return None
        
    url = base_url.strip()
    if not url.startswith(('http://', 'https://')):
        url = 'http://' + url
        
    parsed = urllib.parse.urlparse(url)
    base_domain = f"{parsed.scheme}://{parsed.netloc}"
    
    target_paths = ["", "/contact", "/contacts", "/contact-us", "/staff", "/faculty", "/administration", "/tpo", "/placement", "/about-us"]
    client = httpx.Client(headers=get_human_headers(), timeout=6.0, follow_redirects=True, verify=False)
    
    collected_data = None
    for path in target_paths:
        target_url = urllib.parse.urljoin(base_domain, path)
        try:
            time.sleep(random.uniform(0.05, 0.15))
            resp = client.get(target_url, headers=get_human_headers())
            if resp.status_code == 200 and len(resp.text) > 200:
                contacts = extract_contacts_from_html(resp.text, target_url)
                if contacts["primary_mobile"] or len(contacts["emails"]) > 0 or contacts["landline"]:
                    if not collected_data:
                        collected_data = contacts
                    else:
                        # Merge deeper insights
                        if not collected_data["primary_mobile"] and contacts["primary_mobile"]:
                            collected_data["primary_mobile"] = contacts["primary_mobile"]
                            collected_data["contact_name"] = contacts["contact_name"]
                            collected_data["contact_designation"] = contacts["contact_designation"]
                            collected_data["source_url"] = target_url
                        if not collected_data["landline"] and contacts["landline"]:
                            collected_data["landline"] = contacts["landline"]
                        for em in contacts["emails"]:
                            if em not in collected_data["emails"]:
                                collected_data["emails"].append(em)
                                
                    if collected_data["primary_mobile"] and len(collected_data["emails"]) > 0:
                        break
        except Exception:
            continue
            
    client.close()
    return collected_data
