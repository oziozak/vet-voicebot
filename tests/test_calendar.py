# tests/test_calendar.py
# -*- coding: utf-8 -*-
import types
import pytest
from googleapiclient.errors import HttpError
from datetime import datetime, timedelta, timezone
import appointment_service as mod

# --------- Helpers (fake calendar service) ---------
class FakeOp:
    """calendar_service.events().<op>() -> .execute() akışını taklit eder."""
    def __init__(self, result=None, error=None):
        self._result = result
        self._error = error

    def execute(self):
        if self._error:
            raise self._error
        return self._result

class FakeEvents:
    def __init__(self, ops):
        self._ops = ops

    def patch(self, calendarId, eventId, body):
        # ops["patch"] varsa onu, yoksa ops["update"]’i kullan
        return FakeOp(**self._ops.get("patch", self._ops.get("update", {})))

    # Google Calendar API arayüzünü taklit eden metodlar:
    def delete(self, calendarId, eventId):
        return FakeOp(**self._ops.get("delete", {}))

    def get(self, calendarId, eventId):
        return FakeOp(**self._ops.get("get", {}))

    def update(self, calendarId, eventId, body):
        return FakeOp(**self._ops.get("update", {}))

    def insert(self, calendarId, body):
        # create_calendar_event'i değiştirmek istemediğin için test etmiyoruz,
        # ama interface dursun diye ekliyoruz.
        return FakeOp(**self._ops.get("insert", {}))

    def list(self, calendarId, timeMin, timeMax, singleEvents, orderBy):
        return FakeOp(**self._ops.get("list", {}))

class FakeCalendarService:
    def __init__(self, ops):
        self._events = FakeEvents(ops)

    def events(self):
        return self._events

def make_http_error(status: int, reason: str = "") -> HttpError:
    # HttpError(resp, content): resp.status gerekir
    resp = types.SimpleNamespace(status=status, reason=reason or "Error")
    return HttpError(resp, b"")

@pytest.fixture(autouse=True)
def patch_to_thread(monkeypatch):
    """asyncio.to_thread'ı gerçek thread açmadan senkron çalışacak şekilde patchle."""
    async def fake_to_thread(func, *args, **kwargs):
        return func(*args, **kwargs)
    monkeypatch.setattr(mod.asyncio, "to_thread", fake_to_thread)
    yield

# --------- TESTS ---------

@pytest.mark.asyncio
async def test_delete_success(monkeypatch):
    # .delete().execute() başarıyla döner => True
    ops = {"delete": {"result": None}}
    monkeypatch.setattr(mod, "calendar_service", FakeCalendarService(ops))
    ok = await mod.delete_calendar_event("evt_123")
    assert ok is True

@pytest.mark.asyncio
async def test_delete_not_found_is_ok(monkeypatch):
    # 404 => zaten silinmiş kabul, True dönmeli
    ops = {"delete": {"error": make_http_error(404)}}
    monkeypatch.setattr(mod, "calendar_service", FakeCalendarService(ops))
    ok = await mod.delete_calendar_event("evt_missing")
    assert ok is True

@pytest.mark.asyncio
async def test_delete_forbidden_returns_false(monkeypatch):
    # 403 => izin sorunu, False
    ops = {"delete": {"error": make_http_error(403)}}
    monkeypatch.setattr(mod, "calendar_service", FakeCalendarService(ops))
    ok = await mod.delete_calendar_event("evt_forbidden")
    assert ok is False

@pytest.mark.asyncio
async def test_get_event_details_success(monkeypatch):
    sample = {"id": "evt_1", "summary": "Checkup"}
    ops = {"get": {"result": sample}}
    monkeypatch.setattr(mod, "calendar_service", FakeCalendarService(ops))
    data = await mod.get_event_details("evt_1")
    assert data == sample

@pytest.mark.asyncio
async def test_get_event_details_not_found(monkeypatch):
    ops = {"get": {"error": make_http_error(404)}}
    monkeypatch.setattr(mod, "calendar_service", FakeCalendarService(ops))
    data = await mod.get_event_details("evt_404")
    assert data is None

@pytest.mark.asyncio
async def test_update_event_success(monkeypatch):
    ops = {"patch": {"result": {"id": "evt_u"}}}
    monkeypatch.setattr(mod, "calendar_service", FakeCalendarService(ops))

    now = datetime.now(timezone.utc)
    new_start = now + timedelta(hours=1)
    new_end = new_start + timedelta(minutes=30)

    res = await mod.update_calendar_event("evt_u", new_start, new_end)
    assert res and res.get("id") == "evt_u"


@pytest.mark.asyncio
async def test_update_event_not_found(monkeypatch):
    ops = {"patch": {"error": make_http_error(404)}}
    monkeypatch.setattr(mod, "calendar_service", FakeCalendarService(ops))

    now = datetime.now(timezone.utc)
    new_start = now + timedelta(hours=1)
    new_end = new_start + timedelta(minutes=30)

    res = await mod.update_calendar_event("evt_none", new_start, new_end)
    assert res is None

@pytest.mark.asyncio
async def test_check_availability_free(monkeypatch):
    # list -> items=[] => boş slot => True
    ops = {"list": {"result": {"items": []}}}
    monkeypatch.setattr(mod, "calendar_service", FakeCalendarService(ops))
    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone.utc)
    ok = await mod.check_availability(now, now + timedelta(minutes=30))
    assert ok is True

@pytest.mark.asyncio
async def test_check_availability_busy(monkeypatch):
    # list -> items=[...] => dolu => False
    ops = {"list": {"result": {"items": [{"id": "evt_busy"}]}}}
    monkeypatch.setattr(mod, "calendar_service", FakeCalendarService(ops))
    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone.utc)
    ok = await mod.check_availability(now, now + timedelta(minutes=30))
    assert ok is False

@pytest.mark.asyncio
async def test_check_availability_http_error(monkeypatch):
    # list -> HttpError => False
    ops = {"list": {"error": make_http_error(500)}}
    monkeypatch.setattr(mod, "calendar_service", FakeCalendarService(ops))
    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone.utc)
    ok = await mod.check_availability(now, now + timedelta(minutes=30))
    assert ok is False
