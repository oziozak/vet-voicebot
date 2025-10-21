# tests/test_google_calendar_client.py

import pytest
from unittest.mock import AsyncMock, MagicMock
from schemas import ClinicCtx

# Test edilecek modül
from services import google_calendar_client as client

# Testleri asenkron çalıştırmak için
pytestmark = pytest.mark.asyncio


@pytest.fixture
def clinic_context() -> ClinicCtx:
    """Testler için standart bir klinik bağlamı objesi oluşturur."""
    return ClinicCtx(
        id="test_clinic",
        name="Test Clinic",
        calendar_id="test@example.com",
        timezone="Europe/Istanbul",
        working_hours_start=9,
        working_hours_end=18,
        appointment_duration_minutes=30,
        slot_minutes=30
    )


@pytest.fixture(autouse=True)
def mock_dependencies(mocker):
    """Bu modülün dış bağımlılıklarını mock'lar."""
    mocker.patch('services.google_calendar_client._get_event_async', new_callable=AsyncMock)
    mocker.patch('services.google_calendar_client._delete_event_async', new_callable=AsyncMock)
    mocker.patch('services.google_calendar_client._patch_event_async', new_callable=AsyncMock)
    mocker.patch('services.google_calendar_client.sms_to_owner', new_callable=AsyncMock)


async def test_delete_calendar_event_sends_sms_on_success(clinic_context):
    """
    Bir randevu başarıyla silindiğinde, sahibine bilgilendirme SMS'i
    gönderilmeye çalışıldığını test eder.
    """
    # ARRANGE (Hazırlık)
    # Silinecek olan etkinliğin sahte verisini hazırla
    fake_event = {
        "summary": "Misket - Aşı",
        "description": "Sahip: Test Kullanıcısı (test@example.com)",
        "start": {"dateTime": "2025-09-10T11:00:00+03:00"}
    }
    client._get_event_async.return_value = fake_event

    # ACT (Eylem)
    result = await client.delete_calendar_event(clinic_context, "event_123")

    # ASSERT (Doğrulama)
    assert result is True
    # Google API'den get ve delete fonksiyonlarının çağrıldığından emin ol
    client._get_event_async.assert_called_once_with(calendar_id=clinic_context.calendar_id, event_id="event_123")
    client._delete_event_async.assert_called_once_with(calendar_id=clinic_context.calendar_id, event_id="event_123")

    # SMS gönderme fonksiyonunun doğru parametrelerle çağrıldığından emin ol
    client.sms_to_owner.assert_called_once()
    call_args = client.sms_to_owner.call_args.args
    assert call_args[0] == "test@example.com"  # Doğru e-posta
    assert "iptal edilmiştir" in call_args[1]  # Doğru SMS içeriği


async def test_update_calendar_event_sends_sms_on_success(clinic_context):
    """
    Bir randevu başarıyla güncellendiğinde, sahibine bilgilendirme SMS'i
    gönderilmeye çalışıldığını test eder.
    """
    # ARRANGE
    # Güncellenecek olan etkinliğin eski halinin sahte verisi
    old_event = {
        "summary": "Misket - Aşı",
        "description": "Sahip: Test Kullanıcısı (test@example.com)",
        "start": {"dateTime": "2025-09-10T11:00:00+03:00"}
    }
    # Güncelleme sonrası dönecek olan sahte veri
    updated_event = {
        "htmlLink": "http://new-link"
    }
    client._get_event_async.return_value = old_event
    client._patch_event_async.return_value = updated_event

    from datetime import datetime, timezone
    new_start = datetime(2025, 9, 11, 14, 0, tzinfo=timezone.utc)
    new_end = datetime(2025, 9, 11, 14, 30, tzinfo=timezone.utc)

    # ACT
    result = await client.update_calendar_event(clinic_context, "event_123", new_start, new_end)

    # ASSERT
    assert result == updated_event
    client._patch_event_async.assert_called_once()

    # SMS gönderme fonksiyonunun çağrıldığından emin ol
    client.sms_to_owner.assert_called_once()
    call_args = client.sms_to_owner.call_args.args
    assert call_args[0] == "test@example.com"
    assert "tarihine güncellenmiştir" in call_args[1]