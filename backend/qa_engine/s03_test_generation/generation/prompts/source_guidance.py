from __future__ import annotations

from typing import Any, Literal

SourceType = Literal["BRD", "USER_MANUAL", "BRD_AND_MANUAL"]


def normalize_source_type(v: Any) -> SourceType:
    t = str(v if v is not None else "").upper()
    return "USER_MANUAL" if t == "USER_MANUAL" else "BRD_AND_MANUAL" if t == "BRD_AND_MANUAL" else "BRD"


def source_guidance(source_type: str | None = None) -> str:
    """Extra instructions when the uploaded document is a user manual instead of a BRD. Empty for a BRD."""
    if source_type == "BRD_AND_MANUAL":
        return BOTH_GUIDANCE
    if source_type != "USER_MANUAL":
        return ""
    return """SOURCE TYPE: USER MANUAL. The document below describes how the finished application is used. Treat it as the description of the expected behaviour and derive the requirements from it.
Use ONLY the functional content: screens and menu paths, fields and their rules, buttons and actions, step-by-step procedures (every procedure is a flow to test), roles and permissions, validations and the error or success messages the manual quotes, statuses, notifications, limits and calculations.
IGNORE everything else: product introductions and marketing text, installation or setup, system requirements, legal notices, contact and support details, release notes, and glossary entries that describe no behaviour.
Use screen, field and button names exactly as the manual writes them. Keep a procedure's numbered steps in the same order as test steps. Messages quoted in the manual may be asserted word for word.
Never add behaviour the manual does not describe. Where it is silent about a validation, error or permission, leave it out: write no item and no test case for it, and never invent credentials, roles, limits or option names.

"""


BOTH_GUIDANCE = """SOURCE TYPE: BRD AND USER MANUAL. The content below holds TWO documents about the SAME feature, each starting with a line "=== DOCUMENT n OF 2: ... ===".
DOCUMENT 1 is the BRD: it states what the feature must do (rules, limits, roles, validations, calculations, statuses). DOCUMENT 2 is the user manual: it shows how the finished application is used (screen and menu paths, exact field and button names, step-by-step procedures, quoted messages).
Treat them as ONE specification and write ONE set of requirements and test cases:
- Derive every behaviour ONCE. When both documents describe the same behaviour, write a single requirement and a single test case, not one for each document.
- Take the rules, limits and intent from the BRD. Take the exact screen, field and button names, the order of steps and any quoted messages from the manual, because the tests will run on the real screens.
- Behaviour found in only one document is still tested. If the manual is silent about something the BRD requires, keep the BRD wording and write no extra item about what the manual lacks. If the BRD is silent about something the manual describes, test it as the manual describes it.
- If the two documents disagree, do not pick silently: write the test case from the manual (what the user actually sees); when application screens are provided, what those screens show wins over both documents. Mark the requirement as ambiguous and state both versions in its ambiguity notes.
- From the manual use ONLY the functional content (screens, fields, procedures, roles, validations, messages). IGNORE introductions, marketing, installation, legal notices, contact details, release notes and glossary entries that describe no behaviour.
- In each requirement's source reference say which document it came from (BRD, manual, or both).
Never add behaviour that neither document describes.

"""
