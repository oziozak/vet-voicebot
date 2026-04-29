import datetime as dt
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from main import app


client = TestClient(app)


class FakeAgent:
    def __init__(self, status: str, output: str):
        self.status = status
        self.output = output
        self.calls = []

    async def run(self, user_input, clinic, chat_history, long_term_memory, user_context=""):
        self.calls.append(
            {
                "user_input": user_input,
                "chat_history": chat_history,
                "long_term_memory": long_term_memory,
                "user_context": user_context,
            }
        )
        return {"output": self.output, "status": self.status}


def build_clinic_model(
    *,
    business_type: str = "vet",
    emergency_phone: str | None = "+905551234567",
    phone_number: str = "+908502425452",
):
    return SimpleNamespace(
        id=1,
        slug="demo-clinic",
        name="Demo Clinic",
        phone_number=phone_number,
        working_hours_start=dt.time(9, 0),
        working_hours_end=dt.time(18, 0),
        appointment_duration_minutes=30,
        timezone="Europe/Istanbul",
        google_calendar_id="demo@group.calendar.google.com",
        business_type=business_type,
        emergency_phone_number=emergency_phone,
    )


def build_payload(*, call_id: str, user_text: str = "Merhaba"):
    return {
        "model": "gpt-4o",
        "stream": False,
        "messages": [{"role": "user", "content": user_text}],
        "call": {
            "id": call_id,
            "customer": {"name": "905301234567"},
            "phoneNumber": {"number": "+908502425452"},
        },
    }


def test_vapi_confirmation_only_detection_for_overlapping_requests():
    from api.routers import voice as voice_router

    assert voice_router._is_confirmation_only_input("Evet, doğru. Onaylıyorum.")
    assert voice_router._is_confirmation_only_input("Tamam.")
    assert not voice_router._is_confirmation_only_input("Hayır, 17:00 olsun.")
    assert not voice_router._is_confirmation_only_input("Fatma Şahin için onaylıyorum.")


@pytest.fixture(autouse=True)
def override_dependencies(mocker):
    """Mock external side-effects for API endpoint tests."""
    mocker.patch("api.routers.voice.find_user_by_phone", new_callable=AsyncMock, return_value=None)
    _redis = {}
    mocker.patch("api.routers.voice.cache_get_value", side_effect=lambda call_sid, key: _redis.get((call_sid, key)))
    mocker.patch(
        "api.routers.voice.cache_set_value",
        side_effect=lambda call_sid, key, value: _redis.__setitem__((call_sid, key), value),
    )


def test_vapi_chat_completions_returns_normal_message(mocker):
    mocker.patch(
        "api.routers.voice.find_clinic_by_phone_number",
        new_callable=AsyncMock,
        return_value=build_clinic_model(business_type="vet"),
    )
    mocker.patch("api.routers.voice._get_agent", return_value=FakeAgent(status="continue", output="Merhaba, nasıl yardımcı olabilirim?"))

    response = client.post("/api/vapi/chat/completions", json=build_payload(call_id="call-normal"))

    assert response.status_code == 200
    data = response.json()
    assert data["choices"][0]["finish_reason"] == "stop"
    assert data["choices"][0]["message"]["content"] == "Merhaba, nasıl yardımcı olabilirim?"


def test_vapi_chat_completions_returns_transfer_tool_call_for_vet_emergency(mocker):
    emergency_phone = "+905559876543"
    mocker.patch(
        "api.routers.voice.find_clinic_by_phone_number",
        new_callable=AsyncMock,
        return_value=build_clinic_model(business_type="vet", emergency_phone=emergency_phone),
    )
    mocker.patch(
        "api.routers.voice._get_agent",
        return_value=FakeAgent(status="emergency", output="Sizi hemen veteriner hekime bağlıyorum."),
    )

    response = client.post("/api/vapi/chat/completions", json=build_payload(call_id="call-vet-emergency", user_text="Acil durum"))

    assert response.status_code == 200
    data = response.json()
    assert data["choices"][0]["finish_reason"] == "tool_calls"

    tool_call = data["choices"][0]["message"]["tool_calls"][0]
    assert tool_call["function"]["name"] == "transferCall"

    args = json.loads(tool_call["function"]["arguments"])
    assert args["destination"]["type"] == "number"
    assert args["destination"]["number"] == emergency_phone


