import datetime as dt
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from context import clinic_context
from main import app
from schemas import ClinicCtx
from tools.pricing import query_price_beauty


client = TestClient(app)


class FakeAgent:
    def __init__(self, status: str, output: str):
        self.status = status
        self.output = output

    async def run(self, user_input, clinic, chat_history, long_term_memory, user_context=""):
        return {"output": self.output, "status": self.status}


def _clinic_model():
    return SimpleNamespace(
        id=1,
        slug="demo-clinic",
        name="Demo Clinic",
        phone_number="+908502425452",
        working_hours_start=dt.time(9, 0),
        working_hours_end=dt.time(18, 0),
        appointment_duration_minutes=30,
        timezone="Europe/Istanbul",
        google_calendar_id="demo@group.calendar.google.com",
        business_type="beauty",
        emergency_phone_number=None,
    )


def _payload(*, call_id: str, include_clinic_phone: bool = True, include_caller: bool = True):
    call = {"id": call_id, "customer": {}, "phoneNumber": {}}
    if include_caller:
        call["customer"]["name"] = "905301234567"
    if include_clinic_phone:
        call["phoneNumber"]["number"] = "+908502425452"

    return {
        "model": "gpt-4o",
        "stream": False,
        "messages": [{"role": "user", "content": "Merhaba"}],
        "call": call,
    }


@pytest.fixture(autouse=True)
def _patch_common(mocker):
    mocker.patch("api.routers.voice.cache_get_value", return_value=None)
    mocker.patch("api.routers.voice.cache_set_value", return_value=True)


@pytest.mark.asyncio
async def test_strict_mode_rejects_missing_clinic_phone(monkeypatch, mocker):
    from api.routers import voice as voice_router

    monkeypatch.setattr(voice_router.settings, "STRICT_TENANT_RESOLUTION", True)

    lookup = mocker.patch(
        "api.routers.voice.find_clinic_by_phone_number",
        new_callable=AsyncMock,
        return_value=_clinic_model(),
    )
    mocker.patch("api.routers.voice._get_agent", return_value=FakeAgent(status="continue", output="ok"))
    mocker.patch("api.routers.voice.find_user_by_phone", new_callable=AsyncMock, return_value=None)

    response = client.post(
        "/api/vapi/chat/completions",
        json=_payload(call_id="strict-missing-clinic", include_clinic_phone=False, include_caller=True),
    )

    assert response.status_code == 200
    data = response.json()
    assert data["choices"][0]["message"]["content"] == "Üzgünüm, salon bilgisi bulunamadı. Lütfen tekrar deneyin."
    assert lookup.await_count == 0


@pytest.mark.asyncio
async def test_non_strict_mode_keeps_clinic_phone_fallback(monkeypatch, mocker):
    from api.routers import voice as voice_router

    monkeypatch.setattr(voice_router.settings, "STRICT_TENANT_RESOLUTION", False)

    lookup = mocker.patch(
        "api.routers.voice.find_clinic_by_phone_number",
        new_callable=AsyncMock,
        return_value=_clinic_model(),
    )
    mocker.patch(
        "api.routers.voice._get_agent",
        return_value=FakeAgent(status="continue", output="Merhaba, yardımcı olabilirim."),
    )
    mocker.patch("api.routers.voice.find_user_by_phone", new_callable=AsyncMock, return_value=None)

    response = client.post(
        "/api/vapi/chat/completions",
        json=_payload(call_id="non-strict-missing-clinic", include_clinic_phone=False, include_caller=True),
    )

    assert response.status_code == 200
    data = response.json()
    assert data["choices"][0]["finish_reason"] == "stop"
    assert data["choices"][0]["message"]["content"] == "Merhaba, yardımcı olabilirim."
    assert lookup.await_count == 1
    assert lookup.await_args.args[1] == "+908502425452"


@pytest.mark.asyncio
async def test_strict_mode_missing_caller_phone_sets_none_and_skips_user_lookup(monkeypatch, mocker):
    from api.routers import voice as voice_router

    monkeypatch.setattr(voice_router.settings, "STRICT_TENANT_RESOLUTION", True)

    mocker.patch(
        "api.routers.voice.find_clinic_by_phone_number",
        new_callable=AsyncMock,
        return_value=_clinic_model(),
    )
    mocker.patch(
        "api.routers.voice._get_agent",
        return_value=FakeAgent(status="continue", output="Merhaba."),
    )
    user_lookup = mocker.patch("api.routers.voice.find_user_by_phone", new_callable=AsyncMock, return_value=None)

    response = client.post(
        "/api/vapi/chat/completions",
        json=_payload(call_id="strict-missing-caller", include_clinic_phone=True, include_caller=False),
    )

    assert response.status_code == 200
    data = response.json()
    assert data["choices"][0]["finish_reason"] == "stop"
    assert user_lookup.await_count == 0


class _DummySession:
    async def __aenter__(self):
        return AsyncMock()

    async def __aexit__(self, exc_type, exc, tb):
        return None


@pytest.mark.asyncio
async def test_query_price_beauty_uses_turkish_characters(mocker):
    mocker.patch("tools.pricing.database.SessionLocal", return_value=_DummySession())
    mocker.patch(
        "tools.pricing.database.get_all_service_names",
        new_callable=AsyncMock,
        return_value=["Sac Kesimi"],
    )
    mocker.patch(
        "tools.pricing.database.get_service_price_flat",
        new_callable=AsyncMock,
        return_value="250 TL",
    )

    token = clinic_context.set(
        ClinicCtx(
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
    )
    try:
        blank = await query_price_beauty.ainvoke({"user_query": "   "})
        price = await query_price_beauty.ainvoke({"user_query": "Sac kesimi ne kadar?"})
    finally:
        clinic_context.reset(token)

    assert "hakkında" in blank
    assert "anlayamadım" in blank
    assert "ücreti" in price
    assert "Türk Lirasıdır" in price
