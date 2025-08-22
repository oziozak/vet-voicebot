# tests/test_appointment_tools.py

import pytest
from unittest.mock import MagicMock, AsyncMock
from typing import Optional
import uuid

# Test edilecek modüller ve sınıflar
from tools import appointments as appointment_tools
from database import User, Pet
import appointment_service as svc

# Pytest'i asenkron testler için yapılandır
pytestmark = pytest.mark.asyncio


# --- Test Kurulumu (Fixtures) ---

@pytest.fixture
def mock_db_session():
    """Veritabanı oturumunu taklit eder."""
    yield


@pytest.fixture(autouse=True)
def mock_external_services(mocker):
    # async with bloğunu destekleyen bir mock session oluştur
    mock_session = MagicMock()
    mock_session.__aenter__.return_value = AsyncMock()  # db objesi
    mock_session.__aexit__.return_value = AsyncMock()

    # SessionLocal çağrıldığında bu özel mock'u döndür
    mock_session_local_factory = mocker.patch('tools.appointments.database.SessionLocal')
    mock_session_local_factory.return_value = mock_session
    # --- DÜZELTME SONU ---

    """Tüm testlerde veritabanı ve servis katmanını otomatik olarak mock'lar."""
    mocker.patch('tools.appointments.svc.handle_appointment_request', new_callable=AsyncMock)
    mocker.patch('tools.appointments.svc.find_future_events', new_callable=AsyncMock)
    mocker.patch('tools.appointments.svc.delete_calendar_event', new_callable=AsyncMock)
    mocker.patch('tools.appointments.svc.update_calendar_event', new_callable=AsyncMock)
    mocker.patch('tools.appointments.svc.check_availability', new_callable=AsyncMock)
    mocker.patch('tools.appointments.database.find_or_create_user', new_callable=AsyncMock)
    mocker.patch('tools.appointments.database.find_or_create_pet', new_callable=AsyncMock)
    mocker.patch('tools.appointments.database.find_user_by_name', new_callable=AsyncMock)
    mocker.patch('tools.appointments.database.find_user_by_phone', new_callable=AsyncMock)


# --- Test Senaryoları ---

class TestCreateAppointmentTool:
    """create_appointment aracının test senaryoları."""

    async def test_success_with_email(self, mocker):
        """E-posta verildiğinde randevunun başarıyla oluşturulması senaryosu."""
        # ARRANGE (Hazırlık)
        fake_user = User(id=uuid.uuid4(), email="test@example.com", full_name="Test User")
        fake_pet = Pet(id=1, user_id=fake_user.id, pet_name="Misket")

        mocker.patch('tools.appointments.database.find_or_create_user', return_value=fake_user)
        mocker.patch('tools.appointments.database.find_or_create_pet', return_value=fake_pet)
        mocker.patch('tools.appointments.svc.handle_appointment_request', return_value={"status": "success"})

        # ACT (Eylem)
        result = await appointment_tools.create_appointment.ainvoke({
            "appointment_date": "2025-10-20",
            "appointment_time": "14:00",
            "pet_name": "Misket",
            "service": "Aşı",
            "owner_email": "test@example.com",
            "owner_name": "Test User"
        })

        # ASSERT (Doğrulama)
        assert "Randevu başarıyla oluşturuldu" in result
        svc.handle_appointment_request.assert_called_once()
        call_args = svc.handle_appointment_request.call_args.kwargs
        assert call_args['details']['owner_email'] == "test@example.com"

    async def test_user_not_found_with_name(self, mocker):
        """İsimle arandığında kullanıcı bulunamaması senaryosu."""
        # ARRANGE
        mocker.patch('tools.appointments.database.find_user_by_name', return_value=[])

        # ACT
        result = await appointment_tools.create_appointment.ainvoke({
            "appointment_date": "2025-10-20",
            "appointment_time": "14:00",
            "pet_name": "Misket",
            "service": "Aşı",
            "owner_name": "Varolmayan Kullanıcı"
        })
        # ASSERT
        assert "Kayıtlı kullanıcı bulunamadı" in result

    async def test_multiple_users_found_with_same_name(self, mocker):
        """Aynı isimde birden fazla kullanıcı bulunması senaryosu."""
        # ARRANGE
        user1 = User(full_name="Ali Veli")
        user2 = User(full_name="Ali Veli")
        mocker.patch('tools.appointments.database.find_user_by_name', return_value=[user1, user2])

        # ACT
        # DÜZELTME: .ainvoke() eklendi ve sözlük syntax'ı düzeltildi (= yerine :).
        result = await appointment_tools.create_appointment.ainvoke({
            "appointment_date": "2025-10-20",
            "appointment_time": "14:00",
            "pet_name": "Misket",
            "service": "Aşı",
            "owner_name": "Ali Veli"
        })

        # ASSERT
        assert "Aynı isimde birden fazla kullanıcı var" in result

    async def test_suggestion_when_slot_is_full(self, mocker):
        """İstenen saatin dolu olması ve sistemin alternatif önermesi senaryosu."""
        # ARRANGE
        fake_user = User(id=uuid.uuid4(), email="test@example.com", full_name="Test User")
        mocker.patch('tools.appointments.database.find_or_create_user', return_value=fake_user)
        mocker.patch('tools.appointments.database.find_or_create_pet', return_value=Pet(id=1))

        suggestion_slot = {"start": "2025-10-20T15:00:00+03:00"}
        mocker.patch('tools.appointments.svc.handle_appointment_request',
                     return_value={"status": "suggestion", "suggested_slot": suggestion_slot})

        # ACT
        # DÜZELTME: Sözlük syntax'ı düzeltildi (anahtarlar tırnak içine alındı ve = yerine : kullanıldı).
        result = await appointment_tools.create_appointment.ainvoke({
            "appointment_date": "2025-10-20",
            "appointment_time": "14:00",
            "pet_name": "Misket",
            "service": "Aşı",
            "owner_email": "test@example.com"
        })

        # ASSERT
        assert "Belirttiğiniz saat dolu." in result
        assert "20 Ekim Pazartesi, saat 15:00 uygun. Uyar mı?" in result


