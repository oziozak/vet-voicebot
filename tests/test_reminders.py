"""
Test dosyası: Hatırlatıcı sistemi için
Bu test, multi-tenant yapıda hatırlatıcıların doğru çalıştığını test eder.
"""
import asyncio
from datetime import datetime, time, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytz

from scheduler import _get_all_clinic_ctxs, check_and_send_reminders
from schemas import ClinicCtx


def _make_clinic_model(
    *,
    clinic_id: int,
    name: str,
    slug: str,
    timezone_name: str = "Europe/Istanbul",
) -> SimpleNamespace:
    return SimpleNamespace(
        id=clinic_id,
        name=name,
        slug=slug,
        google_calendar_id=f"{slug}@calendar.com",
        timezone=timezone_name,
        working_hours_start=time(9, 0),
        working_hours_end=time(18, 0),
        appointment_duration_minutes=30,
        phone_number="+905551112233",
        email=f"{slug}@clinic.com",
        business_type="vet",
    )


def _make_clinic_ctx(*, clinic_id: str, name: str, slug: str, timezone_name: str = "Europe/Istanbul") -> ClinicCtx:
    return ClinicCtx(
        id=clinic_id,
        name=name,
        slug=slug,
        calendar_id=f"{slug}@calendar.com",
        timezone=timezone_name,
        working_hours_start=9,
        working_hours_end=18,
        appointment_duration_minutes=30,
        phone_number="+905551112233",
        email=f"{slug}@clinic.com",
        business_type="vet",
    )


class TestReminders:
    """Hatırlatıcı sistem testleri"""

    @pytest.mark.asyncio
    async def test_get_all_clinic_ctxs_maps_rows_without_live_db(self):
        """_get_all_clinic_ctxs veritabanı yerine mock SessionLocal ile test edilir."""
        clinic_model = _make_clinic_model(clinic_id=1, name="Test Clinic", slug="test-clinic")

        mock_result = MagicMock()
        mock_scalars = MagicMock()
        mock_scalars.all.return_value = [clinic_model]
        mock_result.scalars.return_value = mock_scalars

        mock_db = AsyncMock()
        mock_db.execute = AsyncMock(return_value=mock_result)

        with patch("scheduler.SessionLocal") as mock_session_factory:
            mock_session_factory.return_value.__aenter__.return_value = mock_db
            clinics_found = await _get_all_clinic_ctxs()

        assert len(clinics_found) == 1
        clinic = clinics_found[0]
        assert isinstance(clinic, ClinicCtx)
        assert clinic.id == "1"
        assert clinic.name == "Test Clinic"
        assert clinic.slug == "test-clinic"
        assert clinic.calendar_id == "test-clinic@calendar.com"
        assert clinic.timezone == "Europe/Istanbul"

    @pytest.mark.asyncio
    async def test_check_and_send_reminders_no_appointments(self):
        """Yarın randevu yoksa DB user lookup ve bildirim çağrıları çalışmamalı."""
        clinic = _make_clinic_ctx(clinic_id="1", name="Test Clinic", slug="test-clinic")

        with patch("scheduler._get_all_clinic_ctxs", new_callable=AsyncMock, return_value=[clinic]) as mock_get_clinics, \
             patch("scheduler.find_future_events", new_callable=AsyncMock, return_value=[]) as mock_find, \
             patch("scheduler.SessionLocal") as mock_session_factory:
            await check_and_send_reminders()

        mock_get_clinics.assert_awaited_once()
        mock_find.assert_awaited_once_with(clinic=clinic)
        mock_session_factory.assert_not_called()

    @pytest.mark.asyncio
    async def test_check_and_send_reminders_with_appointments(self):
        """Yarın randevu varsa SMS ve email gönderim akışı tetiklenmeli."""
        clinic = _make_clinic_ctx(clinic_id="1", name="Test Clinic", slug="test-clinic")
        tz = pytz.timezone(clinic.timezone)
        tomorrow = (datetime.now(tz) + timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)

        mock_event = {
            "id": "test_event_123",
            "summary": "Pamuk - Aşı Randevusu",
            "description": "Sahip: test@example.com, Evcil Hayvan: Pamuk",
            "start": {"dateTime": tomorrow.isoformat()},
            "htmlLink": "https://calendar.google.com/event?eid=test123",
        }

        mock_user = SimpleNamespace(
            email="test@example.com",
            full_name="Test User",
            phone_number="+905551234567",
        )
        mock_user_result = MagicMock()
        mock_user_result.scalar_one_or_none.return_value = mock_user

        mock_db = AsyncMock()
        mock_db.execute = AsyncMock(return_value=mock_user_result)

        with patch("scheduler._get_all_clinic_ctxs", new_callable=AsyncMock, return_value=[clinic]), \
             patch("scheduler.find_future_events", new_callable=AsyncMock, return_value=[mock_event]), \
             patch("scheduler.SessionLocal") as mock_session_factory, \
             patch("scheduler.send_sms", new_callable=AsyncMock) as mock_sms, \
             patch("scheduler.send_appointment_email", new_callable=AsyncMock) as mock_email:
            mock_session_factory.return_value.__aenter__.return_value = mock_db
            await check_and_send_reminders()

        assert mock_db.execute.await_count == 1
        mock_sms.assert_awaited_once()
        mock_email.assert_awaited_once()
        assert "Hatırlatma" in mock_sms.call_args.kwargs["body"]
        assert "Pamuk - Aşı Randevusu" in mock_sms.call_args.kwargs["body"]
        assert mock_email.call_args.kwargs["recipient_email"] == "test@example.com"
        assert "Hatırlatma" in mock_email.call_args.kwargs["summary"]

    @pytest.mark.asyncio
    async def test_reminder_multi_tenant_isolation(self):
        """Her klinik için event fetch ayrı çağrılmalı ve user lookup klinik bazlı yürümeli."""
        clinic_1 = _make_clinic_ctx(clinic_id="1", name="Clinic 1", slug="clinic1")
        clinic_2 = _make_clinic_ctx(clinic_id="2", name="Clinic 2", slug="clinic2")

        tz = pytz.timezone("Europe/Istanbul")
        tomorrow = (datetime.now(tz) + timedelta(days=1)).replace(hour=14, minute=0, second=0, microsecond=0)

        mock_event_clinic1 = {
            "id": "event_clinic1",
            "summary": "Klinik 1 Randevusu",
            "description": "Sahip: user1@clinic1.com",
            "start": {"dateTime": tomorrow.isoformat()},
            "htmlLink": "https://calendar.google.com/event1",
        }
        mock_event_clinic2 = {
            "id": "event_clinic2",
            "summary": "Klinik 2 Randevusu",
            "description": "Sahip: user2@clinic2.com",
            "start": {"dateTime": tomorrow.isoformat()},
            "htmlLink": "https://calendar.google.com/event2",
        }

        async def mock_find_future_events(*, clinic: ClinicCtx):
            if clinic.id == "1":
                return [mock_event_clinic1]
            if clinic.id == "2":
                return [mock_event_clinic2]
            return []

        mock_user_result = MagicMock()
        mock_user_result.scalar_one_or_none.return_value = None
        mock_db = AsyncMock()
        mock_db.execute = AsyncMock(return_value=mock_user_result)

        with patch("scheduler._get_all_clinic_ctxs", new_callable=AsyncMock, return_value=[clinic_1, clinic_2]), \
             patch("scheduler.find_future_events", new_callable=AsyncMock) as mock_find, \
             patch("scheduler.SessionLocal") as mock_session_factory, \
             patch("scheduler.send_sms", new_callable=AsyncMock) as mock_sms, \
             patch("scheduler.send_appointment_email", new_callable=AsyncMock) as mock_email:
            mock_find.side_effect = mock_find_future_events
            mock_session_factory.return_value.__aenter__.return_value = mock_db
            await check_and_send_reminders()

        assert mock_find.await_count == 2
        assert mock_db.execute.await_count == 2
        mock_sms.assert_not_called()
        mock_email.assert_not_called()


