"""
Ingest: take the user's inputs (BRD or user manual, optional DB schema, screenshots, notes), extract the text, store the
original file and save a new BRD version under its feature. HTTP-free: the view hands over plain file objects and fields.
"""
from __future__ import annotations

import base64
import dataclasses
import hashlib
from dataclasses import dataclass
from typing import Any, Optional

from django.db.models import Max

from shared.config import env
from shared.db.models import Feature, Project, UploadedDocument
from shared.storage.local_storage import LocalStorageService
from shared.utils.errors import NotFoundError
from shared.utils.logger import logger

from .extraction.document_extractor import extract_document
from .extraction.manual_cleaner import clean_user_manual
from .generation.prompts.source_guidance import normalize_source_type

DEFAULT_FEATURE_NAME = "General"
_storage = LocalStorageService(env.uploads_dir)


@dataclass
class UploadedFile:
    data: bytes
    name: str
    content_type: str
    size: int


def _s(v: Any) -> str:
    return v if isinstance(v, str) else ("" if v is None else str(v))


def _screens(files: Optional[list[UploadedFile]], notes: str, label: str) -> list[dict[str, Any]]:
    return [{"filename": f.name, "mimeType": f.content_type, "fileSizeBytes": f.size, "description": notes or f"{label} {i + 1}",
             "dataUrl": f"data:{f.content_type};base64,{base64.b64encode(f.data).decode('ascii')}"} for i, f in enumerate(files or [])]


def ingest_document(*, file: UploadedFile, fields: dict[str, Any], db_schema_file: Optional[UploadedFile] = None,
                    screen_files: Optional[list[UploadedFile]] = None, manual_file: Optional[UploadedFile] = None) -> tuple[UploadedDocument, Any, Optional[int]]:
    project_id, feature_id = _s(fields.get("projectId")).strip(), _s(fields.get("featureId")).strip()
    db_text = _s(fields.get("dbSchemaText")).strip()
    db_schema: Optional[str] = db_text or None
    db_schema_filename: Optional[str] = "pasted_schema.sql" if db_schema else None
    if db_schema_file:
        db_schema = db_schema_file.data.decode("utf-8", errors="replace")
        db_schema_filename = db_schema_file.name
    screen_designs = _screens(screen_files, _s(fields.get("screenNotes")), "UI Screen Design")

    # Project > Feature > BRD versions
    feature = None
    if feature_id:
        feature = Feature.objects.filter(id=feature_id).first()
        if not feature:
            raise NotFoundError(f"Feature '{feature_id}'")
        project = Project.objects.filter(id=feature.project_id).first()
        if not project:
            raise NotFoundError(f"Project '{feature.project_id}'")
    elif project_id:
        project = Project.objects.filter(id=project_id).first()
        if not project:
            raise NotFoundError(f"Project '{project_id}'")
    else:
        project = Project.objects.filter(name="Default QA Project").first() or Project.objects.create(
            name="Default QA Project", description="Default workspace container for uploaded business requirements")
    if not feature:
        # no feature id: the typed feature name (created on first use), else the project's "General" feature
        name = _s(fields.get("featureName")).strip()[:120] or DEFAULT_FEATURE_NAME
        feature = Feature.objects.filter(project=project, name=name).first() or Feature.objects.create(project=project, name=name)

    extraction = extract_document(file.data, file.name or "document.txt")
    source_type = "BRD_AND_MANUAL" if manual_file else normalize_source_type(fields.get("sourceType"))
    sources: list[dict[str, Any]] = []
    if manual_file:
        # BRD (the main file) + user manual: ONE combined document, so the AI sees both and writes one set of test cases
        manual_extraction = extract_document(manual_file.data, manual_file.name or "manual.txt")
        cleaned = clean_user_manual(manual_extraction.text)
        stored = _storage.save_file(file.data, file.name or "document.txt", file.content_type or "application/octet-stream")
        stored_manual = _storage.save_file(manual_file.data, manual_file.name or "manual.txt", manual_file.content_type or "application/octet-stream")
        brd_pages = extraction.page_count
        sources = [
            {"role": "BRD", "filename": stored.originalFilename, "storageKey": stored.storageKey, "fileSizeBytes": stored.fileSizeBytes, "pageCount": brd_pages},
            {"role": "USER_MANUAL", "filename": stored_manual.originalFilename, "storageKey": stored_manual.storageKey, "fileSizeBytes": stored_manual.fileSizeBytes,
             "pageCount": manual_extraction.page_count, "manualCleaning": {"originalChars": cleaned.originalChars, "keptChars": cleaned.keptChars, "removedLines": cleaned.removedLines, "skipped": cleaned.skipped}},
        ]
        combined_text = (f"=== DOCUMENT 1 OF 2: BUSINESS REQUIREMENTS DOCUMENT (BRD) - {stored.originalFilename} ===\n{extraction.text}\n\n"
                         f"=== DOCUMENT 2 OF 2: USER MANUAL - {stored_manual.originalFilename} ===\n{cleaned.text}")
        extraction = dataclasses.replace(
            extraction, text=combined_text, page_count=brd_pages + manual_extraction.page_count,
            pages=[*extraction.pages, *[{**p, "pageNumber": p["pageNumber"] + brd_pages} for p in manual_extraction.pages]],
            sections=[*extraction.sections, *manual_extraction.sections], word_count=extraction.word_count + manual_extraction.word_count,
            character_count=len(combined_text), format=f"{extraction.format}+{manual_extraction.format}")
        stored = dataclasses.replace(stored, originalFilename=f"{stored.originalFilename} + {stored_manual.originalFilename}",
                                     fileSizeBytes=stored.fileSizeBytes + stored_manual.fileSizeBytes,
                                     checksum=hashlib.sha256(f"{stored.checksum}:{stored_manual.checksum}".encode()).hexdigest())
        manual = None
    else:
        manual = clean_user_manual(extraction.text) if source_type == "USER_MANUAL" else None
        stored = _storage.save_file(file.data, file.name or "document.txt", file.content_type or "application/octet-stream")
    title = _s(fields.get("title")).strip() or stored.originalFilename

    latest = UploadedDocument.objects.filter(feature=feature).aggregate(m=Max("version_number"))["m"] or 0
    identical = UploadedDocument.objects.filter(feature=feature, checksum=stored.checksum).order_by("-version_number").first()
    version_number = latest + 1

    use_cases, data_reqs = fields.get("useCasesText"), fields.get("testDataRequirementsText")
    metadata: dict[str, Any] = {**extraction.metadata, "sourceType": source_type}
    if sources:
        metadata["sources"] = sources
    if manual:
        metadata["manualCleaning"] = {"originalChars": manual.originalChars, "keptChars": manual.keptChars, "removedLines": manual.removedLines, "skipped": manual.skipped}
    if isinstance(use_cases, str) and use_cases.strip():
        metadata["useCases"] = use_cases.strip()
    if isinstance(data_reqs, str) and data_reqs.strip():
        metadata["testDataRequirements"] = data_reqs.strip()
    metadata.update({
        "storageKey": stored.storageKey, "storagePath": stored.storagePath, "pageCount": extraction.page_count,
        "wordCount": extraction.word_count, "characterCount": extraction.character_count, "sectionsCount": len(extraction.sections),
        "extractedPages": [{"pageNumber": p["pageNumber"], "characterCount": len(p["text"])} for p in extraction.pages],
        "screenDesigns": screen_designs,
    })
    if db_schema is not None:
        metadata["dbSchema"] = db_schema
    if db_schema_filename is not None:
        metadata["dbSchemaFilename"] = db_schema_filename

    change_note = _s(fields.get("changeNote")).strip() or None
    document = UploadedDocument.objects.create(
        project=project, feature=feature, version_number=version_number, change_note=change_note, title=title, filename=stored.originalFilename,
        mime_type=file.content_type, file_size_bytes=stored.fileSizeBytes, checksum=stored.checksum,
        raw_content=manual.text if manual else extraction.text, version=f"{version_number}.0", processing_status="COMPLETED", metadata=metadata,
    )
    logger.info("Document uploaded and extracted successfully", {"documentId": document.id, "projectId": project.id, "filename": stored.originalFilename,
                                                                  "wordCount": extraction.word_count, "pageCount": extraction.page_count})
    return document, extraction, identical.version_number if identical else None


