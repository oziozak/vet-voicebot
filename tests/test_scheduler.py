# tests/test_scheduler.py
from unittest.mock import AsyncMock, patch

import pytest

from scheduler import warm_cache_for_horizon
from schemas import ClinicCtx


@pytest.mark.asyncio
async def test_warm_cache_runs_without_live_db():
    clinic = ClinicCtx(
        id="1",
        name="Test Clinic",
        slug="test-clinic",
        calendar_id="test@calendar.com",
        timezone="Europe/Istanbul",
        working_hours_start=9,
        working_hours_end=18,
        appointment_duration_minutes=30,
        business_type="vet",
    )

    with patch("scheduler._get_all_clinic_ctxs", new_callable=AsyncMock, return_value=[clinic]) as mock_get_clinics, \
         patch("scheduler.fetch_available_slots", new_callable=AsyncMock) as mock_fetch_slots:
        await warm_cache_for_horizon(horizon_days=1)

    mock_get_clinics.assert_awaited_once()
    assert mock_fetch_slots.await_count == 1
    assert mock_fetch_slots.await_args.args[0] == clinic
