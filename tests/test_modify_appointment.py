"""
Test suite for modify_appointment functionality
"""

from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from context import clinic_context
from schemas import ClinicCtx
from tools.appointments import modify_appointment


@pytest.fixture
def mock_clinic() -> ClinicCtx:
    return ClinicCtx(
        id="1",
        name="Test Veteriner Kliniği",
        slug="test-clinic",
        calendar_id="test@calendar.google.com",
        timezone="Europe/Istanbul",
        working_hours_start=9,
        working_hours_end=18,
        slot_minutes=30,
        appointment_duration_minutes=30,
    )


@pytest.fixture
def sample_event():
    start_time = datetime.now() + timedelta(days=1)
    end_time = start_time + timedelta(minutes=30)
    return {
        "id": "test-event-123",
        "summary": "Pamuk - Kontrol Randevusu",
        "description": "Sahip: Ozan Özak (test@example.com)\nHayvan: Pamuk",
        "start": {"dateTime": start_time.isoformat()},
        "end": {"dateTime": end_time.isoformat()},
    }


class TestModifyAppointment:
    @pytest.mark.asyncio
    async def test_successful_modification(self, mock_clinic, sample_event):
        token = clinic_context.set(mock_clinic)
        try:
            with (
                patch("tools.appointments.svc.find_future_events", new=AsyncMock(return_value=[sample_event])),
                patch("tools.appointments.svc.check_availability", new=AsyncMock(return_value=True)),
                patch("tools.appointments.calendar_client.update_calendar_event", new=AsyncMock(return_value=sample_event)),
                patch("tools.appointments.database.SessionLocal") as mock_session,
                patch("tools.appointments.verimor_send_sms", lambda *args, **kwargs: True),
            ):
                mock_db = AsyncMock()
                mock_session.return_value.__aenter__ = AsyncMock(return_value=mock_db)
                mock_session.return_value.__aexit__ = AsyncMock(return_value=None)
                mock_appointment = MagicMock()
                mock_result = MagicMock()
                mock_result.unique.return_value.scalar_one_or_none.return_value = mock_appointment
                mock_db.execute.return_value = mock_result

                result = await modify_appointment.ainvoke(
                    {
                        "owner_phone": "+905551112233",
                        "current_date": "2025-10-26",
                        "current_time": "11:00",
                        "new_date": "2025-10-26",
                        "new_time": "14:00",
                    }
                )
        finally:
            clinic_context.reset(token)

        assert "başarıyla" in result.lower()
        assert "14:00" in result or "14.00" in result

    @pytest.mark.asyncio
    async def test_time_only_change_uses_current_date(self, mock_clinic, sample_event):
        target_date = datetime.fromisoformat(sample_event["start"]["dateTime"]).strftime("%Y-%m-%d")
        update_mock = AsyncMock(return_value=sample_event)

        token = clinic_context.set(mock_clinic)
        try:
            with (
                patch("tools.appointments.svc.find_future_events", new=AsyncMock(return_value=[sample_event])),
                patch("tools.appointments.svc.check_availability", new=AsyncMock(return_value=True)),
                patch("tools.appointments.calendar_client.update_calendar_event", new=update_mock),
                patch("tools.appointments.database.SessionLocal") as mock_session,
                patch("tools.appointments.verimor_send_sms", lambda *args, **kwargs: True),
            ):
                mock_db = AsyncMock()
                mock_session.return_value.__aenter__ = AsyncMock(return_value=mock_db)
                mock_session.return_value.__aexit__ = AsyncMock(return_value=None)
                mock_appointment = MagicMock()
                mock_result = MagicMock()
                mock_result.unique.return_value.scalar_one_or_none.return_value = mock_appointment
                mock_db.execute.return_value = mock_result

                result = await modify_appointment.ainvoke(
                    {
                        "owner_phone": "+905551112233",
                        "current_date": target_date,
                        "current_time": "11:00",
                        "new_time": "15:00",
                    }
                )
        finally:
            clinic_context.reset(token)

        assert "başarıyla" in result.lower()
        assert update_mock.await_count == 1
        _, _, new_start_dt, _ = update_mock.await_args.args
        assert new_start_dt.strftime("%Y-%m-%d") == target_date
        assert new_start_dt.strftime("%H:%M") == "15:00"

    @pytest.mark.asyncio
    async def test_appointment_not_found(self, mock_clinic):
        token = clinic_context.set(mock_clinic)
        try:
            with patch("tools.appointments.svc.find_future_events", new=AsyncMock(return_value=[])):
                result = await modify_appointment.ainvoke(
                    {
                        "owner_phone": "+905551112233",
                        "current_date": "2025-10-26",
                        "current_time": "11:00",
                        "new_date": "2025-10-26",
                        "new_time": "14:00",
                    }
                )
        finally:
            clinic_context.reset(token)

        assert "bulunamadı" in result.lower()

    @pytest.mark.asyncio
    async def test_multiple_appointments_found(self, mock_clinic, sample_event):
        event2 = sample_event.copy()
        event2["id"] = "test-event-456"
        event2["summary"] = "Boncuk - Aşı Randevusu"

        token = clinic_context.set(mock_clinic)
        try:
            with patch("tools.appointments.svc.find_future_events", new=AsyncMock(return_value=[sample_event, event2])):
                result = await modify_appointment.ainvoke(
                    {
                        "owner_phone": "+905551112233",
                        "current_date": "2025-10-26",
                        "current_time": "11:00",
                        "new_date": "2025-10-26",
                        "new_time": "14:00",
                    }
                )
        finally:
            clinic_context.reset(token)

        assert "birden fazla" in result.lower()
        assert "pamuk" in result.lower()

    @pytest.mark.asyncio
    async def test_new_slot_unavailable_with_alternative(self, mock_clinic, sample_event):
        alternative_start = datetime.now() + timedelta(days=1, minutes=30)
        alternative_end = alternative_start + timedelta(minutes=30)

        token = clinic_context.set(mock_clinic)
        try:
            with (
                patch(
                    "tools.appointments.svc.find_future_events",
                    new=AsyncMock(side_effect=[[sample_event], [sample_event]]),
                ),
                patch("tools.appointments.svc.check_availability", new=AsyncMock(return_value=False)),
                patch(
                    "tools.appointments.svc.find_next_available_slot",
                    new=AsyncMock(return_value=(alternative_start, alternative_end)),
                ),
            ):
                result = await modify_appointment.ainvoke(
                    {
                        "owner_phone": "+905551112233",
                        "current_date": "2025-10-26",
                        "current_time": "11:00",
                        "new_date": "2025-10-26",
                        "new_time": "14:00",
                    }
                )
        finally:
            clinic_context.reset(token)

        assert "dolu" in result.lower()
        assert "uygun" in result.lower()

    @pytest.mark.asyncio
    async def test_new_slot_unavailable_no_alternative(self, mock_clinic, sample_event):
        token = clinic_context.set(mock_clinic)
        try:
            with (
                patch(
                    "tools.appointments.svc.find_future_events",
                    new=AsyncMock(side_effect=[[sample_event], [sample_event]]),
                ),
                patch("tools.appointments.svc.check_availability", new=AsyncMock(return_value=False)),
                patch("tools.appointments.svc.find_next_available_slot", new=AsyncMock(return_value=None)),
            ):
                result = await modify_appointment.ainvoke(
                    {
                        "owner_phone": "+905551112233",
                        "current_date": "2025-10-26",
                        "current_time": "11:00",
                        "new_date": "2025-10-26",
                        "new_time": "14:00",
                    }
                )
        finally:
            clinic_context.reset(token)

        assert "dolu" in result.lower()
        assert "başka bir zaman" in result.lower()

    @pytest.mark.asyncio
    async def test_invalid_date_format(self, mock_clinic):
        token = clinic_context.set(mock_clinic)
        try:
            with pytest.raises(Exception):
                await modify_appointment.ainvoke(
                    {
                        "owner_phone": "+905551112233",
                        "current_date": "26-10-2025",
                        "current_time": "11:00",
                        "new_date": "2025-10-26",
                        "new_time": "14:00",
                    }
                )
        finally:
            clinic_context.reset(token)

    @pytest.mark.asyncio
    async def test_google_calendar_update_failure(self, mock_clinic, sample_event):
        token = clinic_context.set(mock_clinic)
        try:
            with (
                patch(
                    "tools.appointments.svc.find_future_events",
                    new=AsyncMock(side_effect=[[sample_event], [sample_event]]),
                ),
                patch("tools.appointments.svc.check_availability", new=AsyncMock(return_value=True)),
                patch("tools.appointments.calendar_client.update_calendar_event", new=AsyncMock(return_value=None)),
            ):
                result = await modify_appointment.ainvoke(
                    {
                        "owner_phone": "+905551112233",
                        "current_date": "2025-10-26",
                        "current_time": "11:00",
                        "new_date": "2025-10-26",
                        "new_time": "14:00",
                    }
                )
        finally:
            clinic_context.reset(token)

        assert "hata" in result.lower()


