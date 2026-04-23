# tests/test_notifications.py

import pytest
from unittest.mock import AsyncMock

# Test edilecek modül
from notifications import send_sms

pytestmark = pytest.mark.asyncio


async def test_send_sms_calls_twilio_client_correctly(mocker):
    """
    send_sms fonksiyonunun, arkaplandaki I/O fonksiyonunu
    doğru 'to' ve 'body' parametreleriyle çağırdığını test eder.
    """
    # ARRANGE (Hazırlık)
    # _send_sms_io fonksiyonu, Twilio ile konuşan gerçek I/O işlemidir.
    # Onu mock'layarak dış ağ çağrısını engelliyoruz.
    mock_io_call = mocker.patch(
        "notifications._send_sms_io",
        new_callable=AsyncMock,
        return_value={"success": True, "accepted": True, "campaign_id": "123"},
    )

    test_phone_number = "+905551234567"
    test_message_body = "Merhaba, bu bir test SMS'idir."

    # ACT (Eylem)
    # Test ettiğimiz asıl fonksiyonu çağırıyoruz
    await send_sms(to_number=test_phone_number, body=test_message_body)

    # ASSERT (Doğrulama)
    # Mock'ladığımız fonksiyonun çağrılıp çağrılmadığını kontrol et
    mock_io_call.assert_called_once()

    # Doğru parametrelerle çağrıldığından emin ol
    # call_args[0] -> pozisyonel argümanlar
    # call_args[1] -> keyword argümanlar
    call_args = mock_io_call.call_args.args
    assert call_args[0] == test_phone_number
    assert call_args[1] == test_message_body
