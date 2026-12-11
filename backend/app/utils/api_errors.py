"""Helpers that keep internal details out of API error responses."""

import traceback
import uuid

from flask import jsonify

from .logger import get_logger

logger = get_logger('mirofish.api.errors')


def new_request_id() -> str:
    """Return a short id that links a client error to the server log."""
    return uuid.uuid4().hex[:12]


def api_error_response(error: Exception, log_message: str | None = None,
                       status: int = 500):
    """Log the traceback and return a JSON response that does not contain it.

    Call this only from an ``except`` block, so that ``format_exc`` can read
    the active exception.
    """
    request_id = new_request_id()
    logger.error(
        "%s [request_id=%s]: %s: %s",
        log_message or "API request failed",
        request_id,
        type(error).__name__,
        error,
    )
    logger.debug(
        "Traceback [request_id=%s]:\n%s",
        request_id,
        traceback.format_exc(),
    )
    return jsonify({
        "success": False,
        "error": str(error),
        "request_id": request_id,
    }), status
