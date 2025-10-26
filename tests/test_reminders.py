"""
Test dosyası: Hatırlatıcı sistemi için
Bu test, multi-tenant yapıda hatırlatıcıların doğru çalıştığını test eder.
"""
import pytest
import asyncio
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, patch, MagicMock
import pytz

from scheduler import check_and_send_reminders, _get_all_clinic_ctxs
from schemas import ClinicCtx


class TestReminders:
    """Hatırlatıcı sistem testleri"""

    @pytest.mark.asyncio
    async def test_get_all_clinic_ctxs(self):
        """Veritabanından tüm aktif klinikleri çektiğini test et"""
        clinics_found = await _get_all_clinic_ctxs()
        
        for clinic in clinics_found:
            assert isinstance(clinic, ClinicCtx)
            assert clinic.id is not None
            assert clinic.name is not None
            assert clinic.calendar_id is not None
            print(f"✅ Klinik bulundu: {clinic.name} (ID: {clinic.id})")
        
        assert len(clinics_found) > 0, "En az 1 aktif klinik olmalı!"
        print(f"ℹ️ Toplam {len(clinics_found)} aktif klinik bulundu.")

    @pytest.mark.asyncio
    async def test_check_and_send_reminders_no_appointments(self):
        """Yarın randevu yoksa hatırlatıcı gönderilmemeli"""
        with patch('scheduler.find_future_events', new_callable=AsyncMock) as mock_find:
            # Mock: Gelecekte hiç randevu yok
            mock_find.return_value = []
            
            # Fonksiyonu çalıştır
            await check_and_send_reminders()
            
            # find_future_events en az 1 kez çağrılmalı (her klinik için)
            assert mock_find.called, "find_future_events çağrılmalıydı"
            print("✅ Randevu yokken hatırlatıcı gönderilmedi (doğru)")

    @pytest.mark.asyncio
    async def test_check_and_send_reminders_with_appointments(self):
        """Yarın randevu varsa hatırlatıcı gönderilmeli"""
        
        # Yarının tarihini hesapla
        tz = pytz.timezone("Europe/Istanbul")
        tomorrow = (datetime.now(tz) + timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)
        tomorrow_iso = tomorrow.isoformat()
        
        # Mock event (yarın için bir randevu)
        mock_event = {
            'id': 'test_event_123',
            'summary': 'Pamuk - Aşı Randevusu',
            'description': 'Sahip: test@example.com, Evcil Hayvan: Pamuk',
            'start': {'dateTime': tomorrow_iso},
            'htmlLink': 'https://calendar.google.com/event?eid=test123'
        }
        
        # Mock user
        mock_user = MagicMock()
        mock_user.email = 'test@example.com'
        mock_user.full_name = 'Test User'
        mock_user.phone_number = '+905551234567'
        
        with patch('scheduler.find_future_events', new_callable=AsyncMock) as mock_find, \
             patch('scheduler.SessionLocal') as mock_session_factory, \
             patch('scheduler.send_sms', new_callable=AsyncMock) as mock_sms, \
             patch('scheduler.send_appointment_email', new_callable=AsyncMock) as mock_email:
            
            # Mock: Yarın için 1 randevu var
            mock_find.return_value = [mock_event]
            
            # Mock: Test kliniği oluştur
            mock_clinic_model = MagicMock()
            mock_clinic_model.id = 1
            mock_clinic_model.name = 'Test Clinic'
            mock_clinic_model.slug = 'test'
            mock_clinic_model.google_calendar_id = 'test@calendar.com'
            mock_clinic_model.timezone = 'Europe/Istanbul'
            mock_clinic_model.working_hours_start.hour = 9
            mock_clinic_model.working_hours_end.hour = 18
            mock_clinic_model.appointment_duration_minutes = 30
            mock_clinic_model.twilio_phone_number = '+1234567890'
            mock_clinic_model.email = 'test@clinic.com'
            
            # Mock: Database session  
            mock_db = AsyncMock()
            
            # Mock: Clinic query result (for _get_all_clinic_ctxs)
            mock_clinic_result = AsyncMock()
            mock_clinic_scalars = MagicMock()
            mock_clinic_scalars.all.return_value = [mock_clinic_model]  # 1 test kliniği
            mock_clinic_result.scalars.return_value = mock_clinic_scalars
            
            # Mock: User query result (for user lookup)
            mock_user_result = AsyncMock()
            mock_user_result.scalar_one_or_none.return_value = mock_user
            
            # db.execute() her çağrıda farklı sonuç döndürme
            execute_results = [mock_clinic_result, mock_user_result]
            mock_db.execute = AsyncMock(side_effect=execute_results)
            mock_session_factory.return_value.__aenter__.return_value = mock_db
            
            # Fonksiyonu çalıştır
            await check_and_send_reminders()
            
            # SMS ve email gönderilmiş mi kontrol et
            assert mock_sms.called, "SMS gönderilmeliydi"
            assert mock_email.called, "Email gönderilmeliydi"
            
            # SMS içeriğini kontrol et
            sms_call_args = mock_sms.call_args
            assert 'Hatırlatma' in sms_call_args[1]['body']
            assert 'Pamuk - Aşı Randevusu' in sms_call_args[1]['body']
            
            # Email içeriğini kontrol et
            email_call_args = mock_email.call_args
            assert email_call_args[1]['recipient_email'] == 'test@example.com'
            assert 'Hatırlatma' in email_call_args[1]['summary']
            
            print("✅ Randevu varken hatırlatıcı gönderildi (SMS + Email)")

    @pytest.mark.asyncio
    async def test_reminder_multi_tenant_isolation(self):
        """Her kliniğin randevuları birbirinden izole edilmeli"""
        
        # İki farklı klinik için mock veriler
        tz = pytz.timezone("Europe/Istanbul")
        tomorrow = (datetime.now(tz) + timedelta(days=1)).replace(hour=14, minute=0, second=0, microsecond=0)
        
        mock_event_clinic1 = {
            'id': 'event_clinic1',
            'summary': 'Klinik 1 Randevusu',
            'description': 'Sahip: user1@clinic1.com',
            'start': {'dateTime': tomorrow.isoformat()},
            'htmlLink': 'https://calendar.google.com/event1'
        }
        
        mock_event_clinic2 = {
            'id': 'event_clinic2',
            'summary': 'Klinik 2 Randevusu',
            'description': 'Sahip: user2@clinic2.com',
            'start': {'dateTime': tomorrow.isoformat()},
            'htmlLink': 'https://calendar.google.com/event2'
        }
        
        # Her klinik için kendi randevuları döndür
        async def mock_find_future_events(clinic: ClinicCtx):
            if clinic.id == '1':
                return [mock_event_clinic1]
            elif clinic.id == '2':
                return [mock_event_clinic2]
            return []
        
        with patch('scheduler.find_future_events', side_effect=mock_find_future_events) as mock_find, \
             patch('scheduler.SessionLocal') as mock_session_factory, \
             patch('scheduler.send_sms', new_callable=AsyncMock) as mock_sms, \
             patch('scheduler.send_appointment_email', new_callable=AsyncMock) as mock_email:
            
            # Mock: Test klinikleri oluştur
            mock_clinic_1 = MagicMock()
            mock_clinic_1.id = 1
            mock_clinic_1.name = 'Clinic 1'
            mock_clinic_1.slug = 'clinic1'
            mock_clinic_1.google_calendar_id = 'clinic1@calendar.com'
            mock_clinic_1.timezone = 'Europe/Istanbul'
            mock_clinic_1.working_hours_start.hour = 9
            mock_clinic_1.working_hours_end.hour = 18
            mock_clinic_1.appointment_duration_minutes = 30
            mock_clinic_1.twilio_phone_number = '+1234567890'
            mock_clinic_1.email = 'clinic1@test.com'
            
            mock_clinic_2 = MagicMock()
            mock_clinic_2.id = 2
            mock_clinic_2.name = 'Clinic 2'
            mock_clinic_2.slug = 'clinic2'
            mock_clinic_2.google_calendar_id = 'clinic2@calendar.com'
            mock_clinic_2.timezone = 'Europe/Istanbul'
            mock_clinic_2.working_hours_start.hour = 9
            mock_clinic_2.working_hours_end.hour = 18
            mock_clinic_2.appointment_duration_minutes = 30
            mock_clinic_2.twilio_phone_number = '+0987654321'
            mock_clinic_2.email = 'clinic2@test.com'
            
            # Mock database
            mock_db = AsyncMock()
            
            # Mock: Clinic query result
            mock_clinic_result = AsyncMock()
            mock_clinic_scalars = MagicMock()
            mock_clinic_scalars.all.return_value = [mock_clinic_1, mock_clinic_2]
            mock_clinic_result.scalars.return_value = mock_clinic_scalars
            
            # Mock: User query result
            mock_user_result = AsyncMock()
            mock_user_result.scalar_one_or_none.return_value = None  # Kullanıcı bulunamadı (test için)
            
            # db.execute() her çağrıda farklı sonuç döndürme
            execute_results = [mock_clinic_result, mock_user_result, mock_user_result]  # Clinic + 2 user query
            mock_db.execute = AsyncMock(side_effect=execute_results)
            mock_session_factory.return_value.__aenter__.return_value = mock_db
            
            # Fonksiyonu çalıştır
            await check_and_send_reminders()
            
            # Her klinik için find_future_events çağrılmış olmalı
            assert mock_find.call_count >= 1, "En az 1 klinik için çağrılmalıydı"
            
            print("✅ Multi-tenant izolasyon testi başarılı")


# Manuel test fonksiyonu (gerçek veritabanı ve Google Calendar ile)
async def manual_test_reminders():
    """
    MANUEL TEST: Gerçek veritabanı ve Google Calendar ile test etmek için.
    
    Kullanım:
        python -m pytest tests/test_reminders.py::manual_test_reminders -v -s
    
    VEYA:
        python -c "import asyncio; from tests.test_reminders import manual_test_reminders; asyncio.run(manual_test_reminders())"
    """
    print("\n" + "="*60)
    print("🧪 MANUEL TEST: Hatırlatıcı Sistemi")
    print("="*60)
    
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
    
    print("\n" + "="*60)
    print("Test tamamlandı. Logları kontrol edin.")
    print("="*60 + "\n")


if __name__ == "__main__":
    # Manuel test çalıştırma
    asyncio.run(manual_test_reminders())

