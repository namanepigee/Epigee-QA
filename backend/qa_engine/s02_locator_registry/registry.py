"""
Locator Registry: the "address book" of one application (produced by discovery / locator validation).
Every element is described once; test scripts only ever read locators from here.
Also: the application connection (URL + test logins, passwords encrypted at rest). No AI.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal, Optional

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import Field

from shared.config import env
from shared.contracts.base import ZModel, opt
from shared.utils.errors import NotFoundError

Strategy = Literal["role", "label", "text", "placeholder", "testid", "css"]
ElementType = Literal["button", "link", "input", "select", "checkbox", "grid", "column", "text", "tab", "other"]
ElementStatus = Literal["validated", "inferred", "candidate", "failed"]


class Locator(ZModel):
    strategy: Strategy
    # role: the accessible name. label/text/placeholder/testid/css: the value. May contain {{param}} placeholders.
    value: str = ""
    # role strategy only, e.g. button, link, checkbox, combobox, row, columnheader
    role: Optional[str] = opt()


# The locator file keeps one note per element; a control that starts greyed out carries this sentence in it
DISABLED_NOTE = "Disabled until the form is filled in."


class RegistryElement(ZModel):
    name: str = Field(min_length=1)
    aliases: list[str] = Field(default_factory=list)
    type: ElementType = "other"
    locator: Locator
    # names of {{placeholders}} the locator needs, e.g. ["policy"] for a row-specific checkbox
    params: list[str] = Field(default_factory=list)
    # optional container the element must be found inside, e.g. the grid row of one policy
    within: Optional[Locator] = opt()
    # validated: the crawler proved it unique and visible. inferred: derived from a pattern, not proven.
    status: ElementStatus = "validated"
    # how to reach the element when it is not always on screen, e.g. "open the row menu first"
    note: Optional[str] = opt()
    # the control is greyed out when the screen first opens (it is enabled by an earlier entry or selection)
    disabled: bool = False


class RegistryScreen(ZModel):
    name: str = Field(min_length=1)
    aliases: list[str] = Field(default_factory=list)
    path: str = "/"
    elements: list[RegistryElement] = Field(default_factory=list)
    # where it was discovered (full URL) and what kind of page it is (authentication, form, table, ...)
    pageUrl: Optional[str] = opt()
    pageType: Optional[str] = opt()


class Application(ZModel):
    name: str = ""
    baseUrl: str = ""


class LocatorRegistry(ZModel):
    version: Literal[1] = 1
    application: Application = Field(default_factory=Application)
    generatedAt: Optional[str] = opt()
    source: Optional[str] = opt()
    screens: list[RegistryScreen] = Field(min_length=1)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


# ---------- per-project / per-feature storage ----------

_SAFE = re.compile(r"^[A-Za-z0-9_-]+$")


def project_dir(project_id: str) -> Path:
    if not _SAFE.match(project_id or ""):
        raise ValueError("Invalid project id")
    return env.projects_dir / project_id


def feature_dir(feature_id: str) -> Path:
    """Working folder of one feature (its discovery session and history): storage/projects/<projectId>/features/<featureId>/."""
    from shared.db.models import Feature
    if not _SAFE.match(feature_id or ""):
        raise ValueError("Invalid feature id")
    f = Feature.objects.filter(id=feature_id).only("project_id").first()
    if not f:
        raise NotFoundError(f"Feature '{feature_id}'")
    return project_dir(f.project_id) / "features" / feature_id


def _read_json(file: Path) -> Any:
    try:
        return json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# ---------- the locator file, stored in the database (locator_screens + locator_elements) ----------

def _element_row(e: RegistryElement, position: int) -> dict[str, Any]:
    return {"name": e.name, "aliases": list(e.aliases), "type": e.type, "strategy": e.locator.strategy, "value": e.locator.value,
            "role": e.locator.role, "params": list(e.params), "within": e.within.dump() if e.within else None, "status": e.status,
            "note": e.note, "position": position}


def _element_of(row: Any) -> dict[str, Any]:
    loc: dict[str, Any] = {"strategy": row.strategy, "value": row.value or ""}
    if row.role:
        loc["role"] = row.role
    out: dict[str, Any] = {"name": row.name, "aliases": list(row.aliases or []), "type": row.type, "locator": loc,
                           "params": list(row.params or []), "status": row.status}
    if row.within:
        out["within"] = row.within
    if row.note:
        out["note"] = row.note
        if DISABLED_NOTE in row.note:
            out["disabled"] = True
    return out


def load_registry(feature_id: str) -> Optional[LocatorRegistry]:
    """The feature's generated locators as one LocatorRegistry (the shape stages 03-05 read), or None when nothing was discovered yet."""
    from shared.db.models import AppConnection, LocatorScreen
    screens = list(LocatorScreen.objects.filter(feature_id=feature_id).prefetch_related("elements").order_by("position", "created_at"))
    if not screens:
        return None
    conn = AppConnection.objects.filter(feature_id=feature_id).select_related("feature").first()
    data = {
        "version": 1,
        "application": {"name": conn.feature.name if conn else "", "baseUrl": conn.base_url if conn else ""},
        "source": "discovery",
        "generatedAt": max(s.updated_at for s in screens).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        "screens": [{"name": s.name, "aliases": list(s.aliases or []), "path": s.path, "pageUrl": s.page_url or None, "pageType": s.page_type or None,
                     "elements": [_element_of(e) for e in s.elements.all()]} for s in screens],
    }
    data["screens"] = [{k: v for k, v in sc.items() if v is not None} for sc in data["screens"]]
    try:
        return LocatorRegistry.model_validate(data)
    except Exception:
        return None


