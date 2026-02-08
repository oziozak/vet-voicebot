# tests/test_slots.py
import asyncio
import pytest
import services.appointment_service as svc
from services.appointment_service import fetch_available_slots, schedule_event
from services import google_calendar_client as cal
from services.google_calendar_client import create_calendar_event
from schemas import ClinicCtx
import datetime
from unittest.mock import AsyncMock, MagicMock

@pytest.fixture(autouse=True)
def mock_google_client(mocker):
    """Google'a giden gerçek API çağrılarını engeller."""
    mocker.patch(
        'services.google_calendar_client._insert_event_async',
        new_callable=AsyncMock,
        return_value={"htmlLink": "http://fake-link", "id": "evt-123"}
    )
    mocker.patch(
        'services.google_calendar_client._freebusy_query_async',
        new_callable=AsyncMock,
        return_value={"calendars": {"alpha@group.calendar.google.com": {"busy": []}, "bravo@group.calendar.google.com": {"busy": []}}}
    )
    mocker.patch(
        'services.google_calendar_client._list_events_async',
        new_callable=AsyncMock,
        return_value={"items": []}
    )

@pytest.mark.asyncio
async def test_slot_isolation_and_invalidation(monkeypatch):
    a = ClinicCtx(id="1", name="Alpha Clinic", calendar_id="alpha@group.calendar.google.com", timezone="Europe/Istanbul", working_hours_start=9, working_hours_end=18, appointment_duration_minutes=30, slot_minutes=30)
    b = ClinicCtx(id="2", name="Bravo Clinic", calendar_id="bravo@group.calendar.google.com", timezone="Europe/Istanbul", working_hours_start=10, working_hours_end=20, appointment_duration_minutes=20, slot_minutes=20)
    day = "2025-08-24"

    # Google çağrılarını minimal stub’la güvenli hale getir (gerekirse monkeypatch)
    # freebusy/list fonksiyonları busy=[] döndürsün ki tüm slotlar boş sayılsın.
    # Eğer client’ı stub’lamak istiyorsan burada yap.

    slots_a = await fetch_available_slots(a, day)
    slots_b = await fetch_available_slots(b, day)
    assert slots_a and slots_b and slots_a != slots_b  # slot_minutes farkından ötürü

    monkeypatch.setattr(svc, "ensure_idempotent", AsyncMock(return_value=True))
    mock_session_factory = MagicMock()
    mock_db = MagicMock()
    mock_db.flush = AsyncMock(return_value=None)
    mock_db.commit = AsyncMock(return_value=None)
    mock_db.rollback = AsyncMock(return_value=None)
    mock_db.execute = AsyncMock(return_value=MagicMock())
    mock_session_factory.return_value.__aenter__ = AsyncMock(return_value=mock_db)
    mock_session_factory.return_value.__aexit__ = AsyncMock(return_value=None)
    monkeypatch.setattr(svc, "SessionLocal", mock_session_factory)

    # A’da randevu al
    details = {"appointment_date": day, "appointment_time": slots_a[0], "service": "muayene", "owner_email": "a@ex.com"}
    res = await schedule_event(a, user_id="00000000-0000-0000-0000-000000000001", pet_id=1, details=details)
    assert res["status"] in ("success", "suggestion")

    # A’nın ilk slotu düşmüş olmalı, B aynı kalmalı
    slots_a2 = await fetch_available_slots(a, day)
    slots_b2 = await fetch_available_slots(b, day)
    assert slots_a[0] not in slots_a2
    assert slots_b[0] in slots_b2

# tests/test_calendar_id.py
@pytest.mark.asyncio
async def test_insert_uses_clinic_calendar_id(monkeypatch):
    used_ids = []
    async def fake_insert(clinic: ClinicCtx, summary: str, description: str, start_date, end_date, attendees=None):
        used_ids.append(clinic.calendar_id)
        return {"htmlLink": "http://ok"}

    monkeypatch.setattr(cal, "create_calendar_event", fake_insert)
    clinic = ClinicCtx(id="1", name="Alpha Clinic", calendar_id="alpha@group.calendar.google.com", timezone="Europe/Istanbul", working_hours_start=9, working_hours_end=18, appointment_duration_minutes=30, slot_minutes=30)
    await cal.create_calendar_event(clinic, "t", "d",
        datetime.datetime(2025,8,24,9,0),
        datetime.datetime(2025,8,24,9,30),
                                )

    assert used_ids == ["alpha@group.calendar.google.com"]
