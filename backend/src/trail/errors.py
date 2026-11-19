"""Error envelope: every error response is ``{"error": {"code": ..., "message": ...}}``.

Stack traces and provider error bodies are logged server-side and never sent to the client.
Uncaught exceptions become the 500 envelope in ``trail.middleware.UnhandledErrorMiddleware``.
"""

from __future__ import annotations

from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from trail.middleware import REQUEST_ID_HEADER

_STATUS_CODES: dict[int, str] = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "payload_too_large",
    415: "unsupported_media_type",
    422: "validation_error",
    429: "rate_limited",
    500: "internal_error",
    503: "service_unavailable",
}


class ErrorBody(BaseModel):
    code: str
    message: str


class ErrorEnvelope(BaseModel):
    error: ErrorBody


class AppError(Exception):
    """Raise from services for an expected, client-visible error."""

    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 400,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.headers = headers


class NotFoundError(AppError):
    def __init__(self, message: str = "Resource not found") -> None:
        super().__init__("not_found", message, 404)


def code_for_status(status_code: int) -> str:
    return _STATUS_CODES.get(status_code, "http_error" if status_code < 500 else "internal_error")


def error_response(
    request: Request,
    status_code: int,
    code: str,
    message: str,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body = ErrorEnvelope(error=ErrorBody(code=code, message=message)).model_dump()
    out_headers = dict(headers or {})
    request_id = getattr(request.state, "request_id", None)
    if request_id:
        out_headers[REQUEST_ID_HEADER] = request_id
    return JSONResponse(status_code=status_code, content=body, headers=out_headers)


async def _app_error_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, AppError)
    return error_response(request, exc.status_code, exc.code, exc.message, exc.headers)


async def _http_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    if isinstance(exc.detail, str) and exc.detail:
        message = exc.detail
    else:
        try:
            message = HTTPStatus(exc.status_code).phrase
        except ValueError:
            message = "Request failed"
    return error_response(
        request, exc.status_code, code_for_status(exc.status_code), message, exc.headers
    )


# A request-model validator raises ``PydanticCustomError(TOO_LARGE_ERROR_TYPE, ...)`` for an
# over-size payload (AI_SPEC §10: "413-style too_large on paste").
TOO_LARGE_ERROR_TYPE = "too_large"


async def _validation_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    for err in exc.errors():
        if err.get("type") == TOO_LARGE_ERROR_TYPE:
            return error_response(request, 413, "too_large", str(err.get("msg", "Too large")))
    # Build the message from location + reason only; never echo the submitted input back.
    parts: list[str] = []
    for err in exc.errors()[:5]:
        loc = ".".join(str(p) for p in err.get("loc", ()) if p != "body") or "request"
        parts.append(f"{loc}: {err.get('msg', 'invalid')}")
    message = "; ".join(parts) or "Request validation failed"
    return error_response(request, 422, "validation_error", message)


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _app_error_handler)
    app.add_exception_handler(StarletteHTTPException, _http_exception_handler)
    app.add_exception_handler(RequestValidationError, _validation_exception_handler)
    # Uncaught exceptions are handled by middleware.UnhandledErrorMiddleware (inside CORS), not
    # by an Exception handler here, which Starlette would run outside CORS and log twice.
