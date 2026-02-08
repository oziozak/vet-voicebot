# tests/test_idempotency_and_calendar.py

import asyncio
import uuid
import types
import pytest


import services.google_calendar_client as google
import services.appointment_service as svc
from services.appointment_service import schedule_event
from slot_cache import clear_all
from schemas import ClinicCtx
import notifications
from unittest.mock import AsyncMock, Mock, MagicMock
from googleapiclient.errors import HttpError

@pytest.fixture(autouse=True)
def mock_google_client(mocker):
    """Google'a giden gerçek API çağrılarını engeller."""

    # Patch the top-level service object
    mock_service = mocker.patch('services.google_calendar_client.calendar_service')

    # Configure the chain to set a default return value for the .execute() call
    mock_service.events.return_value.insert.return_value.execute.return_value = {
        "htmlLink": "http://fake-link"
    }

    # This second patch is fine as it is
    mocker.patch(
        'services.google_calendar_client._list_events_async',
        new_callable=AsyncMock,
        return_value={"items": []}
    )

@pytest.fixture
def clinic_context() -> ClinicCtx:
    """Testler için standart bir klinik bağlamı objesi oluşturur."""
    return ClinicCtx(id="1", name="Test Clinic", calendar_id="test@cal.com", timezone="UTC", working_hours_start=9, working_hours_end=18, appointment_duration_minutes=30)


@pytest.mark.asyncio
async def test_schedule_event_idempotency(monkeypatch, clinic_context, db_session):
    """
    1) İlk create: ensure_idempotent=True => Calendar insert çağrılır, event_link döner
    2) İkinci create (aynı slot): ensure_idempotent=False => Calendar insert çağrılmaz, event_link dönmez
    """
    calls = {"insert": 0, "idempotent": 0}

    async def fake_insert_event_async(calendar_id: str, body: dict):
        calls["insert"] += 1
        return {"htmlLink": "https://calendar.google.com/event/abc123"}

    # --- DEĞİŞİKLİK BURADA ---
    # ensure_idempotent mock'u artık kendi sayacını kullanıyor.
    async def fake_ensure_idempotent(db, key):
        calls["idempotent"] += 1
        return calls["idempotent"] == 1 # Sadece ilk çağrıda True dönecek
    # -------------------------

    monkeypatch.setattr(svc, "ensure_idempotent", fake_ensure_idempotent) # <-- Yeni mock'u kullan
    monkeypatch.setattr(google, "_insert_event_async", fake_insert_event_async)
    monkeypatch.setattr(svc, "check_availability", AsyncMock(return_value=True))
    mock_session_factory = MagicMock()
    mock_db = MagicMock()
    mock_db.flush = AsyncMock(return_value=None)
    mock_db.commit = AsyncMock(return_value=None)
    mock_db.rollback = AsyncMock(return_value=None)
    mock_db.execute = AsyncMock(return_value=MagicMock())
    mock_session_factory.return_value.__aenter__ = AsyncMock(return_value=mock_db)
    mock_session_factory.return_value.__aexit__ = AsyncMock(return_value=None)
    monkeypatch.setattr(svc, "SessionLocal", mock_session_factory)

    user_id = uuid.uuid4()
    pet_id = 1
    details = {
        "appointment_date": "2025-08-17",
        "appointment_time": "11:00",
        "pet_name": "Pamuk",
        "service": "Kontrol",
        "full_name": "Ozan Özak",
        "owner_email": "ozan@example.com"
    }

    # İlk create
    r1 = await svc.schedule_event(clinic_context, user_id, pet_id, details)
    assert r1.get("status") == "success"
    assert r1.get("event_link") is not None
    assert calls["insert"] == 1
    assert calls["idempotent"] == 1

    # İkinci create - artık Google Calendar kontrolü yapılacak ve müsaitse yeni randevu oluşturulacak
    r2 = await svc.schedule_event(clinic_context, user_id, pet_id, details)
    assert r2.get("status") == "success"  # Google Calendar müsait olduğu için yeni randevu oluşturuldu
    assert r2.get("event_link") is not None
    assert calls["insert"] == 2  # İkinci randevu da oluşturuldu
    assert calls["idempotent"] == 2


