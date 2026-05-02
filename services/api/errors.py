"""
services/api/errors.py

Global exception handlers returning consistent JSON error shapes.
"""
from __future__ import annotations
import uuid
from typing import Any, Dict
from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


def _error_body(code: str, message: str, request_id: str, details: Any = None) -> Dict:
    body: Dict[str, Any] = {"error": {"code": code, "message": message, "request_id": request_id}}
    if details:
        body["error"]["details"] = details
    return body


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def http_exc(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        rid = getattr(request.state, "request_id", str(uuid.uuid4()))
        codes = {400: "BAD_REQUEST", 401: "UNAUTHORIZED", 403: "FORBIDDEN", 404: "NOT_FOUND", 409: "CONFLICT", 429: "TOO_MANY_REQUESTS"}
        return JSONResponse(status_code=exc.status_code, content=_error_body(codes.get(exc.status_code, "HTTP_ERROR"), str(exc.detail), rid))

    @app.exception_handler(RequestValidationError)
    async def validation_exc(request: Request, exc: RequestValidationError) -> JSONResponse:
        rid = getattr(request.state, "request_id", str(uuid.uuid4()))
        return JSONResponse(status_code=422, content=_error_body("VALIDATION_ERROR", "Request body failed validation", rid, details=exc.errors()))

    @app.exception_handler(Exception)
    async def unhandled_exc(request: Request, exc: Exception) -> JSONResponse:
        rid = getattr(request.state, "request_id", str(uuid.uuid4()))
        return JSONResponse(status_code=500, content=_error_body("INTERNAL_SERVER_ERROR", "An unexpected error occurred.", rid))
