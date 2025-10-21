import asyncio
from typing import Optional

from twilio.rest import Client
import logging
from settings import settings
from database import SessionLocal, find_user_by_email_for_sms
from twilio.base.exceptions import TwilioRestException
logger = logging.getLogger(__name__)

_twilio_client: Optional[Client] = None
if settings.TWILIO_ACCOUNT_SID and settings.TWILIO_AUTH_TOKEN and settings.TWILIO_PHONE_NUMBER:
    try:
        _twilio_client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)
        logger.info("✅ Twilio istemcisi başarıyla başlatıldı.")
    except Exception as e:
        logger.error("❌ Twilio istemcisi başlatılamadı: %s", e, exc_info=True)
else:
    logger.warning("⚠️ Twilio ayarları eksik. SMS gönderilemeyecek.")


async def _send_sms_io(to: str, body: str) -> dict:
    """Gerçek IO çağrısı: Twilio'ya SMS gönderir (thread içinde)."""
    if not _twilio_client:
        raise RuntimeError("Twilio client not initialized.")
    return await asyncio.to_thread(
        _twilio_client.messages.create,
        to=to,
        from_=settings.TWILIO_PHONE_NUMBER,
        body=body
    )

async def send_sms(to_number: str, body: str, *, fire_and_forget: bool = False) -> Optional[dict]:
    """
    SMS gönderir.
    - fire_and_forget=True ise: arkaplanda çalıştırır, beklemez (None döner).
    - fire_and_forget=False ise: tamamlanmasını bekler ve Twilio result döner.
    """
    if fire_and_forget:
        async def _runner():
            try:
                res = await _send_sms_io(to_number, body)
                sid = getattr(res, "sid", None)
                logger.info("📤 (bg) SMS gönderildi: to=%s sid=%s", to_number, sid)
            except Exception as e:
                logger.error("❌ (bg) SMS gönderilemedi: %s", e, exc_info=True)

        # Event loop’ta bağımsız bir görev olarak koştur.
        asyncio.create_task(_runner())
        logger.info("🧵 SMS arkaplanda sıraya alındı (to=%s).", to_number)
        return None
    else:
        res = await _send_sms_io(to_number, body)
        sid = getattr(res, "sid", None)
        logger.info("📤 SMS gönderildi: to=%s sid=%s", to_number, sid)
        return res

async def sms_to_owner(owner_email: Optional[str], body: str, clinic_id: int) -> None:
    """Owner e-mail → DB'den telefon bul ve SMS yolla."""
    if not settings.SEND_TRANSACTIONAL_SMS or not owner_email:
        return
    async with SessionLocal() as db:
        user = await find_user_by_email_for_sms(db, owner_email, clinic_id)
        if user and getattr(user, "phone_number", None):
            await send_sms(to_number=user.phone_number, body=body, fire_and_forget=True)
