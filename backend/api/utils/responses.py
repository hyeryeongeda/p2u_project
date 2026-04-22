"""Standard response wrapper and global exception handlers."""
from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from utils.exceptions import APIException


def ok(data: Any = None, message: str = "OK", status_code: int = status.HTTP_200_OK) -> JSONResponse:
    """성공 응답 래퍼. {data, message} 포맷."""
    return JSONResponse(
        status_code=status_code,
        content=jsonable_encoder({"data": data, "message": message}),
    )


def no_content() -> JSONResponse:
    """204 응답. 명세상 body 없음."""
    return JSONResponse(status_code=status.HTTP_204_NO_CONTENT, content=None)


def _error_body(
    *,
    error: str,
    message: str,
    status_code: int,
    details: list[dict] | None = None,
) -> dict:
    body: dict = {"error": error, "message": message, "status_code": status_code}
    if details is not None:
        body["details"] = details
    return body


async def api_exception_handler(request: Request, exc: APIException) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content=_error_body(
            error=exc.error_code,
            message=exc.message,
            status_code=exc.status_code,
            details=exc.details,
        ),
    )


async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    details: list[dict] = []
    for err in exc.errors():
        # loc 예: ("body", "login_id")  →  "login_id"
        loc = [str(x) for x in err.get("loc", []) if x not in ("body", "query", "path")]
        field = ".".join(loc) if loc else "__root__"
        details.append({"field": field, "message": err.get("msg", "invalid")})

    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content=_error_body(
            error="VALIDATION_ERROR",
            message="Invalid input",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            details=details,
        ),
    )


async def http_exception_handler(
    request: Request, exc: StarletteHTTPException
) -> JSONResponse:
    # FastAPI/Starlette 기본 HTTPException도 통일된 포맷으로
    return JSONResponse(
        status_code=exc.status_code,
        content=_error_body(
            error="HTTP_ERROR",
            message=str(exc.detail),
            status_code=exc.status_code,
        ),
    )


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(APIException, api_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
