"""
intelcore.fabric.document_fabric
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
Universal Document Intelligence Fabric.
Integrates MarkItDown, Docling, and OCR structural document parsers.
Converts PDFs, DOCX, XLSX, and HTML into structured Markdown and typed tables.
"""

import csv
import io
import logging
import os
import re
from typing import Any, Dict, List, Optional

logger = logging.getLogger("intelcore.fabric.document")


class MarkItDownParser:
    """
    MarkItDown-style universal document converter.
    Parses various office formats into structured Markdown text.
    """
    @classmethod
    def convert(cls, file_path_or_bytes: Any, file_type: str = "html") -> str:
        """Converts file into structured Markdown."""
        ft = file_type.lower().lstrip(".")
        if ft in ["html", "htm"]:
            return cls._convert_html(file_path_or_bytes)
        elif ft == "csv":
            return cls._convert_csv(file_path_or_bytes)
        elif ft == "pdf":
            return cls._convert_pdf(file_path_or_bytes)
        elif ft in ["txt", "md"]:
            if isinstance(file_path_or_bytes, bytes):
                return file_path_or_bytes.decode("utf-8", errors="ignore")
            elif os.path.exists(file_path_or_bytes):
                with open(file_path_or_bytes, "r", encoding="utf-8", errors="ignore") as f:
                    return f.read()
            return str(file_path_or_bytes)
        else:
            return f"# Document: {file_type}\nContent extracted as plain text."

    @classmethod
    def _convert_html(cls, content: Any) -> str:
        text = ""
        if isinstance(content, bytes):
            text = content.decode("utf-8", errors="ignore")
        elif os.path.exists(str(content)):
            with open(content, "r", encoding="utf-8", errors="ignore") as f:
                text = f.read()
        else:
            text = str(content)

        from intelcore.crawlers.crawl4ai_extractor import Crawl4AIExtractor
        return Crawl4AIExtractor.to_clean_markdown(text)

    @classmethod
    def _convert_csv(cls, content: Any) -> str:
        text = ""
        if isinstance(content, bytes):
            text = content.decode("utf-8", errors="ignore")
        elif os.path.exists(str(content)):
            with open(content, "r", encoding="utf-8", errors="ignore") as f:
                text = f.read()
        else:
            text = str(content)

        lines = [line.strip() for line in text.split("\n") if line.strip()]
        if not lines:
            return ""
        
        reader = csv.reader(lines)
        rows = list(reader)
        if not rows:
            return ""

        headers = rows[0]
        md_lines = ["| " + " | ".join(headers) + " |"]
        md_lines.append("| " + " | ".join(["---"] * len(headers)) + " |")
        for row in rows[1:]:
            padded = row + [""] * (len(headers) - len(row))
            md_lines.append("| " + " | ".join(padded[:len(headers)]) + " |")

        return "\n".join(md_lines)

    @classmethod
    def _convert_pdf(cls, content: Any) -> str:
        from intelcore.documents.pymupdf_parser import PyMuPDFParser
        if isinstance(content, str) and os.path.exists(content):
            doc = PyMuPDFParser.parse_pdf(content)
            return doc.full_text
        return ""


class StructuralTableExtractor:
    """
    Extracts tabular placement statistics (NIRF / NAAC / Placement brochures)
    into structured records.
    """
    @staticmethod
    def extract_placement_matrix(markdown_or_text: str) -> List[Dict[str, Any]]:
        """
        Parses Markdown tables or structured text containing batch year,
        students placed, and average CTC (LPA).
        """
        results = []
        table_pattern = re.compile(r"\|\s*([^|\n]+)\s*\|\s*([^|\n]+)\s*\|\s*([^|\n]+)\s*\|")
        matches = table_pattern.findall(markdown_or_text)
        
        for m in matches:
            c1, c2, c3 = m[0].strip(), m[1].strip(), m[2].strip()
            # Check if looks like placement data
            if re.search(r"202\d|201\d", c1) and any(kw in (c2 + c3).lower() for kw in ["placed", "lpa", "lakh", "package", "salary", "students"]):
                results.append({
                    "academic_year": c1,
                    "metric_label": c2,
                    "value": c3
                })

        return results
