"""
IntelCore Document Army - PyMuPDF & PyPDF Fast Document Parser.
Extracts full text, metadata, and page layouts from institutional PDFs:
- AICTE Mandatory Disclosures
- Annual Placement Reports & Brochures
- NIRF / NAAC Quality Audit Filings
"""

import io
import re
from typing import Dict, Any, List, Optional
from pypdf import PdfReader

class FastPdfParser:
    @staticmethod
    def extract_text_from_bytes(pdf_bytes: bytes, max_pages: int = 25) -> Dict[str, Any]:
        """
        Parses PDF bytes into structured page texts and combined document string.
        """
        try:
            reader = PdfReader(io.BytesIO(pdf_bytes))
            total_pages = len(reader.pages)
            pages_text = []

            for i, page in enumerate(reader.pages[:max_pages]):
                t = page.extract_text()
                if t:
                    cleaned_t = re.sub(r'\s+', ' ', t).strip()
                    pages_text.append({'page_num': i + 1, 'text': cleaned_t})

            full_text = " ".join([p['text'] for p in pages_text])
            metadata = reader.metadata or {}

            return {
                'total_pages': total_pages,
                'extracted_pages': len(pages_text),
                'full_text': full_text,
                'pages': pages_text,
                'title': str(metadata.get('/Title', '')),
                'author': str(metadata.get('/Author', '')),
                'success': True
            }
        except Exception as e:
            return {
                'total_pages': 0,
                'extracted_pages': 0,
                'full_text': '',
                'pages': [],
                'success': False,
                'error': str(e)
            }

    @classmethod
    def parse_pdf(cls, file_path: str, max_pages: int = 25) -> Any:
        class DocResult:
            def __init__(self, d):
                self.full_text = d.get('full_text', '')
                self.page_count = d.get('total_pages', 0)
        try:
            with open(file_path, 'rb') as f:
                d = cls.extract_text_from_bytes(f.read(), max_pages=max_pages)
                return DocResult(d)
        except Exception:
            return DocResult({'full_text': '', 'total_pages': 0})

PyMuPDFParser = FastPdfParser
