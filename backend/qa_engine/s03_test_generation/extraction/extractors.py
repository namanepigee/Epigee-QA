"""Text extraction per format, keeping pages and sections for citations. Macros and scripts are never executed."""
from __future__ import annotations

import io
import math
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from shared.utils.errors import ValidationError
from shared.utils.logger import logger


@dataclass
class ExtractedDocument:
    text: str
    page_count: int
    pages: list[dict[str, Any]]  # [{pageNumber, text}]
    sections: list[dict[str, Any]]  # [{title, text}]
    word_count: int
    character_count: int
    format: str
    metadata: dict[str, Any] = field(default_factory=dict)
    extracted_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"))


def _words(text: str) -> list[str]:
    return [w for w in re.split(r"\s+", text) if w]


def _word_pages(text: str) -> tuple[int, list[dict[str, Any]]]:
    """Logical pages of 350 words, for citation references in formats without real pages."""
    words = re.split(r"\s+", text)
    count = max(1, math.ceil(len(_words(text)) / 350))
    return count, [{"pageNumber": i + 1, "text": " ".join(words[i * 350:(i + 1) * 350])} for i in range(count)]


def _sections_by(lines: list[str], heading: re.Pattern, first_title: str, joiner: str) -> list[dict[str, str]]:
    sections: list[dict[str, str]] = []
    title, buf = first_title, []
    for line in lines:
        trimmed = line.strip()
        if heading.match(trimmed):
            if buf:
                sections.append({"title": title, "text": joiner.join(buf).strip()})
                buf = []
            title = trimmed
        else:
            buf.append(line)
    if buf:
        sections.append({"title": title, "text": joiner.join(buf).strip()})
    return sections


def extract_pdf(data: bytes, filename: str) -> ExtractedDocument:
    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        pages = []
        aggregated = ""
        for idx, p in enumerate(reader.pages):
            clean = (p.extract_text() or "").strip()
            pages.append({"pageNumber": idx + 1, "text": clean})
            aggregated += f"\n--- Page {idx + 1} ---\n{clean}\n"
        text = aggregated.strip()
        if not "".join(p["text"] for p in pages).strip():
            raise ValidationError(f"PDF document '{filename}' contains no readable or extractable text (e.g., scanned image-only PDF or empty).")
        sections = _sections_by(text.split("\n"), re.compile(r"^(?:Section\s+)?(\d+(?:\.\d+)*\s+[-:]?\s*[\w\s]{3,60})$", re.I), "Introduction", "\n")
        return ExtractedDocument(text, len(reader.pages) or len(pages) or 1, pages, sections, len(_words(text)), len(text), "pdf",
                                 {"originalFilename": filename, "totalPdfPages": len(reader.pages)})
    except ValidationError:
        raise
    except Exception as e:  # noqa: BLE001
        logger.error("PDF parsing error", {"originalFilename": filename, "error": str(e)})
        raise ValidationError(f"Failed to parse PDF document '{filename}': Corrupted or encrypted document structure.") from None


def extract_docx(data: bytes, filename: str) -> ExtractedDocument:
    try:
        import mammoth

        result = mammoth.extract_raw_text(io.BytesIO(data))
        raw = (result.value or "").strip()
        if not raw:
            raise ValidationError(f"DOCX document '{filename}' contains no readable text content.")
        if result.messages:
            logger.debug("Mammoth DOCX extraction messages", {"messages": [str(m) for m in result.messages]})
        pages_count, pages = _word_pages(raw)
        # sections: short paragraphs that do not end with a period are headings
        sections: list[dict[str, str]] = []
        title, buf = "Specification Overview", []
        for para in re.split(r"\n\s*\n", raw):
            t = para.strip()
            if 0 < len(t) < 80 and not t.endswith("."):
                if buf:
                    sections.append({"title": title, "text": "\n\n".join(buf).strip()})
                    buf = []
                title = t
            elif t:
                buf.append(t)
        if buf:
            sections.append({"title": title, "text": "\n\n".join(buf).strip()})
        return ExtractedDocument(raw, pages_count, pages, sections, len(_words(raw)), len(raw), "docx",
                                 {"originalFilename": filename, "estimatedPages": pages_count,
                                  "conversionWarnings": [getattr(m, "message", str(m)) for m in result.messages]})
    except ValidationError:
        raise
    except Exception as e:  # noqa: BLE001
        logger.error("DOCX parsing error", {"originalFilename": filename, "error": str(e)})
        raise ValidationError(f"Failed to parse DOCX document '{filename}': File is corrupted or not a valid Word document.") from None


def extract_txt(data: bytes, filename: str) -> ExtractedDocument:
    raw = data.decode("utf-8", errors="replace")
    if raw.startswith("﻿"):
        raw = raw[1:]
    text = raw.strip()
    if not text:
        raise ValidationError(f"Text document '{filename}' contains no readable text content (empty).")
    pages_count, pages = _word_pages(text)
    sections = _sections_by(text.split("\n"), re.compile(r"^(?:#{1,3}\s+|SECTION\s+\d+|[\d.]+\s+[A-Z])(.+)$", re.I), "Section 1.0", "\n")
    return ExtractedDocument(text, pages_count, pages, sections, len(_words(text)), len(text), "txt",
                             {"originalFilename": filename, "estimatedPages": pages_count, "encoding": "utf-8"})