def attach_artifacts(document_id: str, *, fields: dict[str, Any], db_schema_file: Optional[UploadedFile] = None,
                     screen_files: Optional[list[UploadedFile]] = None) -> UploadedDocument:
    """Attach or update the DB schema, screen designs and optional inputs of an existing BRD version."""
    import json

    document = UploadedDocument.objects.filter(id=document_id).first()
    if not document:
        raise NotFoundError(f"Document '{document_id}'")
    meta = dict(document.metadata) if isinstance(document.metadata, dict) else {}
    db_schema = fields.get("dbSchemaText") or fields.get("dbSchema") or meta.get("dbSchema")
    db_schema_filename = meta.get("dbSchemaFilename")
    if db_schema_file:
        db_schema = db_schema_file.data.decode("utf-8", errors="replace")
        db_schema_filename = db_schema_file.name
    screens = meta.get("screenDesigns") or []
    if screen_files:
        screens = [*screens, *_screens(screen_files, _s(fields.get("screenNotes")), "Screen Design")]
    elif fields.get("screenDesigns"):
        try:
            screens = json.loads(fields["screenDesigns"]) if isinstance(fields["screenDesigns"], str) else fields["screenDesigns"]
        except ValueError:
            pass  # ignore unreadable screen design lists
    meta.update({
        "dbSchema": db_schema, "dbSchemaFilename": db_schema_filename, "screenDesigns": screens,
        # optional inputs; an empty string clears them
        "useCases": fields["useCasesText"] if isinstance(fields.get("useCasesText"), str) else meta.get("useCases"),
        "testDataRequirements": fields["testDataRequirementsText"] if isinstance(fields.get("testDataRequirementsText"), str) else meta.get("testDataRequirements"),
    })
    document.metadata = meta
    document.save()
    return document
