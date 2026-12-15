"""
Base model that behaves like the zod schemas it replaces:
 - strict types (no "1" -> 1 coercion), unknown keys dropped;
 - a field declared with `opt()` is LEFT OUT of the output when it was not given (zod `.optional()`),
   while fields with a default are always present (zod `.default()`).
"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_serializer

OMIT = "omit_unset"


def opt(**kw: Any) -> Any:
    """An optional field without a default: absent in, absent out."""
    extra = dict(kw.pop("json_schema_extra", None) or {})
    extra[OMIT] = True
    return Field(default=None, json_schema_extra=extra, **kw)


class ZModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="ignore", populate_by_name=True)

    @model_serializer(mode="wrap")
    def _omit_unset(self, handler):
        data = handler(self)
        if isinstance(data, dict):
            for name, field in type(self).model_fields.items():
                extra = field.json_schema_extra if isinstance(field.json_schema_extra, dict) else {}
                if extra.get(OMIT) and name not in self.model_fields_set:
                    data.pop(field.alias or name, None)
        return data

    def dump(self) -> dict[str, Any]:
        return self.model_dump(mode="json", by_alias=True)
