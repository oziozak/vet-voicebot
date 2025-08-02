import os
import asyncio
from twilio.rest import Client
import logging

logger = logging.getLogger(__name__)

try:
    TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID")
    TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN")
    TWILIO_PHONE_NUMBER = os.getenv("TWILIO_PHONE_NUMBER")

    if not all([TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_PHONE_NUMBER]):
        logger.warning("Twilio ortam değişkenleri tam olarak ayarlanmamış. SMS gönderilemeyebilir.")
        client = None
    else:
        client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)
        logger.info("✅ Twilio istemcisi başarıyla başlatıldı.")

except Exception as e:
    logger.error(f"❌ Twilio istemcisi başlatılırken hata oluştu: {e}")
    client = None

async def send_sms(to_number: str, body: str):
    """
    Belirtilen numaraya SMS gönderir.
    Twilio kütüphanesi senkron olduğu için, asenkron uygulamayı bloklamamak
    adına asyncio.to_thread kullanılır.
    """

    if not client:
        logging.error("Twilio istemcisi mevcut değil. SMS gönderimi atlanıyor.")
        return

    if not to_number:
        logging.warning("SMS gönderilecek telefon numarası bulunamadı. Gönderim atlanıyor.")
        return

    try:
        logging.info(f"SMS gönderiliyor: Kime={to_number}, Mesaj='{body[:30]}...'")

        message = await asyncio.to_thread(
            client.messages.create,
                body=body,
                from_=TWILIO_PHONE_NUMBER,
                to=to_number
        )

        logger.info(f"✅ SMS başarıyla gönderildi. SID: {message.sid}")

    except Exception as e:
        logger.error(f"❌ SMS gönderimi sırasında hata oluştu: {e}")

