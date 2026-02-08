import datetime

import pytest
from fastapi.testclient import TestClient

from main import app
from database import Clinic, User, ConversationLog
from sqlalchemy import select
from unittest.mock import AsyncMock


@pytest.mark.asyncio
@pytest.mark.xfail(reason="Legacy /handle-speech-stage2 flow was removed after Vapi migration", strict=False)
async def test_handle_speech_stage2_loads_and_persists_chat_history_and_long_term_memory(mocker, db_session):
    """
    Verifies:
    - chat_history is loaded from Redis and passed to agent.run as LangChain messages
    - last 3 ConversationLog summaries are formatted and passed as long_term_memory
    - new human/ai turns are appended and persisted back to Redis
    """
    # Arrange DB: clinic + user + conversation logs
    clinic = Clinic(
        id=1,
        slug="test-klinik",
        name="Test Klinik",
        google_calendar_id="test-cal",
        phone_number="+15005550006",
        timezone="UTC",
    )
    db_session.add(clinic)

    user = User(
        email="caller@test.com",
        full_name="Caller",
        clinic_id=1,
        phone_number="+905551112233",
        is_active=True,
        is_verified=True,
    )
    db_session.add(user)
    await db_session.commit()

    # Ensure user id loaded
    await db_session.refresh(user)

    # Insert 4 logs; we should only load last 3
    logs = [
        ConversationLog(clinic_id=1, user_id=user.id, call_sid="CA-old", summary="Özet-1", created_at=datetime.datetime(2025, 1, 1, 10, 0, 0)),
        ConversationLog(clinic_id=1, user_id=user.id, call_sid="CA-old", summary="Özet-2", created_at=datetime.datetime(2025, 1, 2, 10, 0, 0)),
        ConversationLog(clinic_id=1, user_id=user.id, call_sid="CA-old", summary="Özet-3", created_at=datetime.datetime(2025, 1, 3, 10, 0, 0)),
        ConversationLog(clinic_id=1, user_id=user.id, call_sid="CA-old", summary="Özet-4", created_at=datetime.datetime(2025, 1, 4, 10, 0, 0)),
    ]
    db_session.add_all(logs)
    await db_session.commit()

    # Arrange fake Redis state for this call
    call_sid = "CA123"
    redis_store = {}
    redis_store[(call_sid, "chat_history")] = [
        {"role": "human", "content": "Merhaba"},
        {"role": "ai", "content": "Merhaba, nasıl yardımcı olabilirim?"},
    ]

    mocker.patch("api.routers.voice.cache_get_speech", return_value="Randevu almak istiyorum")
    mocker.patch("api.routers.voice._normalize_caller_phone", return_value="+905551112233")
    mocker.patch("api.routers.voice.cache_get_value", side_effect=lambda cs, key: redis_store.get((cs, key)))
    mocker.patch(
        "api.routers.voice.cache_set_value",
        side_effect=lambda cs, key, value: redis_store.__setitem__((cs, key), value),
    )

    agent_run = AsyncMock(return_value={"status": "continue", "output": "Tabii, hangi gün uygunsunuz?"})
    mocker.patch("api.routers.voice.agent.run", agent_run)

    client = TestClient(app)

    # Act
    resp = client.post(f"/handle-speech-stage2?call_sid={call_sid}&clinic_id=1&caller_phone=%2B905551112233")

    # Assert response is TwiML with Gather (normal flow)
    assert resp.status_code == 200
    assert "<Gather" in resp.text

    # Assert agent.run called with chat_history and long_term_memory
    assert agent_run.await_count == 1
    _, kwargs = agent_run.await_args
    assert kwargs["clinic"].id == "1"
    assert kwargs["long_term_memory"].count("Özet-") == 3  # last 3 only
    assert "Özet-4" in kwargs["long_term_memory"]
    assert "Özet-3" in kwargs["long_term_memory"]
    assert "Özet-2" in kwargs["long_term_memory"]
    assert "Özet-1" not in kwargs["long_term_memory"]
    assert len(kwargs["chat_history"]) == 2

    # Assert persisted history appended
    saved = redis_store[(call_sid, "chat_history")]
    assert saved[-2] == {"role": "human", "content": "Randevu almak istiyorum"}
    assert saved[-1] == {"role": "ai", "content": "Tabii, hangi gün uygunsunuz?"}

