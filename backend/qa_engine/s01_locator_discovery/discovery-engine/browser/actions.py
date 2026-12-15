"""Strict read-only interaction policy and guarded Playwright execution."""
import re
from locator.candidates import candidates_for
from locator.validator import validate_candidates, build_locator

# Actions with an obvious business-data or file side effect are never executed.
BLOCKED = re.compile(
    r"\b(delete|remove|save|update|create|new|submit|approve|reject|pay|"
    r"purchase|send|upload|download|export|import|assign|allocate|confirm|process|"
    r"execute|lock|unlock|reset|retry|reprocess|post|hide|release|cancel transaction|logout|sign out)\b",
    re.I,
)
# Only explicit view/navigation/reveal actions are automatically explored.
SAFE_LABEL = re.compile(
    r"\b(view|details?|preview|show|open|more|options|audit|history|activity|expand|collapse|"
    r"close|dismiss|back|home|add|new|create|filter|menu)\b",
    re.I,
)
SAFE_ROLES = {"tab", "menuitem", "columnheader"}
POPUP_VALUES = {"menu", "listbox", "tree", "grid", "dialog"}


def classify_element(element):
    """Return SAFE_TO_EXPLORE, BLOCKED or REQUIRES_VALIDATION."""
    if element.get("disabled") or element.get("sensitive") or element.get("download"):
        return "BLOCKED"
    tag = (element.get("tag") or "").lower()
    role = (element.get("role") or "").lower()
    kind = (element.get("interaction_kind") or "").lower()
    label = " ".join(str(element.get(k) or "") for k in
                     ("accessible_name", "text", "title", "aria_label")).strip()
    href = element.get("href") or ""

    # An ordinary anchor navigates to a page; it does not itself submit a form
    # or select a file. Keep clearly destructive/download endpoints blocked.
    if tag == "a" and href:
        nav_blocked = re.compile(
            r"\b(delete|remove|save|submit|approve|reject|pay|purchase|send|"
            r"download|export|logout|sign out|confirm|process|execute|lock|"
            r"unlock|reset|retry|reprocess|post|release)\b", re.I
        )
        if element.get("download") or nav_blocked.search(label):
            return "BLOCKED"
        return "SAFE_TO_EXPLORE"

    if tag == "input" and (element.get("type") or "").lower() in {"button", "image"}:
        return "SAFE_TO_EXPLORE" if SAFE_LABEL.search(label) else "REQUIRES_VALIDATION"
    if tag in {"input", "textarea", "select", "option"}:
        # Dropdowns are opened through a safe inspection path; text/choice
        # fields are inventoried but never filled or toggled automatically.
        if tag == "select":
            return "SAFE_TO_EXPLORE"
        if role in {"combobox", "listbox"}:
            return "SAFE_TO_EXPLORE" if element.get("aria_haspopup") else "REQUIRES_VALIDATION"
        return "BLOCKED"
    if re.search(r"\b(submit|reset|file|password)\b", element.get("type") or "", re.I):
        return "BLOCKED"
    if BLOCKED.search(label):
        return "BLOCKED"
    if href and re.search(r"\.(?:pdf|csv|xlsx?|zip)(?:$|[?#])", href, re.I):
        return "BLOCKED"
    if href:
        return "SAFE_TO_EXPLORE"
    if kind == "pagination":
        # Non-interactive display text (e.g. "1–10 of 50") is often tagged as
        # pagination but is not a control. Only spans/divs without an explicit
        # button/link role are blocked; actual pagination buttons pass through.
        if tag in {"span", "div", "p", "td", "li"} and role not in {"button", "link", "option"}:
            return "BLOCKED"
        return "SAFE_TO_EXPLORE"
    if role in SAFE_ROLES:
        return "SAFE_TO_EXPLORE"
    if element.get("aria_expanded") in {"true", "false"}:
        return "SAFE_TO_EXPLORE"
    if element.get("aria_haspopup") in POPUP_VALUES:
        return "SAFE_TO_EXPLORE"
    if role in {"button", "link"} or tag in {"button", "a", "summary"}:
        if SAFE_LABEL.search(label):
            return "SAFE_TO_EXPLORE"
        return "REQUIRES_VALIDATION"
    if href:
        # Ordinary in-scope links are handled by URL discovery, not clicked here.
        return "REQUIRES_VALIDATION"
    return "REQUIRES_VALIDATION"


def safe_to_explore(element):
    return classify_element(element) == "SAFE_TO_EXPLORE"


async def execute_planned_action(page, snapshot, action, settings, allowed_url):
    kind = action.get("action")
    if kind in {"stop", "inspect"}:
        return {"status": "no_interaction", "action": kind}
    element = next((e for e in snapshot.get("elements", [])
                    if e.get("index") == action.get("element_index")), None)
    if not element:
        return {"status": "rejected", "reason": "Element is not present in the current snapshot"}
    classification = classify_element(element)
    if classification == "BLOCKED":
        return {"status": "rejected", "reason": "Action classification is BLOCKED",
                "classification": classification}
    if classification == "REQUIRES_VALIDATION" and not action.get("llm_approved"):
        return {"status": "rejected", "reason": "Action classification is REQUIRES_VALIDATION — not LLM-approved",
                "classification": classification}
    if element.get("href") and not allowed_url(element["href"]):
        return {"status": "rejected", "reason": "Target URL is outside configured discovery scope"}

    validation = await validate_candidates(
        page, candidates_for(element), require_enabled=True, require_actionable=True
    )
    candidate = validation.get("selected_locator")
    if not candidate:
        return {"status": "unresolved", "validation": validation}
    locator = build_locator(page, candidate)
    before_url = page.url
    action_completed = False
    try:
        # Download-like controls are blocked before this point. This listener
        # is a final safety net against unexpected download behaviour.
        async with page.expect_download(timeout=700) as download_info:
            if kind == "hover":
                await locator.hover(timeout=settings.action_timeout_ms)
            elif kind == "click":
                await locator.click(timeout=settings.action_timeout_ms)
            else:
                return {"status": "rejected", "reason": "Unsupported action"}
            action_completed = True
        try:
            download = await download_info.value
            return {"status": "blocked_download", "filename": download.suggested_filename}
        except Exception:
            pass
    except Exception as exc:
        # The expect_download timeout is normal when no download occurs.
        if not action_completed:
            return {"status": "failed", "error_type": type(exc).__name__,
                    "error": repr(exc)[:400], "locator": candidate}
    try:
        await page.wait_for_load_state("domcontentloaded", timeout=1500)
    except Exception:
        pass
    try:
        await page.wait_for_timeout(250)
    except Exception:
        pass
    after_url = page.url
    if not allowed_url(after_url):
        try:
            await page.go_back(wait_until="domcontentloaded", timeout=5000)
        except Exception:
            pass
        return {"status": "reverted", "reason": "Navigation escaped configured scope"}
    return {
        "status": "executed", "before_url": before_url, "after_url": after_url,
        "locator": candidate, "url_changed": after_url != before_url,
        "classification": classification,
    }
