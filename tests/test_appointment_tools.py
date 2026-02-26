# tests/test_appointment_tools.py

import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest

from context import clinic_context
from database import Pet, User
from schemas import ClinicCtx
from tools import appointments as appointment_tools


pytestmark = pytest.mark.asyncio


@pytest.fixture
def clinic_context_fixture() -> ClinicCtx:
    """Testler için standart bir klinik bağlamı objesi oluşturur."""
    return ClinicCtx(
        id="1",
        name="Test Clinic",
        calendar_id="test@example.com",
        timezone="Europe/Istanbul",
        working_hours_start=9,
        working_hours_end=18,
        appointment_duration_minutes=30,
        slot_minutes=30,
        business_type="vet",
    )


@pytest.fixture(autouse=True)
def mock_external_services(mocker):
    """Araç testlerinde dış bağımlılıkları mock'lar."""
    mock_session_factory = mocker.patch("tools.appointments.database.SessionLocal")
    mock_db = AsyncMock()
    mock_result = MagicMock()
    mock_result.unique.return_value.scalar_one_or_none.return_value = None
    mock_db.execute = AsyncMock(return_value=mock_result)
    mock_session_factory.return_value.__aenter__.return_value = mock_db

    mocker.patch(
        "tools.appointments.svc.handle_appointment_request",
        new_callable=AsyncMock,
        return_value={"status": "success"},
    )
    mocker.patch(
        "tools.appointments.svc.find_future_events",
        new_callable=AsyncMock,
        return_value=[],
    )
    mocker.patch(
        "tools.appointments.database.find_or_create_user",
        new_callable=AsyncMock,
        return_value=None,
    )
    mocker.patch(
        "tools.appointments.database.find_or_create_guest_user_by_phone",
        new_callable=AsyncMock,
        return_value=None,
    )
    mocker.patch(
        "tools.appointments.database.find_or_create_pet",
        new_callable=AsyncMock,
        return_value=Pet(id=1),
    )
    mocker.patch(
        "tools.appointments.database.find_user_by_name",
        new_callable=AsyncMock,
        return_value=[],
    )
    mocker.patch(
        "tools.appointments.database.find_user_by_phone",
        new_callable=AsyncMock,
        return_value=None,
    )
    mocker.patch(
        "tools.appointments.calendar_client.get_event_details",
        new_callable=AsyncMock,
        return_value=None,
    )
    mocker.patch(
        "tools.appointments.calendar_client.delete_calendar_event",
        new_callable=AsyncMock,
        return_value=True,
    )


