"""Consistent JSON error format for the API.

Every error response has the shape::

    {"error": {"code": "...", "message": "...", "details": ..., "request_id": "..."}}
"""

from typing import Any

from rest_framework.response import Response
from rest_framework.views import exception_handler

from .request_context import get_request_id


def api_exception_handler(exc: Exception, context: dict[str, Any]) -> Response | None:
    response = exception_handler(exc, context)
    if response is None:
        # Unhandled errors propagate so Django returns a 500 and logs the traceback.
        return None

    data = response.data
    code = getattr(exc, "default_code", "error")
    if isinstance(data, dict) and set(data) == {"detail"}:
        message = str(data["detail"])
        code = getattr(data["detail"], "code", code)
        # An exception may carry figures the client needs (e.g. a credit refusal).
        details = getattr(exc, "extra_details", None)
    else:
        message = "Request validation failed." if response.status_code == 400 else str(exc)
        details = data

    response.data = {
        "error": {
            "code": code,
            "message": message,
            "details": details,
            "request_id": get_request_id(),
        }
    }
    return response