@pytest.mark.asyncio
async def test_database_update_continues_on_error(mock_clinic, sample_event):
    token = clinic_context.set(mock_clinic)
    try:
        with (
            patch(
                "tools.appointments.svc.find_future_events",
                new=AsyncMock(side_effect=[[sample_event], [sample_event]]),
            ),
            patch("tools.appointments.svc.check_availability", new=AsyncMock(return_value=True)),
            patch("tools.appointments.calendar_client.update_calendar_event", new=AsyncMock(return_value=sample_event)),
            patch("tools.appointments.database.SessionLocal") as mock_session,
            patch("tools.appointments.verimor_send_sms", lambda *args, **kwargs: True),
        ):
            mock_db = AsyncMock()
            mock_session.return_value.__aenter__ = AsyncMock(return_value=mock_db)
            mock_session.return_value.__aexit__ = AsyncMock(return_value=None)
            mock_db.execute.side_effect = Exception("DB Error")

            result = await modify_appointment.ainvoke(
                {
                    "owner_phone": "+905551112233",
                    "current_date": "2025-10-26",
                    "current_time": "11:00",
                    "new_date": "2025-10-26",
                    "new_time": "14:00",
                }
            )
    finally:
        clinic_context.reset(token)

    assert "başarıyla" in result.lower()