class TestListAppointmentsTool:
    """list_appointments aracının test senaryoları."""

    async def test_list_found_appointments(self, mocker):
        """Kullanıcının randevularının başarıyla listelenmesi senaryosu."""
        # ARRANGE
        events = [
            {'summary': 'Misket Aşı', 'start': {'dateTime': '2025-09-10T11:00:00+03:00'}},
            {'summary': 'Boncuk Kontrol', 'start': {'dateTime': '2025-09-15T16:30:00+03:00'}}
        ]
        mocker.patch('tools.appointments.svc.find_future_events', return_value=events)

        # ACT
        # DÜZELTME: Çağrı .ainvoke() kullanacak şekilde güncellendi.
        result = await appointment_tools.list_appointments.ainvoke({"owner_email": "test@example.com"})

        # ASSERT
        assert "yaklaşan randevularınız" in result
        assert "Misket Aşı" in result
        assert "10 Eylül Çarşamba, saat 11:00" in result

    async def test_no_appointments_found(self, mocker):
        """Kullanıcının hiç randevusunun olmaması senaryosu."""
        # ARRANGE
        mocker.patch('tools.appointments.svc.find_future_events', return_value=[])

        # ACT
        # DÜZELTME: Çağrı .ainvoke() kullanacak şekilde güncellendi.
        result = await appointment_tools.list_appointments.ainvoke({"owner_email": "test@example.com"})

        # ASSERT
        assert "gelecek bir randevu bulunamadı" in result


class TestCancellationTools:
    """İptal ile ilgili araçların test senaryoları."""

    async def test_find_and_confirm_cancellation_success(self, mocker):
        """İptal edilecek randevunun bulunması ve onay sorusu üretilmesi."""
        # ARRANGE
        event = {
            'id': 'EVENT123',
            'summary': 'Misket Aşı',
            'start': {'dateTime': '2025-09-10T11:00:00+03:00'}
        }
        mocker.patch('tools.appointments.svc.find_future_events', return_value=[event])

        # ACT
        # DÜZELTME: Çağrı .ainvoke() kullanacak şekilde güncellendi.
        result = await appointment_tools.find_and_confirm_cancellation.ainvoke({"owner_email": "test@example.com"})

        # ASSERT
        assert "onaylarsa, BİR SONRAKİ ADIMDA 'confirm_cancellation' aracını" in result
        assert "event_id='EVENT123'" in result

    async def test_confirm_cancellation_success(self, mocker):
        """Onaylanmış randevunun başarıyla silinmesi."""
        # ARRANGE
        event_details = {
            'summary': 'Test Event',
            'description': 'Sahip: (test@example.com)',
            'start': {'dateTime': '2025-09-10T11:00:00+03:00'}
        }
        mocker.patch('tools.appointments.svc.get_event_details', return_value=event_details)
        mocker.patch('tools.appointments.svc.delete_calendar_event', return_value=True)

        # ACT
        # DÜZELTME: Çağrı .ainvoke() kullanacak şekilde güncellendi.
        result = await appointment_tools.confirm_cancellation.ainvoke({
            "event_id": "EVENT123",
            "reason": "evet onayla"
        })

        # ASSERT
        assert "Randevunuz takvimden başarıyla silinmiştir" in result
        svc.delete_calendar_event.assert_called_with("EVENT123")