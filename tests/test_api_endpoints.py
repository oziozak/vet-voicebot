# tests/test_api_endpoints.py

import pytest
from database import Clinic
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock
# Test edilecek ana uygulama objesi
from main import app

# Test istemcisini oluştur
client = TestClient(app)

class FakeAgent:
    async def run(self, user_input, clinic, chat_history, long_term_memory, user_context=""):
        return {"output": "Sizi acil hatta aktarıyorum.", "status": "emergency"}


@pytest.fixture(autouse=True)
def override_dependencies(mocker):
    """API testleri için bağımlılıkları mock'lar (Redis/agent gibi dış bağımlılıklar)."""
    # Voice endpoints should not require a running Redis during tests.
    _redis = {}
    mocker.patch("api.routers.voice.cache_get_value", side_effect=lambda call_sid, key: _redis.get((call_sid, key)))
    mocker.patch(
        "api.routers.voice.cache_set_value",
        side_effect=lambda call_sid, key, value: _redis.__setitem__((call_sid, key), value),
    )
    # Avoid user personalization DB lookup in /voice tests unless explicitly set up
    mocker.patch("api.routers.voice.find_user_by_phone", new_callable=AsyncMock, return_value=None)


def test_voice_webhook_returns_correct_twiml_for_new_caller(mocker):
    """
    /voice endpoint'inin yeni bir arayan için doğru TwiML yanıtı döndürdüğünü test eder.
    """
    # ARRANGE (Hazırlık)
    # Klinik DB'den bulunamazsa default clinic fallback kullanılır; bunu zorlayalım.
    mocker.patch("api.routers.voice.find_clinic_by_twilio_number", new_callable=AsyncMock, return_value=None)

    # Twilio'nun göndereceği form verisini taklit ediyoruz
    twilio_form_data = {
        "From": "+905557654321",
        "To": "+905551112233",
        "CallSid": "CA1234567890"
    }

    # ACT (Eylem)
    response = client.post("/voice", data=twilio_form_data)

    # ASSERT (Doğrulama)
    assert response.status_code == 200
    assert response.headers['content-type'] == 'application/xml'

    # Dönen XML içinde beklediğimiz komutlar var mı?
    response_text = response.text
    assert "<Response>" in response_text
    assert "<Gather" in response_text
    assert 'input="speech"' in response_text
    assert "<Say" in response_text
    # Varsayılan karşılama mesajını kontrol et
    assert "kliniğine hoş geldiniz" in response_text


@pytest.mark.asyncio
async def test_handle_speech_stage2_emergency_transfer(mocker, db_session):
    """
    Agent "emergency" durumu döndürdüğünde, /handle-speech-stage2 endpoint'inin
    doğru <Dial> TwiML komutunu ürettiğini test eder.
    """
    # ARRANGE (Hazırlık)
    # 1. Test veritabanına acil durum numarası olan sahte bir klinik ekle
    emergency_number = "+905559876543"
    clinic = Clinic(id=1,  slug="acil-test-klinigi",name="Acil Test Kliniği", emergency_phone_number=emergency_number, google_calendar_id="test",
                    twilio_phone_number="+1", timezone="UTC")
    db_session.add(clinic)
    await db_session.commit()

    # agent.run'ın acil durum tespit ettiğini simüle et
    mocker.patch(
        "api.routers.voice.agent.run",
        new_callable=AsyncMock,
        return_value={"status": "emergency", "output": "Sizi acil durumlar için hekimimize aktarıyorum."},
    )

    # Diğer yardımcıları mock'la
    mocker.patch('api.routers.voice.cache_get_speech', return_value="köpeğim kaza geçirdi acil yardım")
    # Patch Redis helpers (new per-session chat history)
    _redis = {}
    mocker.patch("api.routers.voice.cache_get_value", side_effect=lambda call_sid, key: _redis.get((call_sid, key)))
    mocker.patch(
        "api.routers.voice.cache_set_value",
        side_effect=lambda call_sid, key, value: _redis.__setitem__((call_sid, key), value),
    )
    mocker.patch('api.routers.voice._normalize_caller_phone', return_value="+905551112233")

    # ACT (Eylem)
    # Endpoint'e sahte bir istek gönder
    response = client.post("/handle-speech-stage2?call_sid=test&clinic_id=1")

    # ASSERT (Doğrulama)
    assert response.status_code == 200
    assert response.headers['content-type'] == 'application/xml'

    response_text = response.text

    # Yanıtın <Dial> komutunu ve doğru numarayı içerdiğini doğrula
    assert "<Dial>" in response_text
    assert emergency_number in response_text

    # Yanıtın normal akıştaki <Gather> komutunu içermediğini doğrula
    assert "<Gather" not in response_text

    # Doğru anonsun yapıldığını doğrula
    assert "Sizi acil durumlar için hekimimize aktarıyorum" in response_text


@pytest.mark.asyncio
async def test_emergency_dials(mocker, db_session):
    # ARRANGE
    # 1. Mock the agent
    mocker.patch("api.routers.voice.agent", FakeAgent())

    # 2. Create a clinic with an emergency number in the test database
    emergency_number = "+905551234567"
    clinic = Clinic(
        id=99,
        slug="acil-test",
        name="Acil Test Kliniği",
        emergency_phone_number=emergency_number,
        google_calendar_id="test@cal.com",
        twilio_phone_number="+15005550006",
        timezone="UTC"
    )
    db_session.add(clinic)
    await db_session.commit()

    # 3. Mock the dependency to ensure our test uses the clinic we just created
    from schemas import ClinicCtx
    mock_clinic_ctx = ClinicCtx(id="99", name="Test Clinic", calendar_id="test@cal.com", timezone="UTC", working_hours_start=9,
                                working_hours_end=18, appointment_duration_minutes=30)
    mocker.patch('api.routers.voice.get_clinic_ctx_from_request', return_value=mock_clinic_ctx)

    # ACT
    client = TestClient(app)
    # Pass a dummy clinic_id; the mock will ensure the correct context is used
    resp = client.post("/handle-speech-stage2?clinic_id=99", json={"SpeechResult": "kanama var"})

    # ASSERT
    assert resp.status_code == 200
    xml = resp.text
    assert "<Dial>" in xml or "<Sip>" in xml
    assert emergency_number in xml  # Verify the correct number is being dialed