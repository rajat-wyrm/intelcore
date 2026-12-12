"""
IntelCore Document Army - Docling & Marker Document Structure Converter.
Converts extracted document blocks into structured Markdown with hierarchy:
- Executive summaries
- Placement statistic sections
- Key contact matrices
"""

import re
from typing import Dict, Any, List

class DoclingMarkerConverter:
    @staticmethod
    def structure_document_markdown(raw_text: str, doc_title: str = "Document") -> str:
        """
        Structures unstructured text into Markdown sections based on institutional keywords.
        """
        lines = raw_text.split('. ')
        sections = {
            'Leadership & Administration': [],
            'Training & Placements': [],
            'Accreditations & Regulatory (AICTE/NIRF)': [],
            'General Information': []
        }

        for sentence in lines:
            s_clean = sentence.strip()
            if not s_clean:
                continue
            s_lower = s_clean.lower()
            if any(k in s_lower for k in ['placement', 'tpo', 'recruitment', 'salary', 'package', 'offer', 'company']):
                sections['Training & Placements'].append(s_clean)
            elif any(k in s_lower for k in ['principal', 'director', 'vice chancellor', 'dean', 'head of department', 'hod']):
                sections['Leadership & Administration'].append(s_clean)
            elif any(k in s_lower for k in ['aicte', 'naac', 'nba', 'nirf', 'aishe', 'accreditation']):
                sections['Accreditations & Regulatory (AICTE/NIRF)'].append(s_clean)
            else:
                if len(sections['General Information']) < 15:
                    sections['General Information'].append(s_clean)

        md_output = [f"# {doc_title}\n"]
        for sec_name, items in sections.items():
            if items:
                md_output.append(f"## {sec_name}\n")
                md_output.append(". ".join(items[:20]) + ".\n")

        return "\n".join(md_output)
