# tests/test_appointment_tools.py

import pytest
from unittest.mock import AsyncMock
import uuid

# Test edilecek modüller ve sınıflar
from tools import appointments as appointment_tools
from database import User, Pet
from schemas import ClinicCtx
from context import clinic_context

# Pytest'i asenkron testler için yapılandır
pytestmark = pytest.mark.asyncio


# --- Test Kurulumu (Fixtures) ---

@pytest.fixture
def clinic_context_fixture() -> ClinicCtx:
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
def mock_external_services(mocker):
    # Bu fixture doğru, olduğu gibi kalabilir
    mocker.patch('tools.appointments.database.SessionLocal')
    mocker.patch('tools.appointments.svc.handle_appointment_request', new_callable=AsyncMock)
    mocker.patch('tools.appointments.svc.find_future_events', new_callable=AsyncMock)
    mocker.patch('tools.appointments.database.find_or_create_user', new_callable=AsyncMock)
    mocker.patch('tools.appointments.database.find_or_create_pet', new_callable=AsyncMock)
    mocker.patch('tools.appointments.database.find_user_by_name', new_callable=AsyncMock)
    mocker.patch('tools.appointments.database.find_user_by_phone', new_callable=AsyncMock)
    mocker.patch('tools.appointments.calendar_client.get_event_details', new_callable=AsyncMock)
    mocker.patch('tools.appointments.calendar_client.delete_calendar_event', new_callable=AsyncMock)


# --- Test Senaryoları ---

class TestCreateAppointmentTool:
    """create_appointment aracının test senaryoları."""

    async def test_success_with_email(self, mocker, clinic_context_fixture):
        # ARRANGE
        fake_user = User(id=uuid.uuid4(), email="test@example.com", full_name="Test User")
        mocker.patch('tools.appointments.database.find_or_create_user', return_value=fake_user)
        mocker.patch('tools.appointments.svc.handle_appointment_request', return_value={"status": "success"})
        token = clinic_context.set(clinic_context_fixture)

        # ACT
        result = await appointment_tools.create_appointment.ainvoke({
            "appointment_date": "2025-10-20",
            "appointment_time": "14:00",
            "pet_name": "Misket",
            "service": "Aşı",
            "owner_email": "test@example.com",
            "owner_name": "Test User"
        })
        clinic_context.reset(token)

        # ASSERT
        assert "Randevu başarıyla oluşturuldu" in result

    async def test_user_not_found_with_name(self, mocker, clinic_context_fixture):
        # ARRANGE
        mocker.patch('tools.appointments.database.find_user_by_name', return_value=[])
        token = clinic_context.set(clinic_context_fixture)

        # ACT
        result = await appointment_tools.create_appointment.ainvoke({
            "appointment_date": "2025-10-20",
            "appointment_time": "14:00",
            "pet_name": "Misket",
            "service": "Aşı",
            "owner_name": "Varolmayan Kullanıcı"
        })
        clinic_context.reset(token)

        # ASSERT
        assert "Bu isimle kayıtlı kullanıcı bulunamadı" in result

    async def test_multiple_users_found_with_same_name(self, mocker, clinic_context_fixture):
        # ARRANGE
        user1 = User(full_name="Ali Veli")
        user2 = User(full_name="Ali Veli")
        mocker.patch('tools.appointments.database.find_user_by_name', return_value=[user1, user2])
        token = clinic_context.set(clinic_context_fixture)

        # ACT
        result = await appointment_tools.create_appointment.ainvoke({
            "appointment_date": "2025-10-20",
            "appointment_time": "14:00",
            "pet_name": "Misket",
            "service": "Aşı",
            "owner_name": "Ali Veli"
        })
        clinic_context.reset(token)

        # ASSERT
        assert "Aynı isimde birden fazla kullanıcı var" in result

    async def test_suggestion_when_slot_is_full(self, mocker, clinic_context_fixture):
        # ARRANGE
        fake_user = User(id=uuid.uuid4(), email="test@example.com", full_name="Test User")
        mocker.patch('tools.appointments.database.find_or_create_user', return_value=fake_user)
        mocker.patch('tools.appointments.database.find_or_create_pet', return_value=Pet(id=1))
        suggestion_slot = {"start": "2025-10-20T15:00:00+03:00"}
        mocker.patch('tools.appointments.svc.handle_appointment_request',
                     return_value={"status": "suggestion", "suggested_slot": suggestion_slot})
        token = clinic_context.set(clinic_context_fixture)

        # ACT
        result = await appointment_tools.create_appointment.ainvoke({
            "appointment_date": "2025-10-20",
            "appointment_time": "14:00",
            "pet_name": "Misket",
            "service": "Aşı",
            "owner_email": "test@example.com"
        })
        clinic_context.reset(token)

        # ASSERT
        assert "Belirttiğiniz saat dolu" in result
        assert "20 Ekim Pazartesi, saat 15:00 uygun. Uyar mı?" in result


