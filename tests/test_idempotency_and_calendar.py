# tests/test_idempotency_and_calendar.py

import asyncio
import uuid
import types
import pytest
import services.google_calendar_client as google
import services.appointment_service as svc
from schemas import ClinicCtx
import notifications

from googleapiclient.errors import HttpError

@pytest.fixture
def clinic_context() -> ClinicCtx:
    """Testler için standart bir klinik bağlamı objesi oluşturur."""
    return ClinicCtx(id="test", calendar_id="test@cal.com", timezone="UTC", working_hours_start=9, working_hours_end=18)


@pytest.mark.asyncio
async def test_schedule_event_idempotency(monkeypatch, clinic_context):
    """
    1) İlk create: ensure_idempotent=True => Calendar insert çağrılır, event_link döner
    2) İkinci create (aynı slot): ensure_idempotent=False => Calendar insert çağrılmaz, event_link dönmez
    """
    calls = {"insert": 0, "idempotent": 0}

    async def fake_insert_event_async(calendar_id: str, body: str):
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
    monkeypatch.setattr(svc, "check_availability", lambda *a, **k: asyncio.sleep(0, result=True))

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

    # Aynı slot için tekrar create
    r2 = await svc.schedule_event(clinic_context,user_id, pet_id, details)
    assert r2.get("status") == "success"
    assert r2.get("event_link") is None  # Artık bu assertion doğru çalışacak
    assert calls["insert"] == 1  # ikinci insert olmamalı
    assert calls["idempotent"] == 2


@pytest.mark.asyncio
async def test_calendar_retry_insert_recovers(monkeypatch, clinic_context):
    """
    insert() ilk iki denemede HttpError(500) yükseltsin, 3. denemede başarı.
    _insert_event_async retry/backoff sayesinde toparlanmalı.
    """
    class FakeExecute:
        def __init__(self):
            self.count = 0
        def __call__(self):
            self.count += 1
            if self.count < 3:
                # minimal HttpError: sadece resp.status alanı önemli
                resp = types.SimpleNamespace(status=500, reason="Internal Server Error")
                raise HttpError(resp=resp, content=b"boom")
            return {"htmlLink": "ok"}

    fake_exec = FakeExecute()

    class FakeInsert:
        def __init__(self): pass
        def execute(self): return fake_exec()

    class FakeEvents:
        def insert(self, calendarId=None, body=None): return FakeInsert()

    class FakeCalendar:
        def events(self): return FakeEvents()

    monkeypatch.setattr(google, "calendar_service", FakeCalendar())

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