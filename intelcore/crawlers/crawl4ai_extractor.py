"""
IntelCore Crawler Army - Crawl4AI-Grade Structured Extractor.
Converts raw HTML into LLM-ready clean Markdown and extracts:
- Structural headings & paragraphs
- Contact tables & key value pairs
- Embedded Next.js (__NEXT_DATA__) & JSON-LD metadata
- Navigation-stripped content blocks
"""

import re
import json
from typing import Dict, Any, List, Optional, Tuple
from bs4 import BeautifulSoup

class Crawl4AiExtractor:
    @staticmethod
    def html_to_clean_markdown(html: str) -> Dict[str, Any]:
        """
        Parses HTML and extracts structured markdown along with embedded JSON states.
        """
        soup = BeautifulSoup(html, 'html.parser')

        # 1. Extract embedded Next.js or JSON-LD states
        structured_records = []
        for script in soup.find_all('script'):
            s_id = script.get('id', '')
            s_type = script.get('type', '')
            if s_id == '__NEXT_DATA__' or 'application/ld+json' in s_type:
                raw_s = script.string
                if raw_s:
                    try:
                        data = json.loads(raw_s)
                        def _flatten(val):
                            if isinstance(val, dict):
                                for k, v in val.items():
                                    if k in ['dept_name', 'contact_name', 'contact_phone', 'contact_email', 'ctg_name', 'name', 'jobTitle', 'telephone', 'email']:
                                        structured_records.append(f"{k}: {v}")
                                    _flatten(v)
                            elif isinstance(val, list):
                                for item in val:
                                    _flatten(item)
                            elif isinstance(val, str) and ('@' in val or any(rk in val.lower() for rk in ['placement', 'director', 'principal', 'dean', 'officer', 'tpo'])):
                                structured_records.append(val)
                        _flatten(data)
                    except Exception:
                        pass

        # 2. Extract Document Title
        title = soup.title.string.strip() if soup.title and soup.title.string else ""

        # 3. Strip non-content DOM elements
        for tag in soup(['script', 'style', 'nav', 'footer', 'noscript', 'header', 'svg', 'aside']):
            tag.decompose()

        # 4. Convert main text to clean markdown paragraphs
        lines = []
        for el in soup.find_all(['h1', 'h2', 'h3', 'h4', 'p', 'li', 'td', 'th']):
            t = el.get_text(separator=' ', strip=True)
            if not t:
                continue
            if el.name in ['h1', 'h2']:
                lines.append(f"\n## {t}\n")
            elif el.name in ['h3', 'h4']:
                lines.append(f"\n### {t}\n")
            elif el.name == 'li':
                lines.append(f"- {t}")
            else:
                lines.append(t)

        clean_md = "\n".join(lines)
        if structured_records:
            clean_md += "\n\n### Embedded Structured Directory Data\n" + "\n".join(structured_records)

        # Clean excess whitespace
        clean_md = re.sub(r'\n{3,}', '\n\n', clean_md).strip()

        return {
            'title': title,
            'markdown': clean_md,
            'has_structured_data': len(structured_records) > 0,
            'structured_records_count': len(structured_records)
        }

    @classmethod
    def to_clean_markdown(cls, html: str) -> str:
        res = cls.html_to_clean_markdown(html)
        return res.get('markdown', '')

Crawl4AIExtractor = Crawl4AiExtractor
