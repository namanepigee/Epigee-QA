"""
Converts the output of the page-discovery crawler (one document per page: { schema_version, page, states[] }, the
schema 1.2 the stage-01 discovery engine produces) into the Locator Registry the script generator reads. Pure code, no AI.
"""
from __future__ import annotations

from datetime import datetime

import re
from typing import Any, Optional
from urllib.parse import unquote, urlparse

from .registry import DISABLED_NOTE, LocatorRegistry, RegistryElement, RegistryScreen, now_iso


def normalize_crawl(x: Any) -> Any:
    """Schema 1.2 lists every control once in a top-level `elements` map and lets each state point to it by
    fingerprint. Rebuild the inline shape the converter reads: each state item gets its element."""
    if not isinstance(x, dict) or not isinstance(x.get("elements"), dict) or not isinstance(x.get("states"), list):
        return x
    emap = x["elements"]
    states = []
    for st in x["states"]:
        items = []
        for it in (st or {}).get("elements") or []:
            item = it if "element" in it else {**it, "element": emap.get(str(it.get("element_fingerprint")))}
            if item.get("element"):
                items.append(item)
        states.append({**st, "elements": items})
    return {**x, "states": states}


def only_seen_since(doc: Any, since: Optional[str]) -> Any:
    """The engine's database keeps every state ever seen for a page. Keep only the states seen in the latest run
    (last_seen >= since), so renamed or removed controls do not stay in the locator list. All states when none qualify."""
    if not since or not isinstance(doc, dict) or not isinstance(doc.get("states"), list):
        return doc
    def ts(v: Any) -> Optional[datetime]:
        try:
            return datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        except ValueError:
            return None
    limit = ts(since)
    recent = [st for st in doc["states"] if isinstance(st, dict) and limit and (ts(st.get("last_seen")) or limit) >= limit]
    return {**doc, "states": recent} if recent else doc


def is_crawl_file(x: Any) -> bool:
    return (
        isinstance(x, dict) and "states" in x and "page" in x and isinstance(x.get("states"), list)
        and isinstance(x.get("page"), dict) and isinstance(x["page"].get("url"), str)
    )


def _dynamic_id(i: Optional[str]) -> bool:
    # React/MUI generated ids such as ":r0:" change on every load, so they are never usable as locators
    return not i or bool(re.match(r"^:r?[0-9a-z]+:$", i, re.I)) or bool(re.match(r"^[0-9a-f-]{20,}$", i, re.I))


def clean(s: Optional[str]) -> str:
    s = re.sub(r"[​-‍⁠﻿]", "", s or "")
    return re.sub(r"\s+", " ", s).strip()


def stable(s: str) -> str:
    # "Rows per page: 25" -> "Rows per page" (the number after ":" or "-" changes with state; keep real names like "Address 1" intact)
    return re.sub(r"\s*[:\-]\s*\d+\s*$", "", s).strip() or s