def save_registry(feature_id: str, registry: LocatorRegistry, *, discovery_run_id: Optional[str] = None,
                  changed_paths: Optional[set[str]] = None) -> None:
    """Replaces the feature's screens with the registry's screens (one transaction). Screens in changed_paths are
    linked to the discovery run that produced them; the others keep their link."""
    from django.db import transaction
    from shared.db.models import LocatorElement, LocatorScreen
    with transaction.atomic():
        old_runs = dict(LocatorScreen.objects.filter(feature_id=feature_id).values_list("path", "discovery_run_id"))
        LocatorScreen.objects.filter(feature_id=feature_id).delete()
        for i, s in enumerate(registry.screens):
            run_id = discovery_run_id if (changed_paths is None or s.path in changed_paths) else old_runs.get(s.path)
            row = LocatorScreen.objects.create(feature_id=feature_id, name=s.name, aliases=list(s.aliases), path=s.path, page_url=s.pageUrl or "",
                                               page_type=s.pageType, discovery_run_id=run_id, position=i)
            LocatorElement.objects.bulk_create([LocatorElement(screen=row, **_element_row(e, j)) for j, e in enumerate(s.elements)])


def summarize_registry(r: LocatorRegistry) -> dict[str, Any]:
    return {
        "application": r.application.dump(),
        "source": r.source or "discovery",
        "generatedAt": r.generatedAt,
        "screens": [{"name": s.name, "path": s.path, "pageType": s.pageType, "elements": len(s.elements),
                     "elementList": [{"name": e.name, "type": e.type, "status": e.status, "locator": _describe(e), **({"note": e.note} if e.note else {})}
                                     for e in s.elements]} for s in r.screens],
        "totalElements": sum(len(s.elements) for s in r.screens),
    }


def _describe(e: RegistryElement) -> str:
    """How the element is found, in plain words (shown on the Application screen)."""
    l = e.locator
    what = {"role": f"{l.role or 'element'} named \"{l.value}\"", "label": f"field labelled \"{l.value}\"", "text": f"text \"{l.value}\"",
            "placeholder": f"field with placeholder \"{l.value}\"", "testid": f"test id \"{l.value}\"", "css": f"CSS {l.value}"}[l.strategy]
    if l.strategy == "role" and not l.value:
        what = f"the only {l.role} on the screen"
    if e.within:
        what += f" inside the {e.within.role or 'container'} \"{e.within.value}\""
    return what


# ---------- application connection (passwords encrypted at rest, AES-256-GCM, same format as before) ----------

def _secret_key() -> bytes:
    return hashlib.sha256(env.APP_SECRET.encode("utf-8")).digest()


def encrypt(plain: str) -> str:
    iv = os.urandom(12)
    ct_and_tag = AESGCM(_secret_key()).encrypt(iv, plain.encode("utf-8"), None)
    enc, tag = ct_and_tag[:-16], ct_and_tag[-16:]
    return ".".join(base64.b64encode(b).decode("ascii") for b in (iv, tag, enc))


def decrypt(token: str) -> str:
    iv, tag, enc = (base64.b64decode(p) for p in token.split("."))
    return AESGCM(_secret_key()).decrypt(iv, enc + tag, None).decode("utf-8")


def load_connection(feature_id: str) -> dict[str, Any]:
    """Public view: passwords are never returned, only whether one is saved."""
    from shared.db.models import AppConnection, TestLogin
    conn = AppConnection.objects.filter(feature_id=feature_id).first()
    logins = TestLogin.objects.filter(feature_id=feature_id)
    return {
        "baseUrl": conn.base_url if conn else "",
        "environment": conn.environment if conn else "QA",
        "logins": [{"role": l.role, "username": l.username, "hasPassword": bool(l.password_enc)} for l in logins],
    }


def save_connection(feature_id: str, data: dict[str, Any]) -> None:
    from django.db import transaction
    from shared.db.models import AppConnection, Feature, TestLogin
    if not Feature.objects.filter(id=feature_id).exists():
        raise NotFoundError(f"Feature '{feature_id}'")
    with transaction.atomic():
        AppConnection.objects.update_or_create(feature_id=feature_id, defaults={"base_url": data.get("baseUrl", ""), "environment": data.get("environment", "QA")})
        existing = list(TestLogin.objects.filter(feature_id=feature_id))
        keep: list[str] = []
        for i, l in enumerate(data.get("logins", [])):
            prev = next((p for p in existing if p.role == l["role"] and p.username == l["username"]), None)
            # an empty password keeps the saved one
            enc = encrypt(l["password"]) if l.get("password") else (prev.password_enc if prev else None)
            if prev:
                prev.password_enc, prev.position = enc, i
                prev.save()
                keep.append(prev.id)
            else:
                keep.append(TestLogin.objects.create(feature_id=feature_id, role=l["role"], username=l["username"], password_enc=enc, position=i).id)
        TestLogin.objects.filter(feature_id=feature_id).exclude(id__in=keep).delete()


def load_login_secret(feature_id: str) -> Optional[dict[str, str]]:
    """The first saved test login of the feature with its password decrypted. Only for starting a run; never return this to the browser."""
    from shared.db.models import TestLogin
    login = next((x for x in TestLogin.objects.filter(feature_id=feature_id) if x.username and x.password_enc), None)
    if not login:
        return None
    try:
        return {"role": login.role, "username": login.username, "password": decrypt(login.password_enc)}
    except Exception:
        return None