def test_vapi_chat_completions_suppresses_emergency_transfer_for_beauty(mocker):
    mocker.patch(
        "api.routers.voice.find_clinic_by_phone_number",
        new_callable=AsyncMock,
        return_value=build_clinic_model(business_type="beauty", emergency_phone="+905551234567"),
    )
    mocker.patch(
        "api.routers.voice._get_agent",
        return_value=FakeAgent(status="emergency", output="Numaranızı aldım, en kısa sürede dönüş yapılacak."),
    )

    response = client.post("/api/vapi/chat/completions", json=build_payload(call_id="call-beauty-emergency", user_text="Acil"))

    assert response.status_code == 200
    data = response.json()
    assert data["choices"][0]["finish_reason"] == "stop"
    assert "tool_calls" not in data["choices"][0]["message"]
    assert "dönüş" in data["choices"][0]["message"]["content"]


def test_vapi_chat_completions_blocks_university_when_feature_flag_disabled(mocker, monkeypatch):
    from api.routers import voice as voice_router

    monkeypatch.setattr(voice_router.settings, "UNIVERSITY_FLOW_ENABLED", False)
    mocker.patch(
        "api.routers.voice.find_clinic_by_phone_number",
        new_callable=AsyncMock,
        return_value=build_clinic_model(business_type="university_vet", emergency_phone="+905551234567"),
    )
    get_agent = mocker.patch("api.routers.voice._get_agent")

    response = client.post("/api/vapi/chat/completions", json=build_payload(call_id="call-university-flag-off"))

    assert response.status_code == 200
    data = response.json()
    assert data["choices"][0]["finish_reason"] == "stop"
    assert "Üniversite randevu hattı" in data["choices"][0]["message"]["content"]
    get_agent.assert_not_called()


def test_vapi_chat_completions_flattens_structured_message_content(mocker):
    agent = FakeAgent(status="continue", output="Tamam.")
    mocker.patch(
        "api.routers.voice.find_clinic_by_phone_number",
        new_callable=AsyncMock,
        return_value=build_clinic_model(business_type="vet"),
    )
    mocker.patch("api.routers.voice._get_agent", return_value=agent)

    payload = build_payload(call_id="call-structured")
    payload["messages"] = [
        {"role": "user", "content": [{"type": "text", "text": "Merhaba"}]},
        {"role": "assistant", "content": [{"type": "text", "text": "Size nasıl yardımcı olabilirim?"}]},
        {"role": "user", "content": [{"type": "text", "text": "Yarın için randevu istiyorum"}]},
    ]

    response = client.post("/api/vapi/chat/completions", json=payload)

    assert response.status_code == 200
    assert agent.calls[0]["user_input"] == "Yarın için randevu istiyorum"
    assert len(agent.calls[0]["chat_history"]) == 2
    assert agent.calls[0]["chat_history"][0].content == "Merhaba"
    assert agent.calls[0]["chat_history"][1].content == "Size nasıl yardımcı olabilirim?"


def test_vapi_chat_completions_resolves_clinic_from_phone_number_id_map(mocker, monkeypatch):
    from api.routers import voice as voice_router

    monkeypatch.setattr(voice_router.settings, "UNIVERSITY_FLOW_ENABLED", True)
    monkeypatch.setenv("VAPI_PHONE_NUMBER_ID_MAP", "pn_university=+902121234567")
    agent = FakeAgent(status="continue", output="Üniversite hattına hoş geldiniz.")
    lookup = mocker.patch(
        "api.routers.voice.find_clinic_by_phone_number",
        new_callable=AsyncMock,
        return_value=build_clinic_model(
            business_type="university_vet",
            phone_number="+902121234567",
        ),
    )
    mocker.patch("api.routers.voice._get_agent", return_value=agent)

    payload = build_payload(call_id="call-phone-number-id")
    payload["call"].pop("phoneNumber")
    payload["call"]["phoneNumberId"] = "pn_university"

    response = client.post("/api/vapi/chat/completions", json=payload)

    assert response.status_code == 200
    assert lookup.await_args.args[1] == "+902121234567"
    data = response.json()
    assert data["choices"][0]["message"]["content"] == "Üniversite hattına hoş geldiniz."


def test_vapi_chat_completions_reuses_cached_result_for_exact_duplicate(mocker):
    agent = FakeAgent(status="continue", output="Tek cevap.")
    mocker.patch(
        "api.routers.voice.find_clinic_by_phone_number",
        new_callable=AsyncMock,
        return_value=build_clinic_model(business_type="vet"),
    )
    mocker.patch("api.routers.voice._get_agent", return_value=agent)
    payload = build_payload(call_id="call-duplicate")

    first = client.post("/api/vapi/chat/completions", json=payload)
    second = client.post("/api/vapi/chat/completions", json=payload)

    assert first.status_code == 200
    assert second.status_code == 200
    assert len(agent.calls) == 1
    assert second.json()["choices"][0]["message"]["content"] == "Tek cevap."
