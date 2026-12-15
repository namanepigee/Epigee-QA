"""HTTP request logging: one line per request with status and duration."""
from __future__ import annotations

import time

from shared.utils.logger import logger


class RequestLogMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        start = time.monotonic()
        response = self.get_response(request)
        ms = int((time.monotonic() - start) * 1000)
        path = request.get_full_path()
        # the UI polls run status every 3 s: keep that at debug level so it does not bury real events
        polling = request.method == "GET" and "/pipeline/runs/" in path and response.status_code < 400
        (logger.debug if polling else logger.info)(f"{request.method} {path} {response.status_code} - {ms}ms")
        return response
