"""
The coverage matrix: what the person uploaded (BRD / user manual, screenshots, DB schema, use cases) against the test cases written
from it. One row per test scenario (or per requirement when the AI listed no scenarios); one column per uploaded input.

A row's status:
  CONFLICT                     two inputs disagree about it and nobody has decided yet
  NOT_COVERED                  no test case
  NOT_IN_DOCUMENT              cases exist, but only from screenshots / DB schema / use cases: the BRD or manual does not mention it
  NOT_VISIBLE_IN_SCREENSHOTS   screenshots were uploaded and the document describes it, but no screenshot backs it up
  COVERED                      everything else
`compute_matrix` is pure (no database) so it can be tested alone; `build_coverage_matrix` reads the saved data.
"""
from __future__ import annotations

from typing import Any, Optional

from shared.db.models import TestCase, UploadedDocument

from ..generation.sources import (
    DOCUMENT_SOURCES,
    SCREENSHOT,
    SOURCES,
    conflict_ids_from_tags,
    order_sources,
    provided_from_metadata,
    sources_from_tags,
)

STATUS_ORDER = ["COVERED", "CONFLICT", "NOT_IN_DOCUMENT", "NOT_VISIBLE_IN_SCREENSHOTS", "NOT_COVERED"]
NOTES = {
    "CONFLICT": "Two inputs disagree about this and no one has decided yet.",
    "NOT_COVERED": "No test case covers this.",
    "NOT_IN_DOCUMENT": "Found only in the other inputs. The BRD / user manual does not mention it.",
    "NOT_VISIBLE_IN_SCREENSHOTS": "The BRD / user manual describes it, but none of the provided screenshots shows it.",
    "COVERED": "",
}


def case_view(tc: TestCase) -> dict[str, Any]:
    return {"stableCode": tc.stable_code, "title": tc.title, "priority": tc.priority, "status": tc.status, "tags": list(tc.tags), "sources": sources_from_tags(tc.tags),
            "conflictIds": conflict_ids_from_tags(tc.tags),
            "requirementCodes": [m.requirement.requirement_code for m in tc.requirement_mappings.all()]}


def row_status(provided: list[str], case_sources: set[str], n_cases: int, open_conflict: bool) -> str:
    if open_conflict:
        return "CONFLICT"
    if n_cases == 0:
        return "NOT_COVERED"
    has_doc = bool(case_sources & set(DOCUMENT_SOURCES))
    if not has_doc and any(d in provided for d in DOCUMENT_SOURCES):
        return "NOT_IN_DOCUMENT"
    if SCREENSHOT in provided and has_doc and SCREENSHOT not in case_sources:
        return "NOT_VISIBLE_IN_SCREENSHOTS"
    return "COVERED"


