import datetime as dt
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from context import clinic_context, user_call_context
from database import CallbackRequest, Clinic
from main import app
from schemas import ClinicCtx
from tools.misc import request_callback


pytestmark = pytest.mark.asyncio
client = TestClient(app)


class _SessionCtx:
    def __init__(self, session):
        self.session = session

    async def __aenter__(self):
        return self.session

    async def __aexit__(self, exc_type, exc, tb):
        return None


def _clinic_ctx() -> ClinicCtx:
    return ClinicCtx(
        id="1",
        name="Demo Kuafor",
        calendar_id="demo@group.calendar.google.com",
        timezone="Europe/Istanbul",
        working_hours_start=9,
        working_hours_end=18,
        appointment_duration_minutes=30,
        slot_minutes=30,
        business_type="beauty",
    )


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
    finally:
        user_call_context.reset(call_token)
        clinic_context.reset(clinic_token)

    assert "Geri arama talebiniz oluşturuldu" in result
    rows = (await db_session.execute(select(CallbackRequest))).scalars().all()
    assert len(rows) == 1
    assert rows[0].clinic_id == 1
    assert rows[0].caller_phone == "+905301112233"
    assert rows[0].caller_name == "Baran"
    assert rows[0].status == "pending"
    assert sms_mock.await_count == 1


@patch("agent.ChatOpenAI")
@patch("agent.create_openai_tools_agent")
@patch("agent.AgentExecutor")
async def test_beauty_agent_includes_request_callback(mock_executor, mock_create_agent, mock_llm):
    from agent import LangChainAgent

    agent = LangChainAgent(business_type="beauty")
    tool_names = [t.name for t in agent.tools]
    assert "request_callback" in tool_names


@patch("agent.ChatOpenAI")
@patch("agent.create_openai_tools_agent")
@patch("agent.AgentExecutor")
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
    db_session.add_all(
        [
            CallbackRequest(
                clinic_id=1,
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
            ),
        ]
    )
    await db_session.commit()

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
