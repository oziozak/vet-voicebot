import datetime
import uuid
from types import SimpleNamespace

import pytest

from api.routers import dashboard
from api.routers.dashboard import DashboardAppointment
from schemas import ClinicCtx
from services import appointment_service as svc


class _DummySession:
    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    def add(self, _obj):
        return None

    async def flush(self):
        return None

    async def commit(self):
        return None

    async def rollback(self):
        return None


@pytest.mark.asyncio
async def test_schedule_event_without_pet_uses_service_only_summary_and_customer_description(monkeypatch):
    clinic = ClinicCtx(
        id="1",
        name="Test Clinic",
        slug="test-clinic",
        calendar_id="test@example.com",
        timezone="UTC",
        working_hours_start=9,
        working_hours_end=18,
        appointment_duration_minutes=30,
    )
    user_id = uuid.uuid4()
    details = {
        "owner_email": None,
        "owner_phone": "+905551112233",
        "full_name": "Ayse",
        "service": "Grooming",
        "pet_name": "",
        "appointment_date": "2026-02-10",
        "appointment_time": "10:00",
    }

    captured = {}

    async def _fake_create_calendar_event(clinic_arg, summary, description, start, end, attendees=None):
        captured["summary"] = summary
        captured["description"] = description
        return {"id": "evt-1", "htmlLink": "https://example.com/event/evt-1"}

    async def _available(*_args, **_kwargs):
        return True

    monkeypatch.setattr(svc.settings, "IDEMPOTENCY_ENABLED", False, raising=False)
    monkeypatch.setattr(svc, "SessionLocal", lambda: _DummySession())
    monkeypatch.setattr(svc, "check_availability", _available)
    monkeypatch.setattr(svc.calendar, "create_calendar_event", _fake_create_calendar_event)
    monkeypatch.setattr(svc, "drop_slot", lambda *_args, **_kwargs: None)

    result = await svc.schedule_event(clinic=clinic, user_id=user_id, pet_id=None, details=details)

    assert result["status"] == "success"
    assert captured["summary"] == "Grooming Randevusu"
    assert captured["description"] == "Musteri: Ayse (Tel: +905551112233)"


@pytest.mark.asyncio
async def test_schedule_event_idempotency_key_uses_no_pet_for_optional_pet(monkeypatch):
    clinic = ClinicCtx(
        id="1",
        name="Test Clinic",
        slug="test-clinic",
        calendar_id="test@example.com",
        timezone="UTC",
        working_hours_start=9,
        working_hours_end=18,
        appointment_duration_minutes=30,
    )
    user_id = uuid.uuid4()
    details = {
        "owner_email": None,
        "owner_phone": "+905551112233",
        "full_name": "Ayse",
        "service": "Grooming",
        "pet_name": "",
        "appointment_date": "2026-02-10",
        "appointment_time": "11:00",
    }

    captured = {}

    async def _fake_ensure_idempotent(_db, key: str):
        captured["key"] = key
        return False

    async def _not_available(*_args, **_kwargs):
        return False

    monkeypatch.setattr(svc.settings, "IDEMPOTENCY_ENABLED", True, raising=False)
    monkeypatch.setattr(svc, "SessionLocal", lambda: _DummySession())
    monkeypatch.setattr(svc, "ensure_idempotent", _fake_ensure_idempotent)
    monkeypatch.setattr(svc, "check_availability", _not_available)

    result = await svc.schedule_event(clinic=clinic, user_id=user_id, pet_id=None, details=details)

    expected_start = datetime.datetime.fromisoformat(
        f"{details['appointment_date']}T{details['appointment_time']}"
    ).isoformat()
    assert captured["key"] == f"{clinic.id}:{user_id}:no_pet:{details['service']}:{expected_start}"
    assert result["status"] == "duplicate"


def test_dashboard_appointment_model_defaults_pet_name_to_empty():
    item = DashboardAppointment(
        id="evt-1",
        date="2026-02-10",
        time="10:00",
        owner_name="Ayse",
        service="Grooming",
    )
    assert item.pet_name == ""


@pytest.mark.asyncio
async def test_dashboard_get_endpoint_maps_missing_pet_name_to_empty_string():
    appt = SimpleNamespace(
        google_calendar_event_id="evt-1",
        start_time=datetime.datetime(2026, 2, 10, 10, 0, 0),
        pet=None,
        user_id=uuid.uuid4(),
        service_name="Grooming",
    )
    user = SimpleNamespace(full_name="Ayse")

    class _AppointmentsResult:
        def __init__(self, items):
            self._items = items

        def unique(self):
            return self

        def scalars(self):
            return self

        def all(self):
            return self._items

    class _UserResult:
        def __init__(self, user_obj):
            self._user = user_obj

        def unique(self):
            return self

        def scalar_one_or_none(self):
            return self._user

    class _FakeDB:
        def __init__(self):
            self._call = 0

        async def execute(self, _stmt):
            self._call += 1
            if self._call == 1:
                return _AppointmentsResult([appt])
            return _UserResult(user)

    clinic = ClinicCtx(
        id="1",
        name="Test Clinic",
        slug="test-clinic",
        calendar_id="test@example.com",
        timezone="UTC",
        working_hours_start=9,
        working_hours_end=18,
        appointment_duration_minutes=30,
    )

    # unwrap the limiter-decorated endpoint for direct unit execution
    endpoint = dashboard.get_all_appointments_for_dashboard
    while hasattr(endpoint, "__wrapped__"):
        endpoint = endpoint.__wrapped__

    result = await endpoint(
        request=None,
        clinic_slug="test-clinic",
        db=_FakeDB(),
        clinic=clinic,
    )

    assert len(result) == 1
    assert result[0].pet_name == ""

