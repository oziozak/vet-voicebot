# exception_handlers.py - Global exception handlers for the API
"""
Global exception handlers protect against information disclosure by:
- Catching all unhandled exceptions
- Logging full details server-side
- Returning safe, user-friendly responses
- Adding request IDs for debugging
"""
import logging
import traceback
import uuid
from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from pydantic import ValidationError
from settings import settings

logger = logging.getLogger(__name__)


def get_request_id(request: Request) -> str:
    """
    Get or generate a request ID for tracking.
    Checks for existing ID from headers (set by load balancer) or generates new one.
    """
    # Check for existing request ID from reverse proxy/load balancer
    request_id = request.headers.get("X-Request-ID")
    if not request_id:
        request_id = request.headers.get("X-Correlation-ID")
    if not request_id:
        # Generate a new one
        request_id = str(uuid.uuid4())[:8]  # Short ID for easier reference
    return request_id


async def generic_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """
    Handle all unhandled exceptions.
    
    - Logs the full error with traceback (for debugging)
    - Returns a safe, generic message to the user
    - Includes request_id for correlation
    """
    request_id = get_request_id(request)
    
    # Log the full error details (server-side only)
    logger.error(
        f"Unhandled exception | request_id={request_id} | "
        f"path={request.url.path} | method={request.method} | "
        f"error={type(exc).__name__}: {str(exc)}",
        exc_info=True  # This logs the full traceback
    )
    
    # In debug mode, include more details (but never in production!)
    if settings.DEBUG:
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "error": "internal_server_error",
                "message": str(exc),
                "type": type(exc).__name__,
                "request_id": request_id,
                "debug_traceback": traceback.format_exc().split("\n"),
            },
        )
    
    # Production: return safe, generic message
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "error": "internal_server_error",
            "message": "An unexpected error occurred. Please try again later.",
            "request_id": request_id,
        },
    )


async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """
    Handle HTTP exceptions (404, 401, 403, etc.) with consistent format.
    
    These are intentional errors (not bugs), so we can show the message.
    """
    request_id = get_request_id(request)
    
    # Log 4xx as warnings, 5xx as errors
    if exc.status_code >= 500:
        logger.error(
            f"HTTP {exc.status_code} | request_id={request_id} | "
            f"path={request.url.path} | detail={exc.detail}"
        )
    elif exc.status_code >= 400:
        logger.warning(
            f"HTTP {exc.status_code} | request_id={request_id} | "
            f"path={request.url.path} | detail={exc.detail}"
        )
    
    # Map status codes to error types
    error_type_map = {
        400: "bad_request",
        401: "unauthorized",
        403: "forbidden",
        404: "not_found",
        405: "method_not_allowed",
        409: "conflict",
        422: "validation_error",
        429: "rate_limit_exceeded",
        500: "internal_server_error",
        502: "bad_gateway",
        503: "service_unavailable",
    }
    error_type = error_type_map.get(exc.status_code, "error")
    
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": error_type,
            "message": exc.detail if exc.detail else "An error occurred",
            "request_id": request_id,
        },
        headers=getattr(exc, "headers", None),
    )


async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """
    Handle request validation errors (invalid input data).
    
    Shows which fields are invalid without exposing internal details.
    """
    request_id = get_request_id(request)
    
    # Log the validation error
    logger.warning(
        f"Validation error | request_id={request_id} | "
        f"path={request.url.path} | errors={exc.errors()}"
    )
    
    # Format errors in a user-friendly way
    formatted_errors = []
    for error in exc.errors():
        # Get the field location (e.g., "body.email" or "query.page")
        loc = ".".join(str(l) for l in error.get("loc", []))
        formatted_errors.append({
            "field": loc,
            "message": error.get("msg", "Invalid value"),
            "type": error.get("type", "value_error"),
        })
    
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "error": "validation_error",
            "message": "Invalid request data. Please check the errors below.",
            "errors": formatted_errors,
            "request_id": request_id,
        },
    )


async def pydantic_validation_handler(request: Request, exc: ValidationError) -> JSONResponse:
    """
    Handle Pydantic validation errors (from response models, etc.).
    """
    request_id = get_request_id(request)
    
    logger.error(
        f"Pydantic validation error | request_id={request_id} | "
        f"path={request.url.path} | errors={exc.errors()}"
    )
    
    # In production, don't expose Pydantic internals
    if settings.DEBUG:
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "error": "internal_validation_error",
                "message": "Response validation failed",
                "errors": exc.errors(),
                "request_id": request_id,
            },
        )
    
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "error": "internal_server_error",
            "message": "An unexpected error occurred. Please try again later.",
            "request_id": request_id,
        },
    )


def setup_exception_handlers(app: FastAPI) -> None:
    """
    Register all exception handlers with the FastAPI app.
    Call this in main.py after creating the app.
    """
    # Handle all unhandled exceptions
    app.add_exception_handler(Exception, generic_exception_handler)
    
    # Handle HTTP exceptions (404, 401, etc.)
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    
    # Handle request validation errors (invalid input)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    
    # Handle Pydantic validation errors
    app.add_exception_handler(ValidationError, pydantic_validation_handler)
    
    logger.info("Global exception handlers configured")