def _pretty(segment: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[-_]+", " ", unquote(segment))).strip()


def _type_of(e: dict) -> str:
    role = e.get("role") or ""
    tag = e.get("tag")
    if role == "columnheader":
        return "column"
    if role == "tab":
        return "tab"
    if role in ("combobox", "listbox") or tag == "select":
        return "select"
    if role == "checkbox" or e.get("type") in ("checkbox", "radio"):
        return "checkbox"
    if role == "option":
        return "other"
    if tag == "a" or role == "link":
        return "link"
    # <input type="submit|button|reset|image"> is a button, not a field ("Search" field and "Search" button are two elements)
    if tag == "button" or role == "button" or (tag == "input" and (e.get("type") or "").lower() in ("submit", "button", "reset", "image")):
        return "button"
    if tag in ("input", "textarea"):
        return "input"
    return "other"


SUFFIX = {"button": "button", "link": "link", "column": "column", "select": "dropdown", "input": "field", "checkbox": "checkbox", "tab": "tab"}
_ROLE_FOR_TYPE = {"button": "button", "link": "link", "checkbox": "checkbox", "tab": "tab", "column": "columnheader", "select": "combobox"}


def _role_for(e: dict, type_: str) -> Optional[str]:
    return e.get("role") or _ROLE_FOR_TYPE.get(type_)


def _to_locator(e: dict, type_: str, validated: Optional[dict]) -> Optional[dict]:
    if validated:
        return validated
    accessible = stable(clean(e.get("accessible_name")) or clean(e.get("text")) or clean(e.get("title")))
    if e.get("test_id"):
        return {"strategy": "testid", "value": e["test_id"]}
    role = _role_for(e, type_)
    if type_ in ("input", "select"):
        if clean(e.get("label")):
            return {"strategy": "label", "value": stable(clean(e.get("label")))}
        if clean(e.get("placeholder")):
            return {"strategy": "placeholder", "value": clean(e.get("placeholder"))}
    if role in ("grid", "table") and re.fullmatch(r"Table(?:\s+\d+)?", clean(e.get("accessible_name")) or "", re.I):
        return {"strategy": "role", "role": role}
    if role and accessible:
        return {"strategy": "role", "role": role, "value": accessible}
    if accessible:
        return {"strategy": "text", "value": accessible}
    if not _dynamic_id(e.get("id")):
        return {"strategy": "css", "value": f"#{e['id']}"}
    return None


_ORDER = ["testid", "role", "label", "placeholder", "text"]


def _canon(strategy: Optional[str]) -> Optional[str]:
    return "testid" if strategy == "test_id" else strategy


def _validated_locator(locators: Optional[list]) -> Optional[dict]:
    """The best locator the crawler itself proved unique and visible; ids that regenerate are rejected."""
    good = []
    for entry in locators or []:
        for c in ((entry or {}).get("validation") or {}).get("candidates") or []:
            cand = (c or {}).get("candidate") or {}
            strategy = _canon(cand.get("strategy"))
            if c.get("valid") and c.get("unique") and strategy in _ORDER:
                good.append({**cand, "strategy": strategy})
    good.sort(key=lambda c: _ORDER.index(c["strategy"]))
    if not good:
        return None
    c = good[0]
    if c["strategy"] == "role":
        return {"strategy": "role", "role": c.get("value"), "value": stable(clean(c.get("name")))}
    if c["strategy"] == "testid":
        return {"strategy": "testid", "value": c.get("value") or ""}
    return {"strategy": c["strategy"], "value": stable(clean(c.get("value")))}


def _grade_of(item: dict) -> str:
    """validated (proven), inferred (derived, e.g. row menu items), unresolved (no locator), legacy (older files)."""
    locs = item.get("locators") or []
    entry = locs[0] if locs else None
    status = None
    if entry:
        status = entry.get("validation_status") or (entry.get("validation") or {}).get("validation_status")
    if status is None:
        status = ((item.get("element") or {}).get("locator_validation") or {}).get("validation_status")
    if status in ("validated", "inferred"):
        return status
    if status is None and not entry:
        return "legacy"
    return "unresolved"


def _selected_locator(item: dict) -> Optional[dict]:
    """The locator the crawler itself selected, in the registry's strategies; None when it has none we can use."""
    locs = item.get("locators") or []
    sel = ((locs[0].get("validation") or {}).get("selected_locator") if locs else None) or \
        ((item.get("element") or {}).get("locator_validation") or {}).get("selected_locator")
    if not sel or not sel.get("strategy"):
        return None
    value = clean(sel.get("value"))
    strategy = _canon(sel["strategy"])
    if strategy == "role":
        return {"strategy": "role", "role": value, "value": stable(clean(sel.get("name")))} if sel.get("name") else None
    if strategy == "role_no_name":
        return {"strategy": "role", "role": value, "value": ""} if value else None
    if strategy == "css_text":
        return {"strategy": "text", "value": value} if value else None
    if strategy == "xpath_near_label":
        return {"strategy": "css", "value": value} if value else None
    if strategy in ("testid", "label", "placeholder", "text"):
        return {"strategy": strategy, "value": value} if value else None
    # the engine's own attribute locators, written as the CSS selector Playwright takes ("input[name=file]", "button[title=Clear]")
    if strategy in ("name", "title") and value:
        tag = re.sub(r"[^a-z0-9]", "", str((item.get("element") or {}).get("tag") or "").lower()) or ""
        return {"strategy": "css", "value": f'{tag}[{strategy}="{value}"]'}
    return None  # href links and unnamed icon buttons cannot be addressed by name


def _dialog_scope(item: dict) -> Optional[dict]:
    """A control inside a dialog is found inside that dialog ("Save" in the New beneficiary dialog, not any Save)."""
    locs = item.get("locators") or []
    sel = ((locs[0].get("validation") or {}).get("selected_locator") if locs else None) or {}
    scope = sel.get("scope") or {}
    if scope.get("type") == "dialog" and clean(scope.get("name")):
        return {"strategy": "role", "role": "dialog", "value": clean(scope["name"])}
    return None


def _reveal_notes(crawl: dict) -> dict[str, str]:
    """element fingerprint -> "Appears after clicking X." for elements that are not on the screen when it first opens
    (they are in a state the engine reached by clicking something, e.g. a dialog opened by "Add beneficiary")."""
    states = [st for st in crawl.get("states") or [] if isinstance(st, dict)]
    if len(states) < 2:
        return {}
    first = min(states, key=lambda st: str(st.get("first_seen") or ""))
    initial = {str(it.get("element_fingerprint")) for it in first.get("elements") or []}
    notes: dict[str, str] = {}
    for st in states:
        if st is first:
            continue
        trigger = next((((o or {}).get("trigger") or {}).get("element_name") for o in st.get("opened_by") or []
                        if ((o or {}).get("trigger") or {}).get("element_name")), None)
        if not trigger:
            continue
        for it in st.get("elements") or []:
            fp = str(it.get("element_fingerprint"))
            if fp not in initial and fp not in notes:
                notes[fp] = f"Appears after clicking “{clean(trigger)}”."
    return notes


def crawl_to_screen_with_stats(crawl: dict) -> tuple[RegistryScreen, dict[str, int]]:
    stats = {"validated": 0, "inferred": 0, "skippedUnresolved": 0}
    reveal = _reveal_notes(crawl)
    crawl = normalize_crawl(crawl)  # schema 1.2 page documents (idempotent for 1.1 crawl files)
    url = urlparse(crawl["page"]["url"])
    segments = [s for s in url.path.split("/") if s]
    last = re.sub(r"\.(html?|aspx?|php|jsp)$", "", segments[-1], flags=re.I) if segments else ""
    screen_name = _pretty(last) if last else (clean(crawl["page"].get("title")) or "Home")
    page_type = crawl["page"].get("page_type")
    elements: dict[str, dict] = {}
    fingerprints: dict[str, str] = {}

    for state in crawl.get("states") or []:
        for item in (state or {}).get("elements") or []:
            e = item.get("element") or {}
            # password-like fields are skipped, except on the sign-in page (only how to find the field is kept)
            # (a file input is flagged sensitive by the engine but holds no secret: it is how a file is attached)
            if e.get("sensitive") and page_type != "authentication" and (e.get("type") or "").lower() != "file":
                continue
            grade = _grade_of(item)
            if grade == "validated":
                stats["validated"] += 1
            elif grade == "inferred":
                stats["inferred"] += 1
            elif grade == "unresolved":
                stats["skippedUnresolved"] += 1
                continue
            type_ = _type_of(e)
            # links with an address are the app's shared menu, not part of this screen
            if e.get("href") and type_ == "link":
                continue
            chosen = None if grade == "legacy" else _selected_locator(item)
            # the registry name is the engine's own name for the control, character for character
            raw_name = clean(e.get("logical_name")) or clean(e.get("label")) or clean(e.get("accessible_name")) \
                or clean(e.get("text")) or clean(e.get("placeholder")) or clean(e.get("title"))
            # the table itself has no name but is what "the grid shows ..." checks read
            if chosen and chosen.get("strategy") == "role" and chosen.get("role") == "grid" and not chosen.get("value"):
                raw_name, type_ = "Grid", "grid"
            if e.get("role") == "menuitem" or (chosen or {}).get("role") == "menuitem":
                type_ = "other"
            # unnamed icon buttons and bare page numbers cannot be addressed or described reliably
            if not raw_name or re.match(r"^\d+$", raw_name):
                continue
            # table cells such as policy numbers (PCY347829343) are data that changes every run, not controls
            if re.search(r"\d{4,}", raw_name):
                continue
            locator = chosen or _to_locator(e, type_, _validated_locator(item.get("locators")))
            if not locator:
                continue

            is_menu_item = (chosen or {}).get("role") == "menuitem" or e.get("role") == "menuitem"
            base = raw_name
            name = raw_name  # exact: no type word added, no number or "Select" stripped
            dialog = (_dialog_scope(item) or {}).get("value", "")
            # the same name inside a dialog is a different control ("Save" on the page vs "Save" in a dialog)
            key = f"{type_}|{base.lower()}|{'m' if is_menu_item else ''}|{dialog.lower()}"
            fp = str(item.get("element_fingerprint") or "")
            # two DIFFERENT controls that read the same ("Clear" on the form and "Clear" inside the dropdown) stay two elements when
            # the engine found a different locator for each; the same control seen in several states keeps one fingerprint
            known = next((k for k, v in fingerprints.items() if v == fp and (k == key or k.startswith(key + "|"))), None) if fp else None
            first = elements.get(key)
            if known:
                key = known  # this very control was already added (in an earlier state)
                name = elements[key]["name"]
            elif first and fingerprints.get(key) not in ("", fp) and fp and first["locator"] != locator:
                n = 2
                while f"{key}|{n}" in elements:
                    n += 1
                key = f"{key}|{n}"
                name = f"{name} ({n})"
            if grade == "inferred":
                status = "inferred"
            elif grade == "validated":
                status = "validated"
            else:
                status = "validated" if any((l or {}).get("validation_status") == "validated" for l in item.get("locators") or []) else "candidate"
            prior = elements.get(key)
            # the same control seen in several states or rows is one element; a proven locator beats an inferred one
            if prior and not (prior["status"] == "inferred" and status == "validated"):
                continue
            aliases: list[str] = []
            for a in (clean(e.get("label")), clean(e.get("placeholder")), clean(e.get("title"))):
                if a and a.lower() != name.lower() and a not in aliases:
                    aliases.append(a)
            el = {"name": name, "aliases": aliases, "type": type_, "locator": locator, "params": [], "status": status}
            # greyed out when first seen: a test must not click it before something enables it
            within = _dialog_scope(item)
            if within:
                el["within"] = within
            if reveal.get(str(item.get("element_fingerprint"))):
                el["note"] = reveal[str(item.get("element_fingerprint"))]
            locs = item.get("locators") or []
            if locs and ((locs[0] or {}).get("validation") or {}).get("menu_trigger_required"):
                el["note"] = "Appears only after the row menu is opened: click the row’s Menu button first."
            # greyed out when first seen: a test must not click it before something enables it (kept in the note, which is stored)
            if e.get("disabled") and type_ in ("button", "link"):
                el["disabled"] = True
                el["note"] = f"{el['note']} {DISABLED_NOTE}" if el.get("note") else DISABLED_NOTE
            elements[key] = el
            fingerprints[key] = fp

    # two different controls the engine named identically (a "Search" field and a "Search" button): the first keeps the exact
    # name, the later ones are told apart by their type so every name in the registry is unique
    seen: dict[str, int] = {}
    # a control you can act on keeps the exact name before a plain label or text of the same name
    for el in sorted(elements.values(), key=lambda x: x["type"] == "other"):
        k = el["name"].lower()
        if k in seen:
            el["name"] = f"{el['name']} ({el['type']})"
            k = el["name"].lower()
            while k in seen:
                el["name"] += "'"
                k = el["name"].lower()
        seen[k] = 1

    title = clean(crawl["page"].get("title"))
    if page_type == "authentication":
        screen_name = "Login"
    aliases = [a for a in (title, screen_name.lower() + " screen", screen_name.lower() + " page") if a]
    if page_type == "authentication":
        aliases += ["sign in page", "login page"]
    screen = RegistryScreen.model_validate({
        "name": screen_name,
        "aliases": aliases,
        "path": url.path + (f"?{url.query}" if url.query else ""),
        "elements": list(elements.values()),
        "pageUrl": crawl["page"]["url"],
        **({"pageType": page_type} if page_type else {}),
    })
    return screen, stats


def crawl_to_screen(crawl: dict) -> RegistryScreen:
    return crawl_to_screen_with_stats(crawl)[0]


def _origin(url: str) -> str:
    u = urlparse(url)
    return f"{u.scheme}://{u.netloc}"


def merge_crawl(existing: Optional[LocatorRegistry], crawl: dict) -> LocatorRegistry:
    """Add (or replace by path) the page in an existing registry, so one file per page can be uploaded one after another."""
    screen = crawl_to_screen(crawl)
    origin = _origin(crawl["page"]["url"])
    from_crawler = existing is not None and existing.source == "crawler"
    keep = [s for s in existing.screens if s.path != screen.path] if from_crawler else []
    name = existing.application.name if from_crawler and existing.application.name else (crawl["page"].get("title") or urlparse(origin).hostname or "")
    return LocatorRegistry.model_validate({
        "version": 1,
        "application": {"name": name, "baseUrl": origin},
        "source": "crawler",
        "generatedAt": now_iso(),
        "screens": [s.dump() for s in keep] + [screen.dump()],
    })
