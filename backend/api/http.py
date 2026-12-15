"""Small helpers shared by the views: the success envelope and request-body validation with pydantic models."""
from __future__ import annotations

from typing import Any, TypeVar

from pydantic import BaseModel
from rest_framework.response import Response

M = TypeVar("M", bound=BaseModel)


def ok(data: Any, status: int = 200, message: str | None = None) -> Response:
    body: dict[str, Any] = {"success": True, "data": data}
    if message:
        body["message"] = message
    return Response(body, status=status)


def body_of(request) -> dict[str, Any]:
    data = request.data
    if isinstance(data, dict):
        return dict(data)
    if hasattr(data, "dict"):
        return data.dict()
    return {}


def parse(model: type[M], data: Any) -> M:
    """Validates a request body; a failure becomes 400 VALIDATION_ERROR (see api/errors.py)."""
    return model.model_validate(data if data is not None else {})


def query(request, name: str) -> str | None:
    v = request.query_params.get(name)
    return v if v not in (None, "") else None
