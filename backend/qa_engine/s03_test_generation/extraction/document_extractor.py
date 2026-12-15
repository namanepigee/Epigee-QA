"""Validates the format and extracts the text, preserving pages, sections and metadata."""
from __future__ import annotations

from shared.utils.errors import ValidationError

from .extractors import ExtractedDocument, extract_docx, extract_pdf, extract_txt
from .file_validator import validate_file


def extract_document(data: bytes, original_filename: str) -> ExtractedDocument:
    v = validate_file(data, original_filename)
    if v.detected_format == "pdf":
        return extract_pdf(data, v.sanitized_filename)
    if v.detected_format == "docx":
        return extract_docx(data, v.sanitized_filename)
    if v.detected_format == "txt":
        return extract_txt(data, v.sanitized_filename)
    raise ValidationError(f"Unsupported document format: {v.detected_format}")
