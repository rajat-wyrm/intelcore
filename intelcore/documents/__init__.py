"""
intelcore.documents
~~~~~~~~~~~~~~~~~~~
Universal Document Intelligence, OCR & Table Extraction.
"""

from intelcore.documents.pymupdf_parser import PyMuPDFParser, FastPdfParser
from intelcore.documents.docling_marker import DoclingMarkerConverter
from intelcore.documents.ocr_vision_fabric import (
    OCRVisionExtractor,
    AcademicDocumentUnderstanding,
    TikaUnstructuredConverter,
    SemanticChunker
)
from intelcore.documents.table_extractor import TabularDataExtractor

TableExtractor = TabularDataExtractor

__all__ = [
    "PyMuPDFParser",
    "FastPdfParser",
    "DoclingMarkerConverter",
    "OCRVisionExtractor",
    "AcademicDocumentUnderstanding",
    "TikaUnstructuredConverter",
    "SemanticChunker",
    "TabularDataExtractor",
    "TableExtractor"
]
