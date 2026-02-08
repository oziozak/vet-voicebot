import pytest
from unittest.mock import AsyncMock
import uuid
import asyncio

from schemas import ClinicCtx
from context import clinic_context
from tools import appointments as appointment_tools
from tools import pricing as pricing_tools
from database import User


pytestmark = pytest.mark.asyncio


class _DummySession:
    async def __aenter__(self):
        return AsyncMock()

    async def __aexit__(self, exc_type, exc, tb):
        return None


def _clinic_ctx(business_type: str) -> ClinicCtx:
    return ClinicCtx(
        id="1",
        name="Test Clinic",
        calendar_id="test@example.com",
        timezone="Europe/Istanbul",
        working_hours_start=9,
        working_hours_end=18,
        appointment_duration_minutes=30,
        slot_minutes=30,
        business_type=business_type,
    )


class TestBeautyCreateAppointment:
    async def test_beauty_skips_pet_requirement_when_pet_name_omitted(self, mocker):
        mocker.patch("tools.appointments.database.SessionLocal", return_value=_DummySession())
        mocker.patch("tools.appointments.database.find_user_by_phone", new_callable=AsyncMock, return_value=None)
        mocker.patch("tools.appointments.database.find_user_by_name", new_callable=AsyncMock, return_value=[])
        mocker.patch("tools.appointments.database.find_or_create_pet", new_callable=AsyncMock)
        mocker.patch(
            "tools.appointments.database.get_service_names_for_clinic",
            new_callable=AsyncMock,
            return_value=["Sac Kesimi"],
        )
        mocker.patch(
            "tools.appointments.asyncio.create_task",
            side_effect=lambda coro, *args, **kwargs: asyncio.get_running_loop().create_task(coro),
        )
        mocker.patch("tools.appointments.verimor_send_sms", lambda *args, **kwargs: None)

        fake_user = User(id=uuid.uuid4(), email="test@example.com", full_name="Test User")
        mocker.patch("tools.appointments.database.find_or_create_user", return_value=fake_user)

        mock_handle = mocker.patch(
            "tools.appointments.svc.handle_appointment_request",
            new_callable=AsyncMock,
            return_value={"status": "success"},
        )

        token = clinic_context.set(_clinic_ctx("beauty"))
        result = await appointment_tools.create_appointment.ainvoke(
            {
                "appointment_date": "2025-10-20",
                "appointment_time": "14:00",
                "service": "Sac Kesimi",
                "owner_email": "test@example.com",
                "owner_name": "Test User",
            }
        )
        clinic_context.reset(token)

        assert "Randevu başarıyla oluşturuldu" in result
        assert mock_handle.call_count == 1
        _, kwargs = mock_handle.call_args
        assert kwargs["pet_id"] is None
        assert "pet_name" not in kwargs["details"]

        tools_find_or_create_pet = getattr(appointment_tools.database, "find_or_create_pet")
        assert tools_find_or_create_pet.call_count == 0

    async def test_beauty_skips_pet_requirement(self, mocker):
        mocker.patch("tools.appointments.database.SessionLocal", return_value=_DummySession())
        mocker.patch("tools.appointments.database.find_user_by_phone", new_callable=AsyncMock, return_value=None)
        mocker.patch("tools.appointments.database.find_user_by_name", new_callable=AsyncMock, return_value=[])
        mocker.patch("tools.appointments.database.find_or_create_pet", new_callable=AsyncMock)
        mocker.patch(
            "tools.appointments.database.get_service_names_for_clinic",
            new_callable=AsyncMock,
            return_value=["Sac Kesimi"],
        )
        mocker.patch(
            "tools.appointments.asyncio.create_task",
            side_effect=lambda coro, *args, **kwargs: asyncio.get_running_loop().create_task(coro),
        )
        mocker.patch("tools.appointments.verimor_send_sms", lambda *args, **kwargs: None)

        fake_user = User(id=uuid.uuid4(), email="test@example.com", full_name="Test User")
        mocker.patch("tools.appointments.database.find_or_create_user", return_value=fake_user)

        mock_handle = mocker.patch(
            "tools.appointments.svc.handle_appointment_request",
            new_callable=AsyncMock,
            return_value={"status": "success"},
        )

        token = clinic_context.set(_clinic_ctx("beauty"))
        result = await appointment_tools.create_appointment.ainvoke(
            {
                "appointment_date": "2025-10-20",
                "appointment_time": "14:00",
                "pet_name": None,
                "service": "Sac Kesimi",
                "owner_email": "test@example.com",
                "owner_name": "Test User",
            }
        )
        clinic_context.reset(token)

        assert "Randevu başarıyla oluşturuldu" in result
        assert mock_handle.call_count == 1
        _, kwargs = mock_handle.call_args
        assert kwargs["pet_id"] is None
        assert "pet_name" not in kwargs["details"]

        tools_find_or_create_pet = getattr(appointment_tools.database, "find_or_create_pet")
        assert tools_find_or_create_pet.call_count == 0

    async def test_vet_requires_pet_name(self, mocker):
        mocker.patch("tools.appointments.database.SessionLocal", return_value=_DummySession())
        mocker.patch("tools.appointments.database.find_user_by_phone", new_callable=AsyncMock, return_value=None)
        mocker.patch("tools.appointments.database.find_user_by_name", new_callable=AsyncMock, return_value=[])

        fake_user = User(id=uuid.uuid4(), email="test@example.com", full_name="Test User")
        mocker.patch("tools.appointments.database.find_or_create_user", return_value=fake_user)
        mocker.patch("tools.appointments.database.find_or_create_pet", new_callable=AsyncMock)

        token = clinic_context.set(_clinic_ctx("vet"))
        result = await appointment_tools.create_appointment.ainvoke(
            {
                "appointment_date": "2025-10-20",
                "appointment_time": "14:00",
                "pet_name": None,
                "service": "Aşı",
                "owner_email": "test@example.com",
                "owner_name": "Test User",
            }
        )
        clinic_context.reset(token)

        assert result == "Randevu olusturabilmem icin evcil hayvaninizin adini ogrenebilir miyim?"


class TestBeautyPricingTool:
    async def test_query_price_beauty_success(self, mocker):
        mocker.patch("tools.pricing.database.SessionLocal", return_value=_DummySession())
        mocker.patch(
            "tools.pricing.database.get_all_service_names",
            new_callable=AsyncMock,
            return_value=["Sac Kesimi", "Manikur"],
        )
        mocker.patch(
            "tools.pricing.database.get_service_price_flat",
            new_callable=AsyncMock,
            return_value="250 TL",
        )

        token = clinic_context.set(_clinic_ctx("beauty"))
        result = await pricing_tools.query_price_beauty.ainvoke({"user_query": "Sac kesimi ne kadar?"})
        clinic_context.reset(token)

        assert result == "'Sac Kesimi' hizmetinin ücreti: 250 TL Türk Lirasıdır."

    async def test_query_price_beauty_blank_query(self, mocker):
        token = clinic_context.set(_clinic_ctx("beauty"))
        result = await pricing_tools.query_price_beauty.ainvoke({"user_query": "   "})
        clinic_context.reset(token)

        assert result == "Ne hakkında fiyat bilgisi istediğinizi anlayamadım."
