import asyncio
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from context import clinic_context
from schemas import ClinicCtx
from services.appointment_service import schedule_event
from tools import appointments as appointment_tools


pytestmark = pytest.mark.asyncio


class _DummySession:
    async def __aenter__(self):
        return AsyncMock()

    async def __aexit__(self, exc_type, exc, tb):
        return None


def _clinic_ctx(business_type: str, start: int = 9, end: int = 18) -> ClinicCtx:
    return ClinicCtx(
        id="1",
        name="Test Clinic",
        calendar_id="test@example.com",
        timezone="Europe/Istanbul",
        working_hours_start=start,
        working_hours_end=end,
        appointment_duration_minutes=30,
        slot_minutes=30,
        business_type=business_type,
    )


async def test_beauty_invalid_service_returns_service_list(mocker):
    mocker.patch("tools.appointments.database.SessionLocal", return_value=_DummySession())
    mocker.patch(
        "tools.appointments.database.find_user_by_phone",
        new_callable=AsyncMock,
        return_value=SimpleNamespace(id=uuid.uuid4(), full_name="Baran", email="baran@example.com"),
    )
    mocker.patch("tools.appointments.database.find_user_by_name", new_callable=AsyncMock, return_value=[])
    mocker.patch("tools.appointments.database.find_or_create_user", new_callable=AsyncMock)
    mocker.patch("tools.appointments.database.find_or_create_guest_user_by_phone", new_callable=AsyncMock)

    service_names = mocker.patch(
        "tools.appointments.database.get_service_names_for_clinic",
        new_callable=AsyncMock,
        return_value=["Sac Kesimi", "Manikur"],
    )
    handle = mocker.patch(
        "tools.appointments.svc.handle_appointment_request",
        new_callable=AsyncMock,
        return_value={"status": "success"},
    )

    token = clinic_context.set(_clinic_ctx("beauty"))
    try:
        result = await appointment_tools.create_appointment.ainvoke(
            {
                "appointment_date": "2026-02-10",
                "appointment_time": "13:00",
                "service": "protez tirnak",
                "owner_name": "Baran",
                "owner_phone": "+905301234567",
            }
        )
    finally:
        clinic_context.reset(token)

    assert "Bu hizmeti sunmuyoruz." in result
    assert "Sac Kesimi" in result
    assert "Manikur" in result
    assert service_names.await_count == 1
    assert handle.await_count == 0


async def test_beauty_fuzzy_service_normalizes_to_canonical_name(mocker):
    mocker.patch("tools.appointments.database.SessionLocal", return_value=_DummySession())
    mocker.patch(
        "tools.appointments.database.find_user_by_phone",
        new_callable=AsyncMock,
        return_value=SimpleNamespace(id=uuid.uuid4(), full_name="Baran", email="baran@example.com"),
    )
    mocker.patch("tools.appointments.database.find_user_by_name", new_callable=AsyncMock, return_value=[])
    mocker.patch("tools.appointments.database.find_or_create_user", new_callable=AsyncMock)
    mocker.patch("tools.appointments.database.find_or_create_guest_user_by_phone", new_callable=AsyncMock)
    mocker.patch(
        "tools.appointments.database.get_service_names_for_clinic",
        new_callable=AsyncMock,
        return_value=["Sac Kesimi", "Manikur"],
    )
    mocker.patch(
        "tools.appointments.asyncio.create_task",
        side_effect=lambda coro, *args, **kwargs: asyncio.get_running_loop().create_task(coro),
    )
    mocker.patch("tools.appointments.verimor_send_sms", lambda *args, **kwargs: None)

    handle = mocker.patch(
        "tools.appointments.svc.handle_appointment_request",
        new_callable=AsyncMock,
        return_value={"status": "success"},
    )

    token = clinic_context.set(_clinic_ctx("beauty"))
    try:
        result = await appointment_tools.create_appointment.ainvoke(
            {
                "appointment_date": "2026-02-10",
                "appointment_time": "13:00",
                "service": "sac kesim",
                "owner_name": "Baran",
                "owner_phone": "+905301234567",
            }
        )
    finally:
        clinic_context.reset(token)

    assert "Randevu başarıyla oluşturuldu" in result
    _, kwargs = handle.call_args
    assert kwargs["details"]["service"] == "Sac Kesimi"


async def test_schedule_event_rejects_outside_working_hours():
    clinic = _clinic_ctx("beauty", start=9, end=18)
    result = await schedule_event(
        clinic=clinic,
        user_id=uuid.uuid4(),
        pet_id=None,
        details={
            "appointment_date": "2026-02-10",
            "appointment_time": "18:30",
            "service": "Sac Kesimi",
            "owner_phone": "+905301234567",
            "full_name": "Baran",
        },
    )

    assert result["status"] == "rejected"
    assert "çalışma saatleri dışında" in result["message"]
    assert "09:00 - 18:00" in result["message"]


async def test_vet_flow_skips_beauty_service_validation(mocker):
    mocker.patch("tools.appointments.database.SessionLocal", return_value=_DummySession())
    mocker.patch(
        "tools.appointments.database.find_user_by_phone",
        new_callable=AsyncMock,
        return_value=SimpleNamespace(id=uuid.uuid4(), full_name="Baran", email="baran@example.com"),
    )
    mocker.patch("tools.appointments.database.find_user_by_name", new_callable=AsyncMock, return_value=[])
    mocker.patch("tools.appointments.database.find_or_create_user", new_callable=AsyncMock)
    mocker.patch("tools.appointments.database.find_or_create_guest_user_by_phone", new_callable=AsyncMock)
    create_pet = mocker.patch(
        "tools.appointments.database.find_or_create_pet",
        new_callable=AsyncMock,
        return_value=SimpleNamespace(id=77),
    )
    service_names = mocker.patch(
        "tools.appointments.database.get_service_names_for_clinic",
        new_callable=AsyncMock,
        return_value=["Sac Kesimi", "Manikur"],
    )
    mocker.patch(
        "tools.appointments.asyncio.create_task",
        side_effect=lambda coro, *args, **kwargs: asyncio.get_running_loop().create_task(coro),
    )
    mocker.patch("tools.appointments.verimor_send_sms", lambda *args, **kwargs: None)

    handle = mocker.patch(
        "tools.appointments.svc.handle_appointment_request",
        new_callable=AsyncMock,
        return_value={"status": "success"},
    )

    token = clinic_context.set(_clinic_ctx("vet"))
    try:
        result = await appointment_tools.create_appointment.ainvoke(
            {
                "appointment_date": "2026-02-10",
                "appointment_time": "13:00",
                "service": "Kuduz Asisi",
                "pet_name": "Boncuk",
                "owner_name": "Baran",
                "owner_phone": "+905301234567",
            }
        )
    finally:
        clinic_context.reset(token)

    assert "Randevu başarıyla oluşturuldu" in result
    assert service_names.await_count == 0
    assert create_pet.await_count == 1
    _, kwargs = handle.call_args
    assert kwargs["details"]["service"] == "Kuduz Asisi"
