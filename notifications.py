import asyncio
import logging
from typing import Optional

from settings import settings
from database import SessionLocal, find_user_by_email_for_sms
from services.verimor_sms import send_sms as verimor_send_sms
from services.notification_worker import enqueue_sms_notification

logger = logging.getLogger(__name__)


async def _send_sms_io(to: str, body: str, event_type: str) -> dict:
    """Gerçek IO çağrısı: Verimor'a SMS gönderir (thread içinde)."""
    ok = await asyncio.to_thread(verimor_send_sms, to, body)
    if not ok:
        await enqueue_sms_notification(event_type=event_type, to_number=to, body=body)
    # Maintain a dict-like return for callers/tests.
    return {"success": bool(ok)}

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
                logger.info("📤 (bg) SMS gönderildi: to=%s ok=%s", to_number, res.get("success"))
            except Exception as e:
                logger.error("❌ (bg) SMS gönderilemedi: %s", e, exc_info=True)

        # Event loop’ta bağımsız bir görev olarak koştur.
        asyncio.create_task(_runner())
        logger.info("🧵 SMS arkaplanda sıraya alındı (to=%s).", to_number)
        return None
    else:
        res = await _send_sms_io(to_number, body, event_type)
        logger.info("📤 SMS gönderildi: to=%s ok=%s", to_number, res.get("success"))
        return res

async def sms_to_owner(owner_email: Optional[str], body: str, clinic_id: int) -> None:
    """Owner e-mail → DB'den telefon bul ve SMS yolla."""
    if not settings.SEND_TRANSACTIONAL_SMS or not owner_email:
        return
    async with SessionLocal() as db:
        user = await find_user_by_email_for_sms(db, owner_email, clinic_id)
        if user and getattr(user, "phone_number", None):
            await send_sms(to_number=user.phone_number, body=body, fire_and_forget=True)
