"""
Conflicts: two inputs (BRD / user manual vs a screenshot, DB schema or use case) disagree about the same item.
The AI writes one test case per version and links them with the tag `conflict:<id>`; the record (what each input says) is kept in the
BRD version's metadata. A person decides which version to keep: the other cases are marked DEPRECATED ("dropped"), and the decision
can be undone. Nothing is decided automatically.
"""
from __future__ import annotations

import re
from typing import Any, Optional

from django.utils import timezone as djtz

from shared.db.models import TestCase, UploadedDocument
from shared.utils.errors import NotFoundError, ValidationError

from .generation.sources import CONFLICT_TAG, DOCUMENT_SOURCES, is_document_side, sources_from_tags

DECISIONS = ("DOCUMENT", "OTHER", "REOPEN")
_DROPPED = "Dropped: conflict "
_WAS = re.compile(r"\[was (\w+)\]")


def _cases(document_id: str, conflict_id: str) -> list[TestCase]:
    return list(TestCase.objects.filter(requirement_mappings__requirement__document_id=document_id, tags__contains=[f"{CONFLICT_TAG}{conflict_id}"])
                .distinct().order_by("stable_code").prefetch_related("steps"))


def _case_json(tc: TestCase, other_source: str) -> dict[str, Any]:
    sources = sources_from_tags(tc.tags)
    return {"id": tc.id, "stableCode": tc.stable_code, "title": tc.title, "description": tc.description or "", "priority": tc.priority, "status": tc.status,
            "sources": sources, "side": "document" if is_document_side(sources, other_source) else "other", "expectedResult": tc.expected_result or "",
            "steps": [{"stepNumber": s.step_number, "action": s.action, "description": s.description or s.expected_result} for s in tc.steps.all()],
            "dropped": (tc.status_reasoning or "").startswith(_DROPPED)}


def _conflict_json(doc: UploadedDocument, rec: dict[str, Any]) -> dict[str, Any]:
    return {**rec, "status": rec.get("status") or "OPEN", "documentId": doc.id, "versionNumber": doc.version_number,
            "cases": [_case_json(tc, rec.get("otherSource", "Screenshot")) for tc in _cases(doc.id, rec["id"])]}


def list_conflicts(project_id: str, feature_id: Optional[str] = None, document_id: Optional[str] = None) -> dict[str, Any]:
    q = UploadedDocument.objects.filter(project_id=project_id).order_by("-version_number")
    if document_id:
        q = q.filter(id=document_id)
    elif feature_id:
        q = q.filter(feature_id=feature_id)
    out = []
    for doc in q:
        recs = (doc.metadata or {}).get("conflicts") if isinstance(doc.metadata, dict) else None
        for rec in recs if isinstance(recs, list) else []:
            if isinstance(rec, dict) and rec.get("id"):
                item = _conflict_json(doc, rec)
                # a conflict none of whose cases is left (replaced by a later generation) is history
                if item["cases"]:
                    out.append(item)
    return {"conflicts": out, "open": sum(1 for c in out if c["status"] != "RESOLVED"), "resolved": sum(1 for c in out if c["status"] == "RESOLVED")}


def _restore(cases: list[TestCase], conflict_id: str) -> None:
    for tc in cases:
        if (tc.status_reasoning or "").startswith(f"{_DROPPED}{conflict_id} "):
            was = _WAS.search(tc.status_reasoning or "")
            TestCase.objects.filter(id=tc.id).update(status=was.group(1) if was else "DRAFT", status_reasoning="N/A - Ready for Baseline", updated_at=djtz.now())


def resolve_conflict(document_id: str, conflict_id: str, decision: str) -> dict[str, Any]:
    """DOCUMENT: keep the BRD / manual version. OTHER: keep the screenshot (or DB schema / use case) version. REOPEN: undo."""
    decision = str(decision or "").upper()
    if decision not in DECISIONS:
        raise ValidationError(f"decision must be one of {', '.join(DECISIONS)}")
    doc = UploadedDocument.objects.filter(id=document_id).first()
    if not doc:
        raise NotFoundError(f"Document '{document_id}'")
    meta = dict(doc.metadata) if isinstance(doc.metadata, dict) else {}
    records = [dict(r) for r in meta.get("conflicts") or [] if isinstance(r, dict)]
    rec = next((r for r in records if r.get("id") == conflict_id), None)
    if not rec:
        raise NotFoundError(f"Conflict '{conflict_id}'")
    other = rec.get("otherSource", "Screenshot")
    doc_name = rec.get("documentSource") or DOCUMENT_SOURCES[0]

    cases = _cases(doc.id, conflict_id)
    _restore(cases, conflict_id)  # a changed decision starts from both versions
    if decision == "REOPEN":
        rec.update(status="OPEN", decision=None, decidedAt=None)
    else:
        keep_document = decision == "DOCUMENT"
        winner = doc_name if keep_document else other
        for tc in TestCase.objects.filter(id__in=[c.id for c in cases]):
            doc_side = is_document_side(sources_from_tags(tc.tags), other)
            if doc_side != keep_document:
                TestCase.objects.filter(id=tc.id).update(
                    status="DEPRECATED", updated_at=djtz.now(),
                    status_reasoning=f"{_DROPPED}{conflict_id} resolved in favour of {winner}. [was {tc.status}]")
        rec.update(status="RESOLVED", decision=decision, decidedAt=djtz.now().isoformat(timespec="seconds"))
    meta["conflicts"] = [rec if r.get("id") == conflict_id else r for r in records]
    UploadedDocument.objects.filter(id=doc.id).update(metadata=meta, updated_at=djtz.now())
    doc.refresh_from_db()
    return _conflict_json(doc, rec)


def backfill_sources(project_id: str, feature_id: Optional[str] = None) -> int:
    """Once per BRD version: cases written before the text check (or by a model that tagged everything 'Screenshot') get the
    document source when their wording is found in the uploaded manual / BRD. Only ever adds a tag. Returns the cases changed."""
    from .generation.sources import SOURCE_TAG, build_evidence, order_sources, provided_from_metadata, supported_by

    docs = UploadedDocument.objects.filter(project_id=project_id, requirements__isnull=False).distinct()
    if feature_id:
        docs = docs.filter(feature_id=feature_id)
    changed = 0
    for doc in docs:
        meta = dict(doc.metadata) if isinstance(doc.metadata, dict) else {}
        if meta.get("sourcesChecked") or not doc.raw_content:
            continue
        provided = provided_from_metadata(meta)
        evidence = build_evidence(doc.raw_content, provided)
        if evidence:
            qs = (TestCase.objects.filter(project_id=project_id, requirement_mappings__requirement__document_id=doc.id)
                  .exclude(status__in=["DEPRECATED", "ARCHIVED"]).distinct().prefetch_related("steps"))
            for tc in qs:
                have = sources_from_tags(tc.tags)
                add = [n for n, idx in evidence.items() if n not in have and supported_by(
                    {"title": tc.title, "description": tc.description, "expectedResult": tc.expected_result,
                     "steps": [{"action": s.action, "expectedResult": s.expected_result} for s in tc.steps.all()]}, idx)]
                if add:
                    tags = [t for t in tc.tags if not t.startswith(SOURCE_TAG)] + [f"{SOURCE_TAG}{s}" for s in order_sources([*have, *add])]
                    TestCase.objects.filter(id=tc.id).update(tags=tags)
                    changed += 1
        meta["sourcesChecked"] = True
        UploadedDocument.objects.filter(id=doc.id).update(metadata=meta)
    return changed
