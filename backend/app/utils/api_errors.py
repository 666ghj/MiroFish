"""Helpers that keep internal details out of API error responses."""

import traceback
import uuid

from flask import jsonify

from .logger import get_logger

logger = get_logger('mirofish.api.errors')


def api_error_response(error: Exception, log_message: str):
    """Log the traceback and return a JSON response that does not contain it.

    Call this only from an ``except`` block, so that ``format_exc`` can read
    the active exception.
    """
    request_id = uuid.uuid4().hex[:12]
    logger.error(
        "%s [request_id=%s]: %s: %s",
        log_message,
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
    }), 500
