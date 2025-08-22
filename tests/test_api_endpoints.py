# tests/test_api_endpoints.py

import pytest
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock

# Test edilecek ana uygulama objesi
from app import app

# Test istemcisini oluştur
client = TestClient(app)


@pytest.fixture(autouse=True)
def override_dependencies(mocker):
    """API testleri için bağımlılıkları (DB, Twilio doğrulaması vb.) mock'lar."""
    mocker.patch('app.verify_twilio')  # Twilio imza doğrulamasını devre dışı bırak
    mocker.patch('app.find_user_by_phone', new_callable=AsyncMock, return_value=None)
    mocker.patch('app.get_clinic_ctx_from_request', new_callable=AsyncMock)


def test_voice_webhook_returns_correct_twiml_for_new_caller(mocker):
    """
    /voice endpoint'inin yeni bir arayan için doğru TwiML yanıtı döndürdüğünü test eder.
    """
    # ARRANGE (Hazırlık)
    # get_clinic_ctx_from_request'in ne döndüreceğini belirliyoruz
    from appointment_service import ClinicCtx
    mock_clinic = ClinicCtx(id="default", calendar_id="test", timezone="UTC", working_hours_start=9,
                            working_hours_end=18)
    mocker.patch('app.get_clinic_ctx_from_request', return_value=mock_clinic)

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