class TestListAppointmentsTool:
    """list_appointments aracının test senaryoları."""

    async def test_list_found_appointments(self, mocker, clinic_context_fixture):
        # ARRANGE
        events = [
            {'summary': 'Misket Aşı', 'start': {'dateTime': '2025-09-10T11:00:00+03:00'}},
            {'summary': 'Boncuk Kontrol', 'start': {'dateTime': '2025-09-15T16:30:00+03:00'}}
        ]
        mocker.patch('tools.appointments.svc.find_future_events', return_value=events)
        token = clinic_context.set(clinic_context_fixture)

        # ACT
        result = await appointment_tools.list_appointments.ainvoke({"owner_email": "test@example.com"})
        clinic_context.reset(token)

        # ASSERT
        assert "yaklaşan randevularınız" in result
        assert "Misket Aşı" in result
        assert "10 Eylül Çarşamba, saat 11:00" in result

    async def test_no_appointments_found(self, mocker, clinic_context_fixture):
        # ARRANGE
        mocker.patch('tools.appointments.svc.find_future_events', return_value=[])
        token = clinic_context.set(clinic_context_fixture)

        # ACT
        result = await appointment_tools.list_appointments.ainvoke({"owner_email": "test@example.com"})
        clinic_context.reset(token)

        # ASSERT
        assert "gelecek bir randevu bulunamadı" in result


class TestCancellationTools:
    """İptal ile ilgili araçların test senaryoları."""

    async def test_find_and_confirm_cancellation_success(self, mocker, clinic_context_fixture):
        # ARRANGE
        event = {'id': 'EVENT123', 'summary': 'Misket Aşı', 'start': {'dateTime': '2025-09-10T11:00:00+03:00'}}
        mocker.patch('tools.appointments.svc.find_future_events', return_value=[event])
        token = clinic_context.set(clinic_context_fixture)

        # ACT
        result = await appointment_tools.find_and_confirm_cancellation.ainvoke({"owner_email": "test@example.com"})
        clinic_context.reset(token)

        # ASSERT
        assert "event_id='EVENT123'" in result

    async def test_confirm_cancellation_success(self, mocker, clinic_context_fixture):
        # ARRANGE
        mocker.patch('tools.appointments.calendar_client.delete_calendar_event', return_value=True)
        token = clinic_context.set(clinic_context_fixture)

        # ACT
        event_details = {
            'summary': 'Test Event',
            'description': 'Sahip: (test@example.com)',
            'start': {'dateTime': '2025-09-10T11:00:00+03:00'}
        }
        mocker.patch('tools.appointments.calendar_client.get_event_details', return_value=event_details)
        mocker.patch('tools.appointments.calendar_client.delete_calendar_event', return_value=True)

        token = clinic_context.set(clinic_context_fixture)

        # ACT
        result = await appointment_tools.confirm_cancellation.ainvoke({"event_id": "EVENT123", "reason": "evet onayla"})
        clinic_context.reset(token)

        # ASSERT
        assert "Randevunuz takvimden başarıyla silinmiştir" in result