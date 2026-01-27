# rate_limiting.py - Rate limiting configuration for the API
"""
Rate limiting protects against:
- Brute-force password attacks
- API abuse and scraping
- DDoS attacks
- Costly endpoint abuse (voice/AI calls)

Limits are per IP address by default.
"""
import logging
from slowapi import Limiter
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from fastapi import Request
from fastapi.responses import JSONResponse
from settings import settings

logger = logging.getLogger(__name__)


def get_client_ip(request: Request) -> str:
    """
    Get client IP address, handling reverse proxies.
    Checks X-Forwarded-For header first (set by load balancers like Render, Heroku).
    """
    # Check for forwarded IP (from reverse proxy/load balancer)
    forwarded_for = request.headers.get("X-Forwarded-For")
    if forwarded_for:
        # X-Forwarded-For can contain multiple IPs; first one is the client
        return forwarded_for.split(",")[0].strip()
    
    # Check for real IP header (some proxies use this)
    real_ip = request.headers.get("X-Real-IP")
    if real_ip:
        return real_ip.strip()
    
    # Fall back to direct connection IP
    return get_remote_address(request)


# Create the limiter instance
# Uses in-memory storage by default (sufficient for single-instance deployments)
# For multi-instance deployments, configure Redis storage
limiter = Limiter(
    key_func=get_client_ip,
    default_limits=["200/minute"],  # Default limit for all endpoints
    storage_uri="memory://",  # In-memory storage (use "redis://..." for distributed)
    strategy="fixed-window",  # Simple fixed window strategy
)


# ============================================================================
# RATE LIMIT DEFINITIONS
# ============================================================================
# These can be used as decorators on endpoints

# Authentication - strict limits to prevent brute-force
AUTH_LIMIT = "5/minute"           # 5 login attempts per minute
REGISTER_LIMIT = "3/minute"       # 3 registration attempts per minute
PASSWORD_RESET_LIMIT = "3/hour"   # 3 password reset requests per hour

# Voice/AI endpoints - moderate limits (these cost money!)
VOICE_LIMIT = "30/minute"         # 30 voice API calls per minute per IP
AI_LIMIT = "20/minute"            # 20 AI calls per minute

# General API - reasonable limits
API_LIMIT = "100/minute"          # 100 API calls per minute
SEARCH_LIMIT = "30/minute"        # 30 search queries per minute

# Admin endpoints - more permissive for legitimate admins
ADMIN_LIMIT = "200/minute"        # 200 admin API calls per minute


def rate_limit_exceeded_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    """
    Custom handler for rate limit exceeded errors.
    Returns a user-friendly JSON response.
    """
    # Log the rate limit violation
    client_ip = get_client_ip(request)
    logger.warning(
        f"Rate limit exceeded: {exc.detail} | IP: {client_ip} | Path: {request.url.path}"
    )
    
    return JSONResponse(
        status_code=429,
        content={
            "error": "rate_limit_exceeded",
            "message": "Too many requests. Please slow down and try again later.",
            "detail": str(exc.detail),
            "retry_after": getattr(exc, "retry_after", 60),
        },
        headers={
            "Retry-After": str(getattr(exc, "retry_after", 60)),
            "X-RateLimit-Limit": exc.detail if exc.detail else "unknown",
        }
    )


def setup_rate_limiting(app):
    """
    Configure rate limiting for a FastAPI application.
    Call this in main.py after creating the app.
    """
    # Add the limiter to app state
    app.state.limiter = limiter
    
    # Add the SlowAPI middleware
    app.add_middleware(SlowAPIMiddleware)
    
    # Register the custom exception handler
    app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)
    
    logger.info("Rate limiting configured successfully")
    
    if not settings.is_production:
        logger.info(f"Rate limits: AUTH={AUTH_LIMIT}, VOICE={VOICE_LIMIT}, API={API_LIMIT}")


# ============================================================================
# ENDPOINT-SPECIFIC LIMITERS
# ============================================================================
# Use these as decorators on specific endpoints

def limit_auth(func):
    """Decorator for authentication endpoints (login, etc.)"""
    return limiter.limit(AUTH_LIMIT)(func)

def limit_register(func):
    """Decorator for registration endpoint"""
    return limiter.limit(REGISTER_LIMIT)(func)

def limit_password_reset(func):
    """Decorator for password reset endpoint"""
    return limiter.limit(PASSWORD_RESET_LIMIT)(func)

def limit_voice(func):
    """Decorator for voice/Twilio endpoints"""
    return limiter.limit(VOICE_LIMIT)(func)

def limit_api(func):
    """Decorator for general API endpoints"""
    return limiter.limit(API_LIMIT)(func)

def limit_search(func):
    """Decorator for search endpoints"""
    return limiter.limit(SEARCH_LIMIT)(func)
