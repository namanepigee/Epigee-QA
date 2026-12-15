"""
Where each test case comes from.

Inputs a person can upload, in priority order (the first two share the top rank):
  1. BRD and User manual   rules, expected behaviour, scope
  2. Screenshot            labels, fields, buttons, layout
  3. DB schema             types, lengths, mandatory fields, constraints
  4. Use case              flows, actors, alternate paths

Every test case carries a "Source" (one or more of these), stored as tags `source:<name>`; no database change is needed.
When two inputs disagree about the same item, the AI writes one case per version and links them with a conflict
(`conflict:<id>` tag + a record in the contract's `conflicts` list); a person decides which one to keep.
"""
from __future__ import annotations

import re
from typing import Any, Iterable, Optional

BRD = "BRD"
MANUAL = "User manual"
SCREENSHOT = "Screenshot"
DB_SCHEMA = "DB schema"
USE_CASE = "Use case"

SOURCES = [BRD, MANUAL, SCREENSHOT, DB_SCHEMA, USE_CASE]  # priority order
DOCUMENT_SOURCES = (BRD, MANUAL)
SOURCE_RANK = {BRD: 1, MANUAL: 1, SCREENSHOT: 2, DB_SCHEMA: 3, USE_CASE: 4}

SOURCE_TAG = "source:"
CONFLICT_TAG = "conflict:"

_ALIASES = {
    "brd": BRD, "business requirements": BRD, "business requirement document": BRD, "requirements": BRD,
    "user manual": MANUAL, "manual": MANUAL, "usermanual": MANUAL, "user guide": MANUAL,
    "screenshot": SCREENSHOT, "screenshots": SCREENSHOT, "screen": SCREENSHOT, "screens": SCREENSHOT, "ui": SCREENSHOT,
    "ui screen": SCREENSHOT, "screen design": SCREENSHOT, "screen designs": SCREENSHOT, "mockup": SCREENSHOT,
    "db schema": DB_SCHEMA, "database": DB_SCHEMA, "database schema": DB_SCHEMA, "schema": DB_SCHEMA, "db": DB_SCHEMA, "dbschema": DB_SCHEMA,
    "use case": USE_CASE, "use cases": USE_CASE, "usecase": USE_CASE, "usecases": USE_CASE,
}

CONFLICT_ID = re.compile(r"^C-\d+$", re.I)


def canonical_source(value: Any) -> Optional[str]:
    """'screenshots' -> 'Screenshot'; None when the name is not one of the five inputs."""
    key = re.sub(r"\s+", " ", str(value if value is not None else "").strip().lower().replace("_", " ").replace("-", " "))
    return _ALIASES.get(key) or _ALIASES.get(key.replace(" ", ""))


def provided_sources(source_type: Optional[str], *, has_screens: bool = False, has_db: bool = False, has_use_cases: bool = False) -> list[str]:
    """The inputs this generation actually has, in priority order. A document is always present."""
    t = str(source_type or "").upper()
    out = [MANUAL] if t == "USER_MANUAL" else [BRD, MANUAL] if t == "BRD_AND_MANUAL" else [BRD]
    if has_screens:
        out.append(SCREENSHOT)
    if has_db:
        out.append(DB_SCHEMA)
    if has_use_cases:
        out.append(USE_CASE)
    return out


def provided_from_metadata(meta: Optional[dict[str, Any]]) -> list[str]:
    """The same list, read back from a saved document's metadata."""
    m = meta if isinstance(meta, dict) else {}
    screens = m.get("screenDesigns")
    return provided_sources(
        m.get("sourceType"),
        has_screens=isinstance(screens, list) and len(screens) > 0,
        has_db=isinstance(m.get("dbSchema"), str) and bool(m["dbSchema"].strip()),
        has_use_cases=isinstance(m.get("useCases"), str) and bool(m["useCases"].strip()),
    )


def order_sources(names: Iterable[str]) -> list[str]:
    seen = {n for n in names if n in SOURCE_RANK}
    return [s for s in SOURCES if s in seen]


def sources_from_tags(tags: Optional[Iterable[str]]) -> list[str]:
    return order_sources(t[len(SOURCE_TAG):] for t in (tags or []) if isinstance(t, str) and t.startswith(SOURCE_TAG))


def conflict_ids_from_tags(tags: Optional[Iterable[str]]) -> list[str]:
    return [t[len(CONFLICT_TAG):] for t in (tags or []) if isinstance(t, str) and t.startswith(CONFLICT_TAG)]


def is_document_side(sources: Iterable[str], other_source: str) -> bool:
    """A conflict case belongs to the 'other' side (e.g. the screenshot) only when it is backed by that input and by no document."""
    s = set(sources)
    return not (other_source in s and not (s & set(DOCUMENT_SOURCES)))


# --------------------------------------------------------------------------------------------- evidence check
_STOP = set("the a an and or of to in on for with is are be by as at it this that from if then when user should must can will not no yes "
            "screen page click button field verify check ensure displayed display shown shows show able system application test case "
            "after before into within valid invalid given upon all any each per via has have been being was were may".split())