class TestCreateAppointmentTool:
    async def test_success_with_email(self, mocker, clinic_context_fixture):
        fake_user = User(
            id=uuid.uuid4(),
            email="test@example.com",
            full_name="Test User",
            clinic_id=1,
        )
        mocker.patch("tools.appointments.database.find_or_create_user", return_value=fake_user)
        mocker.patch(
            "tools.appointments.svc.handle_appointment_request",
            return_value={"status": "success"},
        )
        token = clinic_context.set(clinic_context_fixture)

        try:
            result = await appointment_tools.create_appointment.ainvoke(
                {
                    "appointment_date": "2025-10-20",
                    "appointment_time": "14:00",
                    "pet_name": "Misket",
                    "service": "Aşı",
                    "owner_email": "test@example.com",
                    "owner_name": "Test User",
                }
            )
        finally:
            clinic_context.reset(token)

        assert "Randevu başarıyla oluşturuldu" in result

    async def test_user_not_found_with_name(self, mocker, clinic_context_fixture):
        mocker.patch("tools.appointments.database.find_user_by_name", return_value=[])
        token = clinic_context.set(clinic_context_fixture)

        try:
            result = await appointment_tools.create_appointment.ainvoke(
                {
                    "appointment_date": "2025-10-20",
                    "appointment_time": "14:00",
                    "pet_name": "Misket",
                    "service": "Aşı",
                    "owner_name": "Varolmayan Kullanıcı",
                }
            )
        finally:
            clinic_context.reset(token)

        assert "telefon numaranıza ihtiyacım var" in result

    async def test_multiple_users_found_with_same_name(self, mocker, clinic_context_fixture):
        user1 = User(email="a@example.com", full_name="Ali Veli", clinic_id=1)
        user2 = User(email="b@example.com", full_name="Ali Veli", clinic_id=1)
        mocker.patch("tools.appointments.database.find_user_by_name", return_value=[user1, user2])
        token = clinic_context.set(clinic_context_fixture)

        try:
            result = await appointment_tools.create_appointment.ainvoke(
                {
                    "appointment_date": "2025-10-20",
                    "appointment_time": "14:00",
                    "pet_name": "Misket",
                    "service": "Aşı",
                    "owner_name": "Ali Veli",
                }
            )
        finally:
            clinic_context.reset(token)

        assert "birden fazla kişi var" in result

    async def test_suggestion_when_slot_is_full(self, mocker, clinic_context_fixture):
        fake_user = User(
            id=uuid.uuid4(),
            email="test@example.com",
            full_name="Test User",
            clinic_id=1,
        )
        suggestion_slot = {"start": "2025-10-20T15:00:00+03:00"}
        mocker.patch("tools.appointments.database.find_or_create_user", return_value=fake_user)
        mocker.patch("tools.appointments.database.find_or_create_pet", return_value=Pet(id=1))
        mocker.patch(
            "tools.appointments.svc.handle_appointment_request",
            return_value={"status": "suggestion", "suggested_slot": suggestion_slot},
        )
        token = clinic_context.set(clinic_context_fixture)

        try:
            result = await appointment_tools.create_appointment.ainvoke(
                {
                    "appointment_date": "2025-10-20",
                    "appointment_time": "14:00",
                    "pet_name": "Misket",
                    "service": "Aşı",
                    "owner_email": "test@example.com",
                }
            )
        finally:
            clinic_context.reset(token)

        assert "Belirttiğiniz saat dolu" in result


class TestListAppointmentsTool:
    async def test_list_found_appointments(self, mocker, clinic_context_fixture):
        events = [
            {"summary": "Misket Aşı", "start": {"dateTime": "2025-09-10T11:00:00+03:00"}},
            {"summary": "Boncuk Kontrol", "start": {"dateTime": "2025-09-15T16:30:00+03:00"}},
        ]
        mocker.patch("tools.appointments.svc.find_future_events", return_value=events)
        token = clinic_context.set(clinic_context_fixture)

        try:
            result = await appointment_tools.list_appointments.ainvoke({"owner_phone": "+905551112233"})
        finally:
            clinic_context.reset(token)

        assert "yaklaşan randevularınız" in result
        assert "Misket Aşı" in result

    async def test_no_appointments_found(self, mocker, clinic_context_fixture):
        mocker.patch("tools.appointments.svc.find_future_events", return_value=[])
        token = clinic_context.set(clinic_context_fixture)

        try:
            result = await appointment_tools.list_appointments.ainvoke({"owner_phone": "+905551112233"})
        finally:
            clinic_context.reset(token)

        assert "gelecek bir randevu bulunamadı" in result


class TestCancellationTools:
    async def test_find_and_confirm_cancellation_success(self, mocker, clinic_context_fixture):
        event = {"id": "EVENT123", "summary": "Misket Aşı", "start": {"dateTime": "2025-09-10T11:00:00+03:00"}}
        mocker.patch("tools.appointments.svc.find_future_events", return_value=[event])
        token = clinic_context.set(clinic_context_fixture)

        try:
            result = await appointment_tools.find_and_confirm_cancellation.ainvoke(
                {"owner_phone": "+905551112233"}
            )
        finally:
            clinic_context.reset(token)

        assert "iptal etmek istediğinize emin misiniz" in result
        assert "Misket Aşı" in result

    async def test_confirm_cancellation_success(self, mocker, clinic_context_fixture):
        mocker.patch("tools.appointments.calendar_client.delete_calendar_event", return_value=True)
        token = clinic_context.set(clinic_context_fixture)

        try:
            result = await appointment_tools.confirm_cancellation.ainvoke(
                {"owner_phone": "+905551112233", "reason": "evet onayla", "event_id": "EVENT123"}
            )
        finally:
            clinic_context.reset(token)

        assert "Randevunuz başarıyla iptal edildi" in result
