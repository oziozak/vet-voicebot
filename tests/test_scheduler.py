# tests/test_scheduler.py
import pytest
from scheduler import warm_cache_for_horizon

@pytest.mark.asyncio
async def test_warm_cache_runs():
    # Sadece çağrının hata atmamasını ve en az bir gün için çalışmasını bekleyelim
    await warm_cache_for_horizon(horizon_days=1)
