from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from context import clinic_context
from main import app
from observability import _COUNTERS, _DURATIONS, get_metrics_snapshot, increment_metric, observe_duration
from schemas import ClinicCtx
from settings import settings
from tools.appointments import create_appointment


pytestmark = pytest.mark.asyncio
client = TestClient(app)


class _DummySession:
    async def __aenter__(self):
        return AsyncMock()

    async def __aexit__(self, exc_type, exc, tb):
        return None


def _clinic_ctx() -> ClinicCtx:
    return ClinicCtx(
        id="1",
        name="Demo Kuafor",
        calendar_id="demo@group.calendar.google.com",
        timezone="Europe/Istanbul",
        working_hours_start=9,
        working_hours_end=18,
        appointment_duration_minutes=30,
        slot_minutes=30,
        business_type="beauty",
    )


def _clear_metrics() -> None:
    _COUNTERS.clear()
    _DURATIONS.clear()


async def test_create_appointment_increments_tool_calls_metric(mocker):
    _clear_metrics()
    mocker.patch("tools.appointments.database.SessionLocal", return_value=_DummySession())

    token = clinic_context.set(_clinic_ctx())
    try:
        result = await create_appointment.ainvoke(
            {
                "appointment_date": "2026-02-10",
                "appointment_time": "13:00",
                "service": "Sac Kesimi",
            }
        )
    finally:
        clinic_context.reset(token)

    assert "telefon numaranıza ihtiyacım var" in result

    metrics = get_metrics_snapshot()
    assert any(
        item["name"] == "tool_calls"
        and item["labels"].get("tool") == "create_appointment"
        and item["value"] >= 1
        for item in metrics["counters"]
    )


async def test_internal_metrics_endpoint_returns_counters_and_durations(monkeypatch):
    _clear_metrics()
    monkeypatch.setattr(settings, "INTERNAL_METRICS_TOKEN", "")

    increment_metric("tool_calls", {"tool": "test_tool"})
    observe_duration("tool_duration_ms", 12.3, {"tool": "test_tool", "status": "success"})

    response = client.get("/internal/metrics")
    assert response.status_code == 200
    body = response.json()
    assert "counters" in body
    assert "durations" in body
    assert isinstance(body["counters"], list)
    assert isinstance(body["durations"], list)


async def test_internal_metrics_endpoint_requires_token_when_configured(monkeypatch):
    _clear_metrics()
    monkeypatch.setattr(settings, "INTERNAL_METRICS_TOKEN", "secret-token")

    no_header = client.get("/internal/metrics")
    assert no_header.status_code == 403

    wrong_header = client.get("/internal/metrics", headers={"X-Internal-Metrics-Token": "wrong"})
    assert wrong_header.status_code == 403

    ok_header = client.get("/internal/metrics", headers={"X-Internal-Metrics-Token": "secret-token"})
    assert ok_header.status_code == 200
