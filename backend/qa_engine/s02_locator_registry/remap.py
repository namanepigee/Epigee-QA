"""Re-runs element matching for every unresolved step of the feature's non-approved cases. No AI is called."""
from __future__ import annotations

from django.utils import timezone as djtz

from shared.db.models import TestCase, TestStep

from .registry import LocatorRegistry
from .step_mapping import remap_step


def remap_feature(feature_id: str, registry: LocatorRegistry) -> dict[str, int]:
    out = {"cases": 0, "stepsChecked": 0, "stepsResolved": 0, "casesNowReady": 0, "skippedApproved": 0}
    cases = TestCase.objects.filter(feature_id=feature_id).exclude(status="DEPRECATED").prefetch_related("steps")
    for tc in cases:
        if tc.status == "APPROVED":
            out["skippedApproved"] += 1
            continue
        changed = False
        unresolved = 0
        for st in sorted(tc.steps.all(), key=lambda s: s.step_number):
            loc = st.locator if isinstance(st.locator, dict) else None
            if not (loc and str(loc.get("description") or "").startswith("UNMAPPED")):
                continue
            out["stepsChecked"] += 1
            r = remap_step(registry, {"action": st.action, "description": st.description, "locator": loc})
            if not r:
                unresolved += 1
                continue
            out["stepsResolved"] += 1
            changed = True
            # a resolved navigate step carries no element, so its gap marker is cleared
            fields = {"requires_discovery": False, "locator": r.get("locator")}
            if r.get("inputData"):
                fields["input_data"] = r["inputData"]
            TestStep.objects.filter(id=st.id).update(updated_at=djtz.now(), **fields)
        if changed:
            ready = unresolved == 0
            TestCase.objects.filter(id=tc.id).update(updated_at=djtz.now(), automation_readiness="READY_FOR_AUTOMATION" if ready else "REQUIRES_DISCOVERY")
            if ready:
                out["casesNowReady"] += 1
        out["cases"] += 1
    return out