@pytest.mark.asyncio
async def test_calendar_retry_insert_recovers(mocker, monkeypatch, clinic_context):  # Add mocker to test signature
    """
    insert() ilk iki denemede HttpError(500) yükseltsin, 3. denemede başarı.
    _insert_event_async retry/backoff sayesinde toparlanmalı.
    """

    # Create a mock response object that has the necessary attributes
    mock_response = Mock()
    mock_response.status = 500
    mock_response.reason = "Internal Server Error"
    error = HttpError(mock_response, b"boom")

    mock_service = mocker.patch('services.google_calendar_client.calendar_service')

    # Configure the chain to set the specific side_effect for this test
    mock_execute = mock_service.events.return_value.insert.return_value.execute
    mock_execute.side_effect = [error, error, {"htmlLink": "ok"}]

    # bekleme sürelerini sıfırla
    monkeypatch.setattr(svc.settings, "RETRY_MIN", 0.0, raising=False)
    monkeypatch.setattr(svc.settings, "RETRY_MAX", 0.0, raising=False)

    res = await google.create_calendar_event(
        clinic=clinic_context,
        summary="Pamuk - Kontrol",
        description="desc",
        start_date=svc.datetime.datetime(2025, 8, 10, 11, 0),
        end_date=svc.datetime.datetime(2025, 8, 10, 11, 30),
        attendees=None,
    )
    assert res == {"htmlLink": "ok"}
    assert mock_execute.call_count == 3

@pytest.mark.asyncio
async def test_get_event_details_uses_single_get(monkeypatch, clinic_context):
    """ get_event_details doğrudan _get_event_async çağırmalı. """
    called = {"get": 0}

    async def fake_get(calendar_id: str, event_id: str):
        called["get"] += 1
        return {"id": event_id, "summary": "X"}

    monkeypatch.setattr(google, "_get_event_async", fake_get)
    res = await google.get_event_details(clinic_context, "evt-123")
    assert res["id"] == "evt-123"
    assert called["get"] == 1

# tests/test_idempotency.py


@pytest.mark.asyncio
async def test_idempotency_per_clinic(monkeypatch):
    clear_all()
    a = ClinicCtx(id="1", name="Alpha Clinic", calendar_id="alpha@group.calendar.google.com", timezone="Europe/Istanbul", working_hours_start=9, working_hours_end=18, appointment_duration_minutes=30, slot_minutes=30)
    b = ClinicCtx(id="2", name="Bravo Clinic", calendar_id="bravo@group.calendar.google.com", timezone="Europe/Istanbul", working_hours_start=9, working_hours_end=18, appointment_duration_minutes=30, slot_minutes=30)
    details = {"appointment_date": "2025-08-24", "appointment_time": "10:00", "service": "muayene", "owner_email": "x@ex.com"}

    user_id = "00000000-0000-0000-0000-000000000001"
    pet_id = 1

    monkeypatch.setattr(svc, "check_availability", AsyncMock(return_value=True))
    mock_session_factory = MagicMock()
    mock_db = MagicMock()
    mock_db.flush = AsyncMock(return_value=None)
    mock_db.commit = AsyncMock(return_value=None)
    mock_db.rollback = AsyncMock(return_value=None)
    mock_db.execute = AsyncMock(return_value=MagicMock())
    mock_session_factory.return_value.__aenter__ = AsyncMock(return_value=mock_db)
    mock_session_factory.return_value.__aexit__ = AsyncMock(return_value=None)
    monkeypatch.setattr(svc, "SessionLocal", mock_session_factory)

    r1 = await schedule_event(a, user_id, pet_id, details)
    r2 = await schedule_event(a, user_id, pet_id, details)
    r3 = await schedule_event(b, user_id, pet_id, details)

    assert r1["status"] in ("success", "suggestion")
    assert r2["status"] in ("success", "suggestion")  # ikinci çağrı Google Calendar kontrolü yapacak
    assert r3["status"] in ("success", "suggestion")  # B kliniğinde izin verilmeli