_MARKER = re.compile(r"=== DOCUMENT 2 OF 2: USER MANUAL[^\n]*===")


def _tokens(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", str(text).lower()) if len(w) > 2 and w not in _STOP]


def _bigrams(text: str) -> set[tuple[str, str]]:
    t = _tokens(text)
    return set(zip(t, t[1:]))


def build_evidence(doc_text: Optional[str], provided: list[str]) -> dict[str, set]:
    """Word-pair index of each uploaded document, so a case can be checked against the text itself and not only against
    what the model says. With a BRD and a manual in one combined text the two are split at the manual's marker."""
    if not doc_text:
        return {}
    docs = [s for s in DOCUMENT_SOURCES if s in provided]
    if not docs:
        return {}
    if len(docs) == 2:
        m = _MARKER.search(doc_text)
        parts = {BRD: doc_text[:m.start()], MANUAL: doc_text[m.start():]} if m else {BRD: doc_text, MANUAL: doc_text}
    else:
        parts = {docs[0]: doc_text}
    return {name: _bigrams(text) for name, text in parts.items()}


def _case_text(tc: dict[str, Any]) -> str:
    bits = [tc.get("title"), tc.get("description"), tc.get("expectedResult")]
    for st in tc.get("steps") or []:
        if isinstance(st, dict):
            bits += [st.get("action"), st.get("expectedResult"), st.get("description")]
        else:
            bits.append(st)
    return " ".join(str(b) for b in bits if b)


def supported_by(tc: dict[str, Any], index: set) -> bool:
    """True when enough of the case's own wording is found in the document: at least 3 word pairs and a quarter of all."""
    pairs = _bigrams(_case_text(tc))
    if not pairs or not index:
        return False
    hit = len(pairs & index)
    return hit >= 3 and hit / len(pairs) >= 0.25


# --------------------------------------------------------------------------------------------- prompt
def inputs_line(provided: list[str]) -> str:
    """One line for the user prompt: which inputs this call really has, so the model never claims another one."""
    has_doc = any(d in provided for d in DOCUMENT_SOURCES)
    missing = [s for s in SOURCES if s not in provided and not (s in DOCUMENT_SOURCES and has_doc)]
    line = f"INPUTS PROVIDED: {', '.join(provided)}."
    if missing:
        line += f" NOT provided (never cite them as a source): {', '.join(missing)}."
    return line + "\n\n"


SOURCE_AND_CONFLICT_MODULE = """
8. SOURCES, PRIORITY AND CONFLICTS (applies to every test case):
   The inputs a person can give are, in this PRIORITY ORDER: (1) BRD and User manual (same level), (2) Screenshots (<ui_screen_designs>), (3) DB schema, (4) Use cases.
   The line "INPUTS PROVIDED" in the user message says which of them exist in this call. Use only those; never cite one that is not provided.
   (Not to be confused with <application_screens>: those are the live application and keep the rule in 5A. The uploaded screenshots are inputs to compare with the document.)
   A. SOURCE FIELD. Every test case has "sources": an array with ONE OR MORE of exactly these names: "BRD", "User manual", "Screenshot", "DB schema", "Use case".
      - List EVERY input that supports the case. A case about a button that the BRD requires and a screenshot shows has "sources":["BRD","Screenshot"].
      - A case backed by one input has one name. Never leave it empty and never invent a source.
      - Take the expected result from the highest-priority input that covers the behaviour.
   B. CONFLICTS. When two inputs DISAGREE about the SAME item (for example the BRD names a "Close" button and the screenshot shows an "X" icon; a field is mandatory in one and optional in the other; different labels, options, limits or flow), do NOT pick one silently:
      - Write TWO test cases for that item: one that follows the document (its "sources" has the BRD / User manual) and one that follows the other input (its "sources" has only that input, for example ["Screenshot"]).
      - Give both the same "conflict" id, for example "C-01", and add one entry to the top-level "conflicts" array.
      - The BRD / User manual is SUPERIOR to screenshots: it is the authority on what the product must do, and a screenshot never overrides it. The document version is the recommended one; the screenshot version is written only so a person can see the difference and decide.
      - A difference is only a conflict when both inputs speak about the item. If an item appears in only one input, it is NOT a conflict: write the normal case with that single source.
   C. SCHEMA ADDITIONS. In every test case add "sources" (always) and "conflict" (only for the two cases of a conflict). Add a top-level "conflicts" array BETWEEN "requirements" and "testCases"; use [] when nothing disagrees:
      {"conflicts":[{"id":"C-01","item":"Close control on the Add dialog","requirementCode":"REQ-001","documentSource":"BRD","documentSays":"A button labelled Close","otherSource":"Screenshot","otherSays":"An X icon, no label"}]}
      Each text field is one short sentence. "documentSource" is "BRD" or "User manual"; "otherSource" is "Screenshot", "DB schema" or "Use case".
"""


# --------------------------------------------------------------------------------------------- normalising the model's reply
def normalize_conflicts(raw: Any, provided: list[str]) -> list[dict[str, str]]:
    """The model's `conflicts` list, cleaned. A conflict that names an input that was not provided is dropped."""
    if not isinstance(raw, list):
        return []
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for c in raw:
        if not isinstance(c, dict):
            continue
        item = str(c.get("item") or "").strip()
        doc_says = str(c.get("documentSays") or "").strip()
        other_says = str(c.get("otherSays") or "").strip()
        if not item or not (doc_says or other_says):
            continue
        doc_source = canonical_source(c.get("documentSource")) or BRD
        if doc_source not in DOCUMENT_SOURCES or doc_source not in provided:
            doc_source = next((d for d in DOCUMENT_SOURCES if d in provided), BRD)
        other = canonical_source(c.get("otherSource")) or SCREENSHOT
        if other in DOCUMENT_SOURCES or other not in provided:
            continue
        cid = str(c.get("id") or "").strip().upper()
        if not CONFLICT_ID.match(cid) or cid in seen:
            n = len(out) + 1
            while f"C-{n:02d}" in seen:
                n += 1
            cid = f"C-{n:02d}"
        seen.add(cid)
        rec = {"id": cid, "item": item[:200], "documentSource": doc_source, "documentSays": doc_says[:300], "otherSource": other, "otherSays": other_says[:300]}
        code = str(c.get("requirementCode") or "").strip()
        if code:
            rec["requirementCode"] = code
        out.append(rec)
    return out


def apply_sources(root: dict[str, Any], provided: list[str], doc_text: Optional[str] = None) -> None:
    """In place: each case's `sources` becomes `source:<name>` tags (only inputs that exist; a document is the fallback),
    its `conflict` id becomes a `conflict:<id>` tag, and the top-level `conflicts` list is cleaned."""
    conflicts = normalize_conflicts(root.get("conflicts"), provided)
    if conflicts:
        root["conflicts"] = conflicts
    else:
        root.pop("conflicts", None)
    valid_ids = {c["id"] for c in conflicts}
    fallback = [s for s in DOCUMENT_SOURCES if s in provided] or provided[:1]
    evidence = build_evidence(doc_text, provided)
    for tc in root.get("testCases") or []:
        if not isinstance(tc, dict):
            continue
        raw = tc.pop("sources", None)
        names = raw if isinstance(raw, list) else [raw] if isinstance(raw, str) else []
        chosen = order_sources(s for s in (canonical_source(n) for n in names) if s and s in provided)
        tags = [t for t in (tc.get("tags") if isinstance(tc.get("tags"), list) else []) if isinstance(t, str)]
        have = sources_from_tags(tags)  # a reply that already carried source tags (e.g. a repaired one)
        chosen = chosen or [s for s in have if s in provided] or list(fallback)
        # the text decides, not only the model: a case whose wording is found in an uploaded document also carries that document
        for name, index in evidence.items():
            if name not in chosen and supported_by(tc, index):
                chosen = order_sources([*chosen, name])
        cid = str(tc.pop("conflict", None) or "").strip().upper()
        tags = [t for t in tags if not t.startswith(SOURCE_TAG) and not t.startswith(CONFLICT_TAG)]
        tags += [f"{SOURCE_TAG}{s}" for s in chosen]
        if cid in valid_ids:
            tags.append(f"{CONFLICT_TAG}{cid}")
        tc["tags"] = tags


def renumber_conflicts(parts: list[tuple[list[dict[str, Any]], list[dict[str, Any]]]]) -> tuple[list[dict[str, Any]], list[list[dict[str, Any]]]]:
    """Joins the conflicts of several calls (each part: conflicts, case dicts) into one list with unique ids.
    The same item reported twice is one conflict. Case tags are rewritten to the new ids. Returns (conflicts, cases per part)."""
    merged: list[dict[str, Any]] = []
    by_key: dict[tuple[str, str], str] = {}
    cases_out: list[list[dict[str, Any]]] = []
    for conflicts, cases in parts:
        remap: dict[str, str] = {}
        for c in conflicts:
            key = (c["item"].strip().lower(), c["otherSource"])
            if key in by_key:
                remap[c["id"]] = by_key[key]
                continue
            new_id = f"C-{len(merged) + 1:02d}"
            by_key[key] = new_id
            remap[c["id"]] = new_id
            merged.append({**c, "id": new_id})
        fixed = []
        for tc in cases:
            tags = [f"{CONFLICT_TAG}{remap[t[len(CONFLICT_TAG):]]}" if t.startswith(CONFLICT_TAG) and t[len(CONFLICT_TAG):] in remap else t
                    for t in tc.get("tags") or []]
            tags = [t for t in tags if not t.startswith(CONFLICT_TAG) or t[len(CONFLICT_TAG):] in {m["id"] for m in merged}]
            fixed.append({**tc, "tags": list(dict.fromkeys(tags))})
        cases_out.append(fixed)
    return merged, cases_out
