import datetime as dt
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from api.routers import dashboard
from context import clinic_context, user_call_context
from database import CallbackRequest, Clinic
from schemas import ClinicCtx
from tools.misc import request_callback


class _SessionCtx:
    def __init__(self, session):
        self._session = session

    async def __aenter__(self):
        return self._session

    async def __aexit__(self, exc_type, exc, tb):
        return False


def _clinic_ctx() -> ClinicCtx:
    return ClinicCtx(
        id="1",
        name="Demo Kuafor Salonu",
        calendar_id="demo-kuafor@group.calendar.google.com",
        timezone="Europe/Istanbul",
        working_hours_start=9,
        working_hours_end=20,
        appointment_duration_minutes=30,
        slot_minutes=30,
        business_type="beauty",
    )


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
    finally:
        user_call_context.reset(call_token)
        clinic_context.reset(clinic_token)

    assert "Geri arama talebiniz oluşturuldu" in result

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


@patch("agent.ChatOpenAI")
@patch("agent.create_openai_tools_agent")
@patch("agent.AgentExecutor")
def test_beauty_agent_toolset_includes_request_callback(mock_executor, mock_create_agent, mock_llm):
    from agent import LangChainAgent

    agent_obj = LangChainAgent(business_type="beauty")
    tool_names = [t.name for t in agent_obj.tools]
    assert "request_callback" in tool_names


@patch("agent.ChatOpenAI")
@patch("agent.create_openai_tools_agent")
@patch("agent.AgentExecutor")
def test_vet_agent_toolset_excludes_request_callback(mock_executor, mock_create_agent, mock_llm):
    from agent import LangChainAgent

    agent_obj = LangChainAgent(business_type="vet")
    tool_names = [t.name for t in agent_obj.tools]
    assert "request_callback" not in tool_names


@pytest.mark.asyncio
async def test_callbacks_endpoint_returns_pending_only(db_session):
    await _seed_clinic(db_session)
    db_session.add_all(
        [
            CallbackRequest(
                clinic_id=1,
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
            ),
        ]
    )
    await db_session.commit()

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
