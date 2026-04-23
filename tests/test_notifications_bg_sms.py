# tests/test_notifications_bg_sms.py

import asyncio
import pytest
import notifications


@pytest.mark.asyncio
async def test_send_sms_fire_and_forget(monkeypatch):
    sent = {"count": 0}

    async def fake_io(to, body, event_type="sms_send"):
        sent["count"] += 1
        assert event_type == "sms_send"
        return {"success": True, "accepted": True, "campaign_id": "123"}

    # IO çağrısını stub'la
    monkeypatch.setattr(notifications, "_send_sms_io", fake_io)

    # Gerçek create_task kullanalım; event loop'ta bir tik verelim
    r = await notifications.send_sms(to_number="+905555555555", body="hello", fire_and_forget=True)
    assert r is None  # beklemeden dönmeli

    # task'ın çalışması için event loop'a kontrol ver
    await asyncio.sleep(0)
    assert sent["count"] == 1