# Manuel test fonksiyonu (gerçek veritabanı ve Google Calendar ile)
async def manual_test_reminders():
    """
    MANUEL TEST: Gerçek veritabanı ve Google Calendar ile test etmek için.

    Kullanım:
        python -m pytest tests/test_reminders.py::manual_test_reminders -v -s

    VEYA:
        python -c "import asyncio; from tests.test_reminders import manual_test_reminders; asyncio.run(manual_test_reminders())"
    """
    print("\n" + "=" * 60)
    print("🧪 MANUEL TEST: Hatırlatıcı Sistemi")
    print("=" * 60)

    print("\n1️⃣ Veritabanından klinikleri çekiliyor...")
    clinics_found = await _get_all_clinic_ctxs()

    for clinic in clinics_found:
        print(f"   ✅ {clinic.name} (ID: {clinic.id})")

    if not clinics_found:
        print("   ❌ Hiç aktif klinik bulunamadı!")
        return

    print(f"\n   ℹ️ Toplam {len(clinics_found)} aktif klinik bulundu.")

    print("\n2️⃣ Hatırlatıcı fonksiyonu çalıştırılıyor...")
    print("   (Yarın için randevu varsa SMS ve email gönderecek)")

    try:
        await check_and_send_reminders()
        print("\n   ✅ Hatırlatıcı fonksiyonu başarıyla tamamlandı!")
    except Exception as e:
        print(f"\n   ❌ Hata oluştu: {e}")
        import traceback
        traceback.print_exc()

    print("\n" + "=" * 60)
    print("Test tamamlandı. Logları kontrol edin.")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    # Manuel test çalıştırma
    asyncio.run(manual_test_reminders())
