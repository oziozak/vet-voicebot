import datetime as dt
<<<<<<< HEAD
=======
import uuid
>>>>>>> de26527 (phase3: add real callback workflow for beauty handoff)
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
<<<<<<< HEAD
from sqlalchemy import select

from api.routers import dashboard
from context import clinic_context, user_call_context
from database import CallbackRequest, Clinic
=======
from fastapi.testclient import TestClient
from sqlalchemy import select

from context import clinic_context, user_call_context
from database import CallbackRequest, Clinic
from main import app
>>>>>>> de26527 (phase3: add real callback workflow for beauty handoff)
from schemas import ClinicCtx
from tools.misc import request_callback


<<<<<<< HEAD
class _SessionCtx:
    def __init__(self, session):
        self._session = session

    async def __aenter__(self):
        return self._session

    async def __aexit__(self, exc_type, exc, tb):
        return False
=======
pytestmark = pytest.mark.asyncio
client = TestClient(app)


class _SessionCtx:
    def __init__(self, session):
        self.session = session

    async def __aenter__(self):
        return self.session

    async def __aexit__(self, exc_type, exc, tb):
        return None
>>>>>>> de26527 (phase3: add real callback workflow for beauty handoff)


def _clinic_ctx() -> ClinicCtx:
    return ClinicCtx(
        id="1",
<<<<<<< HEAD
        name="Demo Kuafor Salonu",
        calendar_id="demo-kuafor@group.calendar.google.com",
        timezone="Europe/Istanbul",
        working_hours_start=9,
        working_hours_end=20,
=======
        name="Demo Kuafor",
        calendar_id="demo@group.calendar.google.com",
        timezone="Europe/Istanbul",
        working_hours_start=9,
        working_hours_end=18,
>>>>>>> de26527 (phase3: add real callback workflow for beauty handoff)
        appointment_duration_minutes=30,
        slot_minutes=30,
        business_type="beauty",
    )


<<<<<<< HEAD
async def _seed_clinic(db_session):
    clinic = Clinic(
        id=1,
        slug="demo-kuafor",
        name="Demo Kuafor Salonu",
        google_calendar_id="demo-kuafor@group.calendar.google.com",
        phone_number="+908502425452",
        timezone="Europe/Istanbul",
        working_hours_start=dt.time(9, 0),
        working_hours_end=dt.time(20, 0),
        appointment_duration_minutes=30,
        emergency_phone_number=None,
        owner_phone="+905551112233",
        is_active=True,
        business_type="beauty",
    )
    db_session.add(clinic)
    await db_session.commit()


@pytest.mark.asyncio
async def test_request_callback_tool_creates_callback_record(db_session, mocker):
    await _seed_clinic(db_session)

    mocker.patch("tools.misc.database.SessionLocal", return_value=_SessionCtx(db_session))
    send_sms_mock = mocker.patch("tools.misc.send_sms", new_callable=AsyncMock, return_value=None)

    clinic_token = clinic_context.set(_clinic_ctx())
    call_token = user_call_context.set({"caller_phone": "+905301234567", "call_sid": "call-1"})
    try:
        result = await request_callback.ainvoke(
            {
                "caller_name": "Baran",
                "reason": "Yetkili bir kisiyle gorusmek istiyorum.",
            }
        )
=======
async def test_request_callback_creates_db_record(db_session, mocker):
    db_session.add(
        Clinic(
            id=1,
            slug="demo-kuafor",
            name="Demo Kuafor",
            google_calendar_id="demo-callback@group.calendar.google.com",
            phone_number="+908500000001",
            owner_phone="+905300000001",
            timezone="Europe/Istanbul",
            is_active=True,
            business_type="beauty",
        )
    )
    await db_session.commit()

    mocker.patch("tools.misc.database.SessionLocal", side_effect=lambda: _SessionCtx(db_session))
    sms_mock = mocker.patch("tools.misc.send_sms", new_callable=AsyncMock, return_value=None)

    clinic_token = clinic_context.set(_clinic_ctx())
    call_token = user_call_context.set({"caller_phone": "+905301112233", "call_sid": "CALL-1"})
    try:
        result = await request_callback.ainvoke({"caller_name": "Baran", "reason": "Yetkiliyle konusmak istiyorum"})
>>>>>>> de26527 (phase3: add real callback workflow for beauty handoff)
    finally:
        user_call_context.reset(call_token)
        clinic_context.reset(clinic_token)

    assert "Geri arama talebiniz oluşturuldu" in result
<<<<<<< HEAD

    rows = (await db_session.execute(select(CallbackRequest))).scalars().all()
    assert len(rows) == 1
    assert rows[0].clinic_id == 1
    assert rows[0].caller_phone == "+905301234567"
    assert rows[0].caller_name == "Baran"
    assert rows[0].status == "pending"

    send_sms_mock.assert_awaited_once()
    _, kwargs = send_sms_mock.await_args
    assert kwargs["to_number"] == "+905551112233"
    assert kwargs["fire_and_forget"] is True
