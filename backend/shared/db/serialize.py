"""
Model rows -> the JSON shape the API always returned (the earlier Prisma shape): camelCase keys, foreign keys as
`<name>Id`, dates as ISO strings in UTC with a trailing Z. The frontend depends on exactly this shape.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable

from django.db import models


def camel(name: str) -> str:
    head, *rest = name.split("_")
    return head + "".join(p[:1].upper() + p[1:] for p in rest)


def iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def row(obj: models.Model | None, *, exclude: Iterable[str] = ()) -> dict[str, Any] | None:
    """All concrete columns of one row, Prisma-style. `exclude` takes camelCase names."""
    if obj is None:
        return None
    skip = set(exclude)
    out: dict[str, Any] = {}
    for f in obj._meta.concrete_fields:
        key = camel(f.attname)
        if key in skip:
            continue
        value = getattr(obj, f.attname)
        if isinstance(value, datetime):
            value = iso(value)
        out[key] = value
    return out


def rows(objs: Iterable[models.Model], **kw) -> list[dict[str, Any]]:
    return [row(o, **kw) for o in objs]  # type: ignore[misc]
