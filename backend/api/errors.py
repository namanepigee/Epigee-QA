"""Turns every error into the API's error envelope: { success: false, error: { code, message, details? } }."""
from __future__ import annotations

from typing import Any

import pydantic
from django.http import JsonResponse
from rest_framework import exceptions as drf_exceptions
from rest_framework.response import Response

from shared.config import env
from shared.utils.errors import AppError
from shared.utils.logger import logger


def flatten_pydantic(err: pydantic.ValidationError) -> dict[str, Any]:
    """Same shape as zod's error.flatten(): { formErrors: [...], fieldErrors: { field: [...] } }."""
    form: list[str] = []
    fields: dict[str, list[str]] = {}
    for e in err.errors():
        loc = [str(p) for p in e.get("loc", ()) if p != "__root__"]
        msg = e.get("msg", "Invalid value")
        msg = msg[len("Value error, "):] if msg.startswith("Value error, ") else msg
        if loc:
            fields.setdefault(loc[0], []).append(msg)
        else:
            form.append(msg)
    return {"formErrors": form, "fieldErrors": fields}


def error_body(code: str, message: str, details: Any = None) -> dict[str, Any]:
    error: dict[str, Any] = {"code": code, "message": message}
    if details is not None:
        error["details"] = details
    return {"success": False, "error": error}


def to_response(exc: BaseException) -> tuple[int, dict[str, Any]]:
    if isinstance(exc, pydantic.ValidationError):
        return 400, error_body("VALIDATION_ERROR", "Invalid request data", flatten_pydantic(exc))
    if isinstance(exc, AppError):
        if exc.status_code >= 500:
            logger.error(f"[AppError] {exc.message}", {"code": exc.code, "details": exc.details})
        else:
            logger.warn(f"[AppError] {exc.message}", {"code": exc.code, "details": exc.details})
        return exc.status_code, error_body(exc.code, exc.message, exc.details)
    if isinstance(exc, drf_exceptions.ParseError):
        return 400, error_body("VALIDATION_ERROR", f"Invalid request body: {exc.detail}")
    if isinstance(exc, drf_exceptions.UnsupportedMediaType):
        return 415, error_body("UNSUPPORTED_MEDIA_TYPE", str(exc.detail))
    if isinstance(exc, drf_exceptions.MethodNotAllowed):
        return 405, error_body("METHOD_NOT_ALLOWED", str(exc.detail))
    if isinstance(exc, drf_exceptions.APIException):
        return exc.status_code, error_body("REQUEST_ERROR", str(exc.detail))
    import traceback
    logger.error(f"[UnhandledError] {exc}", {"type": type(exc).__name__, "traceback": traceback.format_exc()})
    message = "An unexpected internal error occurred" if env.NODE_ENV == "production" else str(exc)
    return 500, error_body("INTERNAL_SERVER_ERROR", message)


def exception_handler(exc: BaseException, context: dict) -> Response:
    """DRF exception handler (settings.REST_FRAMEWORK.EXCEPTION_HANDLER)."""
    status, body = to_response(exc)
    return Response(body, status=status)


def route_not_found(request, exception=None):
    """Unknown routes: 404 ROUTE_NOT_FOUND, like the Express app."""
    return JsonResponse(
        error_body("ROUTE_NOT_FOUND", f"Endpoint {request.method} {request.get_full_path()} not found"),
        status=404,
    )