=======
    rows = (await db_session.execute(select(CallbackRequest))).scalars().all()
    assert len(rows) == 1
    assert rows[0].clinic_id == 1
    assert rows[0].caller_phone == "+905301112233"
    assert rows[0].caller_name == "Baran"
    assert rows[0].status == "pending"
    assert sms_mock.await_count == 1
>>>>>>> de26527 (phase3: add real callback workflow for beauty handoff)


@patch("agent.ChatOpenAI")
@patch("agent.create_openai_tools_agent")
@patch("agent.AgentExecutor")
<<<<<<< HEAD
def test_beauty_agent_toolset_includes_request_callback(mock_executor, mock_create_agent, mock_llm):
    from agent import LangChainAgent

    agent_obj = LangChainAgent(business_type="beauty")
    tool_names = [t.name for t in agent_obj.tools]
=======
async def test_beauty_agent_includes_request_callback(mock_executor, mock_create_agent, mock_llm):
    from agent import LangChainAgent

    agent = LangChainAgent(business_type="beauty")
    tool_names = [t.name for t in agent.tools]
>>>>>>> de26527 (phase3: add real callback workflow for beauty handoff)
    assert "request_callback" in tool_names


@patch("agent.ChatOpenAI")
@patch("agent.create_openai_tools_agent")
@patch("agent.AgentExecutor")
<<<<<<< HEAD
def test_vet_agent_toolset_excludes_request_callback(mock_executor, mock_create_agent, mock_llm):
    from agent import LangChainAgent

    agent_obj = LangChainAgent(business_type="vet")
    tool_names = [t.name for t in agent_obj.tools]
    assert "request_callback" not in tool_names


@pytest.mark.asyncio
async def test_callbacks_endpoint_returns_pending_only(db_session):
    await _seed_clinic(db_session)
=======
async def test_vet_agent_excludes_request_callback(mock_executor, mock_create_agent, mock_llm):
    from agent import LangChainAgent

    agent = LangChainAgent(business_type="vet")
    tool_names = [t.name for t in agent.tools]
    assert "request_callback" not in tool_names


async def test_dashboard_callbacks_endpoint_returns_pending_only(db_session):
    from api.dependencies import get_current_personel_user

    clinic = Clinic(
        id=1,
        slug="demo-kuafor",
        name="Demo Kuafor",
        google_calendar_id="demo-dashboard@group.calendar.google.com",
        phone_number="+908500000002",
        owner_phone="+905300000002",
        timezone="Europe/Istanbul",
        is_active=True,
        business_type="beauty",
    )
    db_session.add(clinic)
>>>>>>> de26527 (phase3: add real callback workflow for beauty handoff)
    db_session.add_all(
        [
            CallbackRequest(
                clinic_id=1,
<<<<<<< HEAD
                caller_phone="+905301111111",
                caller_name="Ali",
                reason="Yetkili",
                status="pending",
            ),
            CallbackRequest(
                clinic_id=1,
                caller_phone="+905302222222",
                caller_name="Veli",
                reason="Bilgi",
                status="resolved",
=======
                caller_phone="+905311111111",
                caller_name="Eski",
                reason="Eski talep",
                status="pending",
                created_at=dt.datetime(2026, 2, 8, 10, 0, 0),
            ),
            CallbackRequest(
                clinic_id=1,
                caller_phone="+905322222222",
                caller_name="Yeni",
                reason="Yeni talep",
                status="pending",
                created_at=dt.datetime(2026, 2, 8, 11, 0, 0),
            ),
            CallbackRequest(
                clinic_id=1,
                caller_phone="+905333333333",
                caller_name="Kapandi",
                reason="Cozuldu",
                status="resolved",
                created_at=dt.datetime(2026, 2, 8, 12, 0, 0),
>>>>>>> de26527 (phase3: add real callback workflow for beauty handoff)
            ),
        ]
    )
    await db_session.commit()

<<<<<<< HEAD
    endpoint = dashboard.list_callbacks
    while hasattr(endpoint, "__wrapped__"):
        endpoint = endpoint.__wrapped__

    data = await endpoint(
        request=SimpleNamespace(),
        clinic_slug="demo-kuafor",
        db=db_session,
    )

    assert len(data) == 1
    assert data[0]["caller_name"] == "Ali"
    assert data[0]["status"] == "pending"
=======
    app.dependency_overrides[get_current_personel_user] = lambda: SimpleNamespace(
        id=uuid.uuid4(),
        role="admin",
        clinic_id=1,
    )
    try:
        response = client.get("/api/v1/demo-kuafor/callbacks")
    finally:
        app.dependency_overrides.pop(get_current_personel_user, None)

    assert response.status_code == 200
    data = response.json()
    assert len(data) == 2
    assert all(item["status"] == "pending" for item in data)
    assert data[0]["reason"] == "Yeni talep"
    assert data[1]["reason"] == "Eski talep"
>>>>>>> de26527 (phase3: add real callback workflow for beauty handoff)
