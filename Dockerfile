# =============================================================================
# Production-Ready Dockerfile for VetiAsistan
# =============================================================================
# Security: Runs as non-root user
# Health: Built-in health check for container orchestration
# Performance: Configurable workers and timeouts
# =============================================================================

# 1. Base image - Python 3.12 slim for smaller size
FROM python:3.12-slim

# 2. Labels for image metadata
LABEL org.opencontainers.image.title="VetiAsistan"
LABEL org.opencontainers.image.description="Veterinary clinic voice assistant and appointment system"
LABEL org.opencontainers.image.vendor="VetiAsistan"

# 3. Environment variables
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# 4. Create non-root user for security
# Running as root is a security risk - if app is compromised, attacker has root access
RUN groupadd --gid 1000 appgroup && \
    useradd --uid 1000 --gid appgroup --shell /bin/bash --create-home appuser

# 5. Set working directory
WORKDIR /app

# 6. Install system dependencies (as root, before switching user)
RUN apt-get update && apt-get install -y \
    build-essential \
    portaudio19-dev \
    ca-certificates \
    openssl \
    curl \
    --no-install-recommends && \
    update-ca-certificates && \
    rm -rf /var/lib/apt/lists/* && \
    apt-get clean

# 7. Upgrade pip and setuptools
RUN pip install --upgrade pip setuptools wheel

# 8. Copy requirements first (for Docker layer caching)
COPY requirements.txt .

# 9. Install Python dependencies
RUN pip install --no-cache-dir -r requirements.txt

# 10. Copy application code
COPY --chown=appuser:appgroup . .

# 11. Switch to non-root user
USER appuser

# 12. Expose port (documentation only - actual port set by $PORT env var)
EXPOSE 8000

# 13. Health check - verify app is responding
# Checks /health endpoint every 30 seconds
# Allows 40 seconds for app startup before checking
# Retries 3 times before marking unhealthy
HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD curl --fail http://localhost:${PORT:-8000}/health || exit 1

# 14. Default environment variables (can be overridden)
ENV PORT=8000 \
    WORKERS=4 \
    TIMEOUT=120 \
    APP_ENV=production

# 15. Start command using shell to expand $PORT variable
# - Uses gunicorn with uvicorn workers for async support
# - Workers: configurable via $WORKERS env var (default 4)
# - Timeout: configurable via $TIMEOUT env var (default 120s)
# - Binds to $PORT for PaaS compatibility (Render, Heroku)
# - forwarded-allow-ips=* trusts X-Forwarded-For from load balancer
CMD ["sh", "-c", "gunicorn main:app \
    --worker-class uvicorn.workers.UvicornWorker \
    --workers ${WORKERS:-4} \
    --bind 0.0.0.0:${PORT:-8000} \
    --timeout ${TIMEOUT:-120} \
    --keep-alive 5 \
    --forwarded-allow-ips '*' \
    --access-logfile - \
    --error-logfile - \
    --capture-output"]
