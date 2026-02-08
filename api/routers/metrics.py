from fastapi import APIRouter, Header, HTTPException, status

from observability import get_metrics_snapshot
from settings import settings


metrics_router = APIRouter(prefix="/internal", tags=["internal"])


@metrics_router.get("/metrics")
async def metrics(x_internal_metrics_token: str | None = Header(default=None)) -> dict:
    """
    Returns in-memory metrics snapshot.
    If INTERNAL_METRICS_TOKEN is configured, request must send matching
    X-Internal-Metrics-Token header.
    """
    configured_token = (settings.INTERNAL_METRICS_TOKEN or "").strip()
    if configured_token and x_internal_metrics_token != configured_token:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

    return get_metrics_snapshot()