def compute_matrix(*, provided: list[str], rows: list[dict[str, Any]], cases: list[dict[str, Any]], conflicts: list[dict[str, Any]],
                   granularity: str) -> dict[str, Any]:
    """rows: [{id, label, kind, requirementCode, itemTag?}]; cases: case_view dicts (live cases of one BRD version)."""
    status_of = {c["id"]: c.get("status", "OPEN") for c in conflicts}
    assigned: set[str] = set()
    out_rows = []
    for r in rows:
        if granularity == "scenario":
            mine = [c for c in cases if r["itemTag"] in {t.strip().lower() for t in c["tags"]}]
        else:
            mine = [c for c in cases if r["requirementCode"] in c["requirementCodes"]]
        assigned.update(c["stableCode"] for c in mine)
        union = {s for c in mine for s in c["sources"]}
        cids = list(dict.fromkeys(i for c in mine for i in c["conflictIds"] if i in status_of))
        status = row_status(provided, union, len(mine), any(status_of.get(i) != "RESOLVED" for i in cids))
        out_rows.append({
            "id": r["id"], "label": r["label"], "kind": r.get("kind", ""), "requirementCode": r.get("requirementCode", ""),
            "counts": {s: sum(1 for c in mine if s in c["sources"]) for s in provided},
            "caseCodes": [c["stableCode"] for c in mine], "conflictIds": cids, "status": status, "note": NOTES[status],
        })

    combos: dict[tuple[str, ...], int] = {}
    for c in cases:
        key = tuple(order_sources(c["sources"]))
        combos[key] = combos.get(key, 0) + 1
    by_source = [{"sources": list(k), "count": n} for k, n in sorted(combos.items(), key=lambda kv: (-kv[1], kv[0]))]
    counts = {s: sum(1 for r in out_rows if r["status"] == s) for s in STATUS_ORDER}
    # the simple view: one row per test case, one Yes/No per uploaded input (is the case written from it?)
    case_rows = [{
        "stableCode": c["stableCode"], "title": c["title"], "priority": c.get("priority", ""), "status": c.get("status", ""),
        "requirementCodes": c["requirementCodes"], "sources": order_sources(c["sources"]),
        "from": {s: s in c["sources"] for s in provided},
        "conflictIds": [i for i in c["conflictIds"] if i in status_of],
        "openConflict": any(status_of.get(i) != "RESOLVED" for i in c["conflictIds"] if i in status_of),
    } for c in cases]
    return {
        "granularity": granularity,
        "cases": case_rows,
        "inputs": [{"key": s, "provided": s in provided} for s in SOURCES],
        "rows": out_rows,
        "summary": {
            "rows": len(out_rows), "cases": len(cases), "unassignedCases": [c["stableCode"] for c in cases if c["stableCode"] not in assigned],
            "byStatus": counts, "bySource": by_source,
            "conflicts": {"open": sum(1 for c in conflicts if c.get("status") != "RESOLVED"), "resolved": sum(1 for c in conflicts if c.get("status") == "RESOLVED")},
        },
    }


def build_coverage_matrix(project_id: str, feature_id: Optional[str] = None, document_id: Optional[str] = None) -> dict[str, Any]:
    """The matrix for one BRD version: the one asked for, else the newest of the feature that has requirements."""
    q = UploadedDocument.objects.filter(project_id=project_id, requirements__isnull=False).distinct().order_by("-version_number")
    if document_id:
        q = q.filter(id=document_id)
    elif feature_id:
        q = q.filter(feature_id=feature_id)
    doc = q.prefetch_related("requirements").first()
    if not doc:
        return {"documentId": None, "versionNumber": None, **compute_matrix(provided=[], rows=[], cases=[], conflicts=[], granularity="requirement")}
    meta = doc.metadata if isinstance(doc.metadata, dict) else {}
    provided = provided_from_metadata(meta)
    live = (TestCase.objects.filter(project_id=project_id, requirement_mappings__requirement__document_id=doc.id)
            .exclude(status__in=["DEPRECATED", "ARCHIVED"]).distinct().order_by("stable_code").prefetch_related("requirement_mappings__requirement"))
    cases = [case_view(tc) for tc in live]
    scenarios = [s for s in (meta.get("scenarios") or []) if isinstance(s, dict) and s.get("id")]
    tagged = {t.strip().lower() for c in cases for t in c["tags"]}
    if scenarios and any(f"item:{str(s['id']).lower()}" in tagged for s in scenarios):
        rows = [{"id": s["id"], "label": s.get("statement", ""), "kind": s.get("kind", ""), "requirementCode": s.get("requirementCode", ""),
                 "itemTag": f"item:{str(s['id']).lower()}"} for s in scenarios]
        granularity = "scenario"
    else:
        rows = [{"id": r.requirement_code, "label": r.summary, "kind": r.category, "requirementCode": r.requirement_code}
                for r in sorted(doc.requirements.all(), key=lambda r: r.requirement_code)]
        granularity = "requirement"
    conflicts = [c for c in (meta.get("conflicts") or []) if isinstance(c, dict)]
    return {"documentId": doc.id, "versionNumber": doc.version_number,
            **compute_matrix(provided=provided, rows=rows, cases=cases, conflicts=conflicts, granularity=granularity)}
