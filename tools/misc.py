from langchain.tools import tool
from typing import Optional
import logging
from sqlalchemy import select

import database
from context import clinic_context, user_call_context
from notifications import send_sms

logger = logging.getLogger(__name__)

@tool
def exit_conversation(reason: Optional[str] = None) -> str:
    """Kullanıcı 'teşekkürler', 'görüşürüz', 'kapat' gibi ifadelerle konuşmayı bitirmek istediğinde kullanılır."""

    logger.info("Tool 'exit_conversation' çağrıldı.")
    response_text = "Konuşma sonlandırma isteği alındı." #main.py için
    return response_text.encode('utf-8', 'replace').decode('utf-8')

@tool
def trigger_emergency_transfer(reason: str) -> str:
    """Kullanıcının konuşması bir veteriner acil durumu (kaza, kanama, zehirlenme vb.) içerdiğinde kullanılır. Bu araç, telefon görüşmesini derhal bir hekime aktarır."""
    logger.info(f"Tool 'trigger_emergency_transfer' çağrıldı. Sebep: {reason}")
    # Bu metin, agent'ın kendi kendine konuştuğu bir metindir, kullanıcıya gitmez.
    return "Acil durum transferi tetiklendi."


@tool
async def request_callback(caller_name: Optional[str] = None, reason: Optional[str] = None) -> str:
    """
    Kullanıcı bir yetkiliyle görüşmek istediğinde geri arama talebi oluşturur.
    Geri arama kaydı veritabanına yazılır ve varsa salon sahibine SMS bilgilendirmesi gönderilir.
    """
    clinic = clinic_context.get()
    if not clinic:
        logger.error("request_callback: clinic context yok")
        return "Geri arama talebi oluşturulamadı. Lütfen tekrar deneyin."

    clinic_id_int = int(clinic.id) if clinic.id != "default" else None
    if not clinic_id_int:
        logger.error("request_callback: geçersiz clinic id: %s", clinic.id)
        return "Geri arama talebi oluşturulamadı. Lütfen tekrar deneyin."

    call_ctx = user_call_context.get() or {}
    caller_phone = call_ctx.get("caller_phone")

    try:
        async with database.SessionLocal() as db:
            await database.create_callback_request(
                db=db,
                clinic_id=clinic_id_int,
                caller_phone=caller_phone,
                caller_name=caller_name,
                reason=reason,
            )
    except Exception as e:
        logger.error("request_callback: callback request kaydedilemedi: %s", e, exc_info=True)
        return "Geri arama talebi oluşturulamadı. Lütfen tekrar deneyin."

    try:
        async with database.SessionLocal() as db:
            owner_phone = (
                await db.execute(
                    select(database.Clinic.owner_phone).where(database.Clinic.id == clinic_id_int)
                )
            ).scalar_one_or_none()

        if owner_phone:
            sms_body = f"Geri arama talebi: {caller_name or 'Bilinmeyen'}"
            if caller_phone:
                sms_body += f" (Tel: {caller_phone})"
            if reason:
                sms_body += f" - Sebep: {reason}"
            await send_sms(to_number=owner_phone, body=sms_body, fire_and_forget=True)
    except Exception as e:
        # SMS başarısız olsa bile callback kaydı başarılıysa kullanıcıya başarısız dönmeyiz.
        logger.error("request_callback: owner SMS gönderilemedi: %s", e, exc_info=True)

    return "Geri arama talebiniz oluşturuldu. En kısa sürede sizinle iletişime geçilecektir."
