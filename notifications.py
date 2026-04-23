import asyncio
import logging
from typing import Optional

from settings import settings
from database import SessionLocal, find_user_by_email_for_sms
from services.verimor_sms import send_sms_result as verimor_send_sms_result
from services.notification_worker import enqueue_sms_notification

logger = logging.getLogger(__name__)


async def _send_sms_io(to: str, body: str, event_type: str) -> dict:
    """Gerçek IO çağrısı: Verimor'a SMS gönderir (thread içinde)."""
    result = await asyncio.to_thread(verimor_send_sms_result, to, body)
    queue_id = None
    if not result["success"]:
        queue_id = await enqueue_sms_notification(event_type=event_type, to_number=to, body=body)
    return {
        **result,
        "event_type": event_type,
        "queued_for_retry": queue_id is not None,
        "retry_queue_id": queue_id,
    }


def _log_sms_result(prefix: str, to_number: str, result: dict) -> None:
    logger.info(
        "%s to=%s ok=%s accepted=%s campaign_id=%s http_status=%s queued_for_retry=%s queue_id=%s error=%s",
        prefix,
        to_number,
        result.get("success"),
        result.get("accepted"),
        result.get("campaign_id"),
        result.get("http_status"),
        result.get("queued_for_retry"),
        result.get("retry_queue_id"),
        result.get("error_message"),
    )

async def send_sms(
    to_number: str,
    body: str,
    *,
    fire_and_forget: bool = False,
    event_type: str = "sms_send",
) -> Optional[dict]:
    """
    SMS gönderir.
    - fire_and_forget=True ise: arkaplanda çalıştırır, beklemez (None döner).
    - fire_and_forget=False ise: tamamlanmasını bekler ve Twilio result döner.
    """
    if fire_and_forget:
        async def _runner():
            try:
                res = await _send_sms_io(to_number, body, event_type)
                _log_sms_result("📤 (bg) SMS sonucu:", to_number, res)
            except Exception as e:
                logger.error("❌ (bg) SMS gönderilemedi: %s", e, exc_info=True)

        # Event loop’ta bağımsız bir görev olarak koştur.
        asyncio.create_task(_runner())
        logger.info("🧵 SMS arkaplanda sıraya alındı (to=%s).", to_number)
        return None
    else:
        res = await _send_sms_io(to_number, body, event_type)
        _log_sms_result("📤 SMS sonucu:", to_number, res)
        return res

async def sms_to_owner(owner_email: Optional[str], body: str, clinic_id: int) -> None:
    """Owner e-mail → DB'den telefon bul ve SMS yolla."""
    if not settings.SEND_TRANSACTIONAL_SMS or not owner_email:
        return
    async with SessionLocal() as db:
        user = await find_user_by_email_for_sms(db, owner_email, clinic_id)
        if user and getattr(user, "phone_number", None):
            await send_sms(to_number=user.phone_number, body=body, fire_and_forget=True)
