"""Validates size, extension and the real format (magic bytes) of an uploaded document."""
from __future__ import annotations

import os
from dataclasses import dataclass

from shared.config import env
from shared.utils.errors import ValidationError

PDF_MAGIC = b"%PDF-"
ZIP_MAGIC = b"PK\x03\x04"


@dataclass
class FileValidationResult:
    detected_format: str  # pdf | docx | txt
    sanitized_filename: str
    file_size_bytes: int


def validate_file(data: bytes, original_filename: str) -> FileValidationResult:
    if not data:
        raise ValidationError("Uploaded file is empty (0 bytes). Please upload a valid document.")
    max_bytes = env.MAX_UPLOAD_MB * 1024 * 1024
    if len(data) > max_bytes:
        raise ValidationError(f"File size ({len(data) / (1024 * 1024):.2f} MB) exceeds maximum allowed upload limit of {env.MAX_UPLOAD_MB} MB.")
    ext = os.path.splitext(original_filename or "")[1].lower()
    if ext not in (".pdf", ".docx", ".txt"):
        raise ValidationError(f"Unsupported file extension '{ext or 'none'}'. Supported formats are .pdf, .docx, and .txt.")
    return FileValidationResult(_inspect_magic_bytes(data, ext), os.path.basename(original_filename), len(data))


def _inspect_magic_bytes(data: bytes, ext: str) -> str:
    """Verifies magic bytes to prevent MIME type spoofing and extension tampering."""
    if data[:5] == PDF_MAGIC:
        if ext != ".pdf":
            raise ValidationError(f"Extension mismatch: File contains PDF binary header but was uploaded as '{ext}'.")
        return "pdf"
    if data[:4] == ZIP_MAGIC:
        if ext != ".docx":
            raise ValidationError(f"Extension mismatch: File contains Zip/DOCX binary header but was uploaded as '{ext}'.")
        snippet = data[:4096].decode("latin-1")
        if not ("word/" in snippet or "[Content_Types].xml" in snippet or "docProps/" in snippet):
            raise ValidationError("Corrupted or invalid DOCX: File is a ZIP archive but does not contain valid Word document structures.")
        return "docx"
    if ext == ".txt":
        if b"\x00" in data[:2048]:
            raise ValidationError("Corrupted or binary file: Plaintext document contains binary null bytes.")
        return "txt"
    raise ValidationError(f"File signature check failed: Declared '{ext}' but file does not contain valid {ext.upper().replace('.', '')} headers.")
