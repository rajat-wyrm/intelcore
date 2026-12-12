"""
IntelCore Document Army - Tabular Data Extractor.
Implements Camelot & Tabula style table extraction:
Identifies tabular rows (e.g. Placement Companies, Salary CTCs, Department Faculty)
from structured text and HTML tables.
"""

import re
from typing import Dict, Any, List, Optional
from bs4 import BeautifulSoup

class TabularDataExtractor:
    @staticmethod
    def extract_html_tables(html: str) -> List[List[List[str]]]:
        """Extracts structured 2D matrix rows from HTML tables."""
        soup = BeautifulSoup(html, 'html.parser')
        extracted_tables = []
        for table in soup.find_all('table'):
            table_rows = []
            for tr in table.find_all('tr'):
                cells = [td.get_text(separator=' ', strip=True) for td in tr.find_all(['td', 'th'])]
                if cells and any(c for c in cells):
                    table_rows.append(cells)
            if table_rows:
                extracted_tables.append(table_rows)
        return extracted_tables

    @staticmethod
    def parse_placement_records(table_matrix: List[List[str]]) -> List[Dict[str, Any]]:
        """Parses rows into company recruitment records."""
        records = []
        header = None
        for row in table_matrix:
            if not header:
                # First non-empty row as header
                header = [c.lower() for c in row]
                continue
            if len(row) >= 2:
                records.append({
                    'raw_row': row,
                    'company_candidate': row[0],
                    'details': row[1:]
                })
        return records